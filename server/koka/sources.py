"""Content sources: YouTube via yt-dlp, and a stub source for tests/dev."""
from __future__ import annotations

import glob
import os
import shutil
from dataclasses import dataclass, field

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
                meta["qualities"] = [
                    {"label": "1080p", "height": 1080, "fps": 30, "vcodec": "avc1", "transcode": False},
                    {"label": "720p", "height": 720, "fps": 30, "vcodec": "avc1", "transcode": False},
                ]
                return meta
        raise SourceError("E_SOURCE", "unknown stub video")

    def prepare(self, video_id: str, quality: str, workdir: str, progress) -> Prepared:
        meta = self.video(video_id)
        if not self.fixture or not os.path.isfile(self.fixture):
            raise SourceError("E_SOURCE", "stub fixture missing: %s" % self.fixture)
        progress(0.1)
        src = os.path.join(workdir, "in.mp4")
        shutil.copyfile(self.fixture, src)
        progress(0.5)
        out = os.path.join(workdir, "out.mp4")
        media.remux(src, out)
        progress(0.9)
        media.verify_mp4(out)
        return Prepared(path=out, meta=meta, quality=str(quality), height=int(quality), fps=30)


class YouTubeSource:
    def __init__(self, clients: str, max_height: int = 1080, max_fps: int = 30,
                 ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe"):
        self.clients = [c.strip() for c in clients.split(",") if c.strip()]
        self.max_height = max_height
        self.max_fps = max_fps
        self.ffmpeg = ffmpeg_bin
        self.ffprobe = ffprobe_bin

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
            raise SourceError("E_NO_YTDLP", "yt-dlp is not installed", True) from exc
        return YoutubeDL(opts)

    @staticmethod
    def _map_error(exc: Exception) -> SourceError:
        text = str(exc)
        low = text.lower()
        if "403" in text or "sign in" in low or "po token" in low or "not a bot" in low:
            return SourceError("E_AUTH", text[-300:], True)
        if "unavailable" in low or "private video" in low or "removed" in low:
            return SourceError("E_SOURCE", text[-300:])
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
                if last.code not in ("E_AUTH", "E_DL"):
                    raise last
        raise last or SourceError("E_DL", "no yt-dlp clients configured")

    def _extract(self, url: str) -> dict:
        info, _client = self._extract_with_client(url)
        return info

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
                if last.code not in ("E_AUTH", "E_DL"):
                    raise last
        raise last or SourceError("E_DL", "no yt-dlp clients configured")

    def trending(self, limit: int = 20) -> list[dict]:
        for client in self.clients:
            try:
                with self._ydl(self._opts(client, extract_flat=True)) as ydl:
                    info = ydl.extract_info("https://www.youtube.com/feed/trending", download=False)
                entries = (info or {}).get("entries") or []
                return [_entry_to_item(e) for e in entries[:limit] if e.get("id")]
            except Exception:
                continue
        return []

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

    def prepare(self, video_id: str, quality: str, workdir: str, progress) -> Prepared:
        url = "https://www.youtube.com/watch?v=%s" % video_id
        info, client = self._extract_with_client(url)
        quality_int = int(quality)
        selection = select_formats(info, min(quality_int, self.max_height), self.max_fps)

        format_spec = selection.video["format_id"]
        if selection.audio:
            format_spec += "+" + selection.audio["format_id"]

        def hook(data):
            if data.get("status") == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                done = data.get("downloaded_bytes") or 0
                if total:
                    progress(0.05 + 0.8 * min(1.0, done / float(total)))
            elif data.get("status") == "finished":
                progress(0.88)

        outtmpl = os.path.join(workdir, "in.%(ext)s")
        order = [client] + [c for c in self.clients if c != client]
        last: SourceError | None = None
        for attempt in order:
            opts = self._opts(
                attempt,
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
                if last.code not in ("E_AUTH", "E_DL"):
                    raise last
                for partial in glob.glob(os.path.join(workdir, "in.*")):
                    try:
                        os.unlink(partial)
                    except OSError:
                        pass
        if last is not None:
            raise last

        candidates = [
            p for p in glob.glob(os.path.join(workdir, "in.*"))
            if not p.endswith(".part") and os.path.getsize(p) > 0
        ]
        if not candidates:
            raise SourceError("E_DL", "download produced no file", True)
        src = max(candidates, key=os.path.getsize)

        out = os.path.join(workdir, "out.mp4")
        progress(0.9)
        if selection.transcode or not src.endswith(".mp4"):
            media.transcode(src, out, self.ffmpeg)
        else:
            media.remux(src, out, self.ffmpeg)
        progress(0.97)
        media.verify_mp4(out, self.ffprobe)

        return Prepared(
            path=out,
            meta=self._meta(info),
            quality=str(quality_int),
            height=selection.height,
            fps=selection.fps,
            transcode=selection.transcode,
        )
