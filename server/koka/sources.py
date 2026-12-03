"""Content sources: YouTube via yt-dlp, and a stub source for tests/dev."""
from __future__ import annotations

import glob
import os
import shutil
from dataclasses import dataclass

from . import media
from .select import qualities_from_info, select_formats


class SourceError(Exception):
    def __init__(self, code: str, message: str = "", retryable: bool = False):
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.retryable = retryable


@dataclass
class Prepared:
    path: str
    meta: dict
    quality: str
    height: int
    fps: int
    transcode: bool = False


def _thumb(video_id: str) -> str:
    return "/api/v1/thumb/%s" % video_id


def _entry_to_item(entry: dict) -> dict:
    video_id = entry.get("id") or ""
    return {
        "id": video_id,
        "title": entry.get("title") or video_id,
        "channel": entry.get("uploader") or entry.get("channel") or "",
        "channel_id": entry.get("channel_id") or entry.get("uploader_id") or "",
        "duration_ms": int((entry.get("duration") or 0) * 1000),
        "thumb": _thumb(video_id),
    }


class StubSource:
    """Deterministic source: one local MP4, canned metadata."""

    def __init__(self, fixture: str):
        self.fixture = fixture

    def search(self, query: str, limit: int = 20) -> list[dict]:
        base = [
            {"id": "stub1", "title": "Stub: Big Buck Bunny (test)", "channel": "Koka", "duration_ms": 20000},
            {"id": "stub2", "title": "Stub: Sintel trailer (test)", "channel": "Koka", "duration_ms": 20000},
            {"id": "stub3", "title": "Stub: Tears of Steel (test)", "channel": "Koka", "duration_ms": 20000},
        ]
        items = [dict(x, thumb=_thumb(x["id"])) for x in base]
        if query:
            items = [x for x in items if query.lower() in x["title"].lower()] or items
        return items[:limit]

    def trending(self, limit: int = 20) -> list[dict]:
        return self.search("", limit)

    def video(self, video_id: str) -> dict:
        for item in self.search("", 20):
            if item["id"] == video_id:
                meta = dict(item)
                meta["published"] = "2026-01-01"
                meta["channel_id"] = "UCstub"
                meta["qualities"] = [
                    {"label": "1080p", "height": 1080, "fps": 30, "vcodec": "avc1", "transcode": False},
                    {"label": "720p", "height": 720, "fps": 30, "vcodec": "avc1", "transcode": False},
                ]
                return meta
        raise SourceError("E_SOURCE", "unknown stub video")

    def related(self, video_id: str, limit: int = 20) -> list[dict]:
        return [x for x in self.search("", limit + 1) if x["id"] != video_id][:limit]

    def channel(self, channel_id: str, limit: int = 20) -> list[dict]:
        return self.search(channel_id, limit)

    def playlist(self, playlist_id: str, limit: int = 50) -> list[dict]:
        return self.search(playlist_id, limit)

    def subtitles(self, video_id: str, lang: str, out_dir: str) -> str | None:
        return None

    def prepare(self, video_id: str, quality: str, workdir: str, progress,
                cancel=None) -> Prepared:
        meta = self.video(video_id)
        if not self.fixture or not os.path.isfile(self.fixture):
            raise SourceError("E_SOURCE", "stub fixture missing: %s" % self.fixture)
        if cancel is not None and cancel.is_set():
            raise media.Cancelled("job cancelled")
        progress(0.1)
        src = os.path.join(workdir, "in.mp4")
        shutil.copyfile(self.fixture, src)
        progress(0.5)
        out = os.path.join(workdir, "out.mp4")
        media.remux(src, out, cancel=cancel)
        progress(0.9)
        media.verify_mp4(out, cancel=cancel)
        return Prepared(path=out, meta=meta, quality=str(quality), height=int(quality), fps=30)


class YouTubeSource:
    def __init__(self, clients: str, max_height: int = 1080, max_fps: int = 30,
                 ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe",
                 vaapi_device: str = ""):
        self.clients = [c.strip() for c in clients.split(",") if c.strip()]
        self.max_height = max_height
        self.max_fps = max_fps
        self.ffmpeg = ffmpeg_bin
        self.ffprobe = ffprobe_bin
        self.vaapi_device = vaapi_device

    # -- yt-dlp helpers -------------------------------------------------
    def _opts(self, client: str, **extra) -> dict:
        opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "noprogress": True,
            "socket_timeout": 20,
            "retries": 3,
            "fragment_retries": 3,
            "concurrent_fragment_downloads": 4,
            "extractor_args": {"youtube": {"player_client": [client]}},
        }
        opts.update(extra)
        return opts

    @staticmethod
    def _ydl(opts: dict):
        try:
            from yt_dlp import YoutubeDL
        except ImportError as exc:
            raise SourceError("E_NO_YTDLP", "yt-dlp is not installed", False) from exc
        return YoutubeDL(opts)

    @staticmethod
    def _map_error(exc: Exception) -> SourceError:
        if isinstance(exc, SourceError):
            return exc
        text = str(exc)
        low = text.lower()
        if "not installed" in low or "no module named 'yt_dlp'" in low or "no module named yt_dlp" in low:
            return SourceError("E_NO_YTDLP", text[-300:], False)
        if "no space left" in low or "disk full" in low:
            return SourceError("E_DISK", text[-300:], False)
        if "timed out" in low or "timeout" in low or "read operation timed out" in low:
            return SourceError("E_TIMEOUT", text[-300:], True)
        if "requested format is not available" in low or "no video formats" in low:
            return SourceError("E_NO_FORMAT", text[-300:], False)
        if "403" in text or "sign in" in low or "po token" in low or "not a bot" in low:
            return SourceError("E_AUTH", text[-300:], True)
        if "unavailable" in low or "private video" in low or "removed" in low:
            return SourceError("E_SOURCE", text[-300:], False)
        return SourceError("E_DL", text[-300:], True)

    def _extract_one(self, url: str, client: str) -> dict:
        with self._ydl(self._opts(client)) as ydl:
            return ydl.extract_info(url, download=False)

    def _extract_with_client(self, url: str) -> tuple[dict, str]:
        last: SourceError | None = None
        for client in self.clients:
            try:
                return self._extract_one(url, client), client
            except Exception as exc:  # yt-dlp raises DownloadError and friends
                last = self._map_error(exc)
                if last.code not in ("E_AUTH", "E_DL", "E_TIMEOUT"):
                    raise last
        raise last or SourceError("E_DL", "no yt-dlp clients configured")

    def _extract(self, url: str) -> dict:
        info, _client = self._extract_with_client(url)
        return info

    def _flat(self, url: str, limit: int = 20) -> list[dict]:
        """Extract a channel/playlist/mix listing without downloading media."""
        last: SourceError | None = None
        for client in self.clients:
            try:
                with self._ydl(self._opts(
                    client, extract_flat=True, noplaylist=False,
                    playlistend=max(1, int(limit)),
                )) as ydl:
                    info = ydl.extract_info(url, download=False)
                entries = (info or {}).get("entries") or []
                return [_entry_to_item(e) for e in entries[:limit]
                        if isinstance(e, dict) and e.get("id")]
            except Exception as exc:
                last = self._map_error(exc)
                if last.code not in ("E_AUTH", "E_DL", "E_TIMEOUT"):
                    raise last
        raise last or SourceError("E_DL", "no yt-dlp clients configured")

    # -- Source API -----------------------------------------------------
    def search(self, query: str, limit: int = 20) -> list[dict]:
        last: SourceError | None = None
        for client in self.clients:
            try:
                with self._ydl(self._opts(client, extract_flat=True)) as ydl:
                    info = ydl.extract_info("ytsearch%d:%s" % (limit, query), download=False)
                entries = (info or {}).get("entries") or []
                return [_entry_to_item(e) for e in entries if e.get("id")]
            except Exception as exc:
                last = self._map_error(exc)
                if last.code not in ("E_AUTH", "E_DL", "E_TIMEOUT"):
                    raise last
        raise last or SourceError("E_DL", "no yt-dlp clients configured")

    def trending(self, limit: int = 20) -> list[dict]:
        last: SourceError | None = None
        for client in self.clients:
            try:
                with self._ydl(self._opts(client, extract_flat=True)) as ydl:
                    info = ydl.extract_info("https://www.youtube.com/feed/trending", download=False)
                entries = (info or {}).get("entries") or []
                return [_entry_to_item(e) for e in entries[:limit] if e.get("id")]
            except Exception as exc:
                last = self._map_error(exc)
        raise last or SourceError("E_DL", "no yt-dlp clients configured")

    def video(self, video_id: str) -> dict:
        info = self._extract("https://www.youtube.com/watch?v=%s" % video_id)
        return self._meta(info)

    def _meta(self, info: dict) -> dict:
        video_id = info.get("id") or ""
        published = info.get("upload_date") or ""
        if len(published) == 8:
            published = "%s-%s-%s" % (published[:4], published[4:6], published[6:])
        meta = {
            "id": video_id,
            "title": info.get("title") or video_id,
            "channel": info.get("uploader") or info.get("channel") or "",
            "channel_id": info.get("channel_id") or info.get("uploader_id") or "",
            "duration_ms": int((info.get("duration") or 0) * 1000),
            "published": published,
            "thumb": _thumb(video_id),
            "qualities": qualities_from_info(info, self.max_height, self.max_fps),
        }
        if not meta["qualities"]:
            meta["qualities"] = [
                {"label": "%dp" % self.max_height, "height": self.max_height,
                 "fps": 30, "vcodec": "avc1", "transcode": False}
            ]
        return meta

    def related(self, video_id: str, limit: int = 20) -> list[dict]:
        """YouTube Mix for the video; an empty list is a valid answer."""
        url = "https://www.youtube.com/watch?v=%s&list=RD%s" % (video_id, video_id)
        try:
            items = self._flat(url, limit + 1)
        except SourceError:
            return []
        return [x for x in items if x["id"] != video_id][:limit]

    def channel(self, channel_id: str, limit: int = 20) -> list[dict]:
        if channel_id.startswith("@"):
            url = "https://www.youtube.com/%s/videos" % channel_id
        else:
            url = "https://www.youtube.com/channel/%s/videos" % channel_id
        return self._flat(url, limit)

    def playlist(self, playlist_id: str, limit: int = 50) -> list[dict]:
        url = "https://www.youtube.com/playlist?list=%s" % playlist_id
        return self._flat(url, limit)

    def subtitles(self, video_id: str, lang: str, out_dir: str) -> str | None:
        """Download WebVTT subtitles (manual first, auto as fallback)."""
        os.makedirs(out_dir, exist_ok=True)
        url = "https://www.youtube.com/watch?v=%s" % video_id
        last: SourceError | None = None
        for client in self.clients:
            opts = self._opts(
                client,
                skip_download=True,
                writesubtitles=True,
                writeautomaticsub=True,
                subtitleslangs=[lang],
                subtitlesformat="vtt",
                outtmpl=os.path.join(out_dir, "%(id)s.%(ext)s"),
                overwrites=True,
            )
            try:
                with self._ydl(opts) as ydl:
                    ydl.download([url])
            except Exception as exc:
                last = self._map_error(exc)
                if last.code not in ("E_AUTH", "E_DL", "E_TIMEOUT"):
                    raise last
                continue
            candidates = [
                p for p in glob.glob(os.path.join(out_dir, video_id + "*.vtt"))
                if lang in os.path.basename(p)
            ]
            if candidates:
                return max(candidates, key=os.path.getsize)
        if last is not None:
            raise last
        return None

    def prepare(self, video_id: str, quality: str, workdir: str, progress,
                cancel=None) -> Prepared:
        url = "https://www.youtube.com/watch?v=%s" % video_id
        quality_int = int(quality)
        target_height = min(quality_int, self.max_height)

        def check_cancel() -> None:
            if cancel is not None and cancel.is_set():
                raise media.Cancelled("job cancelled")

        def hook(data):
            check_cancel()
            if data.get("status") == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                done = data.get("downloaded_bytes") or 0
                if total:
                    progress(0.05 + 0.8 * min(1.0, done / float(total)))
            elif data.get("status") == "finished":
                progress(0.88)

        def cleanup_partials() -> None:
            for partial in glob.glob(os.path.join(workdir, "in.*")):
                try:
                    os.unlink(partial)
                except OSError:
                    pass

        outtmpl = os.path.join(workdir, "in.%(ext)s")
        last: SourceError | None = None
        info = None
        selection = None

        # Each client exposes a different format catalogue. The old code kept
        # format IDs from the first client while retrying with the next one,
        # which fails with "Requested format is not available". Re-extract and
        # re-select for every client.
        for client in self.clients:
            check_cancel()
            try:
                info = self._extract_one(url, client)
            except Exception as exc:
                last = self._map_error(exc)
                if last.code in ("E_AUTH", "E_DL", "E_TIMEOUT"):
                    continue
                raise last
            try:
                selection = select_formats(info, target_height, self.max_fps)
            except ValueError:
                last = SourceError("E_NO_FORMAT", "no usable format in %s" % client)
                continue

            format_spec = selection.video["format_id"]
            if selection.audio:
                format_spec += "+" + selection.audio["format_id"]
            opts = self._opts(
                client,
                format=format_spec,
                outtmpl=outtmpl,
                merge_output_format="mp4",
                progress_hooks=[hook],
                overwrites=True,
            )
            try:
                with self._ydl(opts) as ydl:
                    ydl.download([url])
                last = None
                break
            except Exception as exc:
                last = self._map_error(exc)
                cleanup_partials()
                if last.code not in ("E_AUTH", "E_DL", "E_TIMEOUT"):
                    raise last

        if last is not None:
            raise last
        if info is None or selection is None:
            raise SourceError("E_DL", "download produced no selection", True)

        candidates = [
            p for p in glob.glob(os.path.join(workdir, "in.*"))
            if not p.endswith(".part") and os.path.getsize(p) > 0
        ]
        if not candidates:
            raise SourceError("E_DL", "download produced no file", True)
        src = max(candidates, key=os.path.getsize)

        out = os.path.join(workdir, "out.mp4")
        progress(0.9)
        check_cancel()
        if selection.transcode or not src.endswith(".mp4"):
            media.transcode(src, out, self.ffmpeg,
                            vaapi_device=self.vaapi_device, cancel=cancel)
        else:
            try:
                media.remux(src, out, self.ffmpeg, cancel=cancel)
            except media.MediaError as exc:
                if exc.code != "E_MUX":
                    raise
                media.transcode(src, out, self.ffmpeg,
                                vaapi_device=self.vaapi_device, cancel=cancel)
        progress(0.97)
        media.verify_mp4(out, self.ffprobe, cancel=cancel)

        return Prepared(
            path=out,
            meta=self._meta(info),
            quality=str(selection.height),
            height=selection.height,
            fps=selection.fps,
            transcode=selection.transcode,
        )
