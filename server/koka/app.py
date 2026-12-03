"""FastAPI application: JSON API + MP4 Range server."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.background import BackgroundTask

from . import media
from .cache import MediaCache
from .config import Settings, load_settings
from .db import Database
from .jobs import JobLimit, JobManager
from .select import PLAYABLE_HEIGHTS
from .sources import SourceError, StubSource, YouTubeSource
from .sponsorblock import SponsorBlock

log = logging.getLogger("koka")

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
QUALITIES = PLAYABLE_HEIGHTS

MAX_THUMB_BYTES = 2 * 1024 * 1024


class PrepareBody(BaseModel):
    quality: str = "1080"


class ProgressBody(BaseModel):
    position_ms: int = 0
    duration_ms: int | None = None


def _valid_video_id(video_id: str) -> bool:
    return bool(VIDEO_ID.match(video_id))


def _ffmpeg_version(ffmpeg_bin: str) -> str | None:
    try:
        out = subprocess.run([ffmpeg_bin, "-version"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=5)
        first = out.stdout.decode("utf-8", "replace").splitlines()
        return first[0] if first else None
    except Exception:
        return None


def _ytdlp_version() -> str | None:
    try:
        import yt_dlp
        return getattr(getattr(yt_dlp, "version", None), "__version__", None)
    except Exception:
        return None


def _pot_alive(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def make_source(settings: Settings):
    if settings.source == "stub":
        return StubSource(settings.stub_fixture)
    return YouTubeSource(settings.clients, settings.max_height, settings.max_fps,
                         vaapi_device=settings.vaapi_device)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    db = Database(os.path.join(settings.data_dir, "koka.sqlite3"))
    cache = MediaCache(settings.cache_dir, int(settings.cache_limit_gb * 1024 ** 3))
    source = make_source(settings)
    jobs = JobManager(db, cache, source, settings.workers,
                      job_timeout_s=settings.job_timeout_s, max_jobs=settings.max_jobs)

    thumb_dir = os.path.join(settings.data_dir, "thumbs")
    os.makedirs(thumb_dir, exist_ok=True)
    subs_dir = os.path.join(settings.data_dir, "subs")
    os.makedirs(subs_dir, exist_ok=True)
    sponsor = SponsorBlock(os.path.join(settings.data_dir, "sponsor"))
    placeholder = os.path.join(thumb_dir, "_placeholder.jpg")
    if not os.path.isfile(placeholder):
        media.make_placeholder_jpeg(placeholder)

    thumb_locks: dict[str, threading.Lock] = {}
    thumb_lock_guard = threading.Lock()
    thumb_prune_guard = threading.Lock()
    thumb_pruned_at = [0.0]
    thumb_failures: dict[str, float] = {}

    def _thumb_lock(video_id: str) -> threading.Lock:
        with thumb_lock_guard:
            lock = thumb_locks.get(video_id)
            if lock is None:
                lock = threading.Lock()
                thumb_locks[video_id] = lock
            return lock

    def _thumb_failed(video_id: str) -> bool:
        with thumb_lock_guard:
            failed_at = thumb_failures.get(video_id)
            return bool(failed_at and time.time() - failed_at < settings.thumb_fail_ttl_s)

    def _thumb_prune() -> None:
        now = time.time()
        with thumb_prune_guard:
            if now - thumb_pruned_at[0] < 60.0:
                return
            thumb_pruned_at[0] = now
        files = []
        total = 0
        for item in Path(thumb_dir).glob("*.jpg"):
            if item.name == "_placeholder.jpg":
                continue
            try:
                st = item.stat()
            except OSError:
                continue
            files.append((st.st_mtime, st.st_size, item))
            total += st.st_size
        if total <= settings.thumb_max_bytes:
            return
        target = int(settings.thumb_max_bytes * 0.8)
        for _mtime, size, item in sorted(files):
            if total <= target:
                break
            try:
                item.unlink()
                total -= size
            except OSError:
                pass

    stop_maintenance = threading.Event()

    def _maintenance() -> None:
        while not stop_maintenance.wait(300.0):
            try:
                db.prune_history(500)
                db.prune_jobs(7)
                removed = cache.evict()
                for stale in removed:
                    db.cache_forget(stale)
            except Exception:
                log.exception("maintenance pass failed")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        jobs.recover()
        db.prune_history(500)
        db.prune_jobs(7)
        for row in db.cache_rows():
            if not os.path.isfile(row.get("path") or ""):
                db.cache_forget(row["key"])
        maint = threading.Thread(target=_maintenance, name="koka-maintenance", daemon=True)
        maint.start()
        log.info("koka hub started: source=%s data=%s cache=%s",
                 settings.source, settings.data_dir, settings.cache_dir)
        try:
            yield
        finally:
            stop_maintenance.set()
            maint.join(timeout=2.0)
            jobs.shutdown()

    app = FastAPI(title="Koka Hub", version="0.1.1", lifespan=lifespan)
    app.state.settings = settings
    app.state.db = db
    app.state.cache = cache
    app.state.jobs = jobs
    app.state.source = source

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()] or ["*"]

    @app.middleware("http")
    async def _api_token(request: Request, call_next):
        # Optional shared token.  Media URLs stay token-free because the
        # AVPlay <object> cannot send custom headers; bind the hub to LAN and
        # keep the cache off the internet.
        if (settings.api_token and request.url.path.startswith("/api/v1/")
                and request.url.path != "/api/v1/health"
                and request.method != "OPTIONS"):
            token = request.headers.get("x-koka-token") or request.query_params.get("token")
            if token != settings.api_token:
                return JSONResponse(
                    {"error": {"code": "E_AUTH", "message": "invalid API token",
                               "retryable": False}},
                    status_code=401,
                )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if settings.fixtures_dir and os.path.isdir(settings.fixtures_dir):
        app.mount("/fixtures", StaticFiles(directory=settings.fixtures_dir), name="fixtures")

    # ---------------------------------------------------------------- errors
    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "error" in detail:
            payload = detail
        else:
            payload = {"error": {"code": "E_HTTP", "message": str(detail), "retryable": False}}
        return JSONResponse(payload, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            {"error": {"code": "E_REQUEST", "message": "invalid request", "retryable": False}},
            status_code=400,
        )

    # ---------------------------------------------------------------- meta
    @app.get("/")
    def root():
        return {"name": "koka-hub", "version": "0.1.1", "api": "/api/v1"}

    @app.get("/api/v1/health")
    def health():
        usage = shutil.disk_usage(settings.cache_dir)
        ytdlp = _ytdlp_version()
        source_ready = settings.source == "stub" or ytdlp is not None
        return {
            "ok": True,
            "ready": source_ready,
            "source": settings.source,
            "source_error": None if source_ready else "E_NO_YTDLP",
            "yt_dlp": ytdlp,
            "ffmpeg": _ffmpeg_version("ffmpeg"),
            "pot": _pot_alive(settings.pot_url),
            "queue_active": db.count_active_jobs(),
            "queue_max": settings.max_jobs,
            "cache_bytes": cache.usage_bytes(),
            "cache_limit_bytes": cache.limit_bytes,
            "disk_free_bytes": usage.free,
        }

    # ---------------------------------------------------------------- search
    @app.get("/api/v1/search")
    def search(q: str, limit: int = 20):
        q = q.strip()
        if not q:
            raise HTTPException(400, {"error": {"code": "E_QUERY", "message": "empty query",
                                                "retryable": False}})
        limit = max(1, min(limit, 30))
        try:
            items = source.search(q, limit)
        except SourceError as exc:
            raise HTTPException(502, {"error": {"code": exc.code, "message": exc.message,
                                                "retryable": exc.retryable}})
        return {"query": q, "items": items}

    @app.get("/api/v1/trending")
    def trending(limit: int = 20):
        limit = max(1, min(limit, 30))
        try:
            return {"items": source.trending(limit)}
        except SourceError as exc:
            raise HTTPException(502, {"error": {"code": exc.code, "message": exc.message,
                                                "retryable": exc.retryable}})

    # ---------------------------------------------------------------- video
    def video_payload(meta: dict) -> dict:
        video_id = meta["id"]
        qualities = meta.get("qualities") or []
        for quality in qualities:
            quality["ready"] = cache.has("%s/%s" % (video_id, quality["height"]))
        ready = [q for q in qualities if q.get("ready")]
        playback = {"state": "none"}
        if ready:
            playback = {
                "state": "ready",
                "url": "/media/%s/%s.mp4" % (video_id, ready[0]["height"]),
            }
        payload = dict(meta)
        payload["qualities"] = qualities
        payload["playback"] = playback
        payload["progress"] = db.get_progress(video_id)
        payload["favorite"] = db.is_favorite(video_id)
        return payload

    def cached_height(video_id: str, target: int) -> int | None:
        heights = [target]
        cached = db.get_video(video_id)
        if cached:
            for item in (cached.get("meta") or {}).get("qualities") or []:
                height = item.get("height")
                if isinstance(height, int):
                    heights.append(height)
        for height in sorted(set(heights), reverse=True):
            if height <= target and cache.has("%s/%s" % (video_id, height)):
                return height
        return None

    @app.get("/api/v1/videos/{video_id}")
    def video(video_id: str):
        if not _valid_video_id(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        cached = db.get_video(video_id)
        if cached and time.time() - cached["updated_at"] < 6 * 3600:
            meta = cached["meta"]
        else:
            try:
                meta = source.video(video_id)
            except SourceError as exc:
                if cached and exc.code in ("E_AUTH", "E_DL", "E_TIMEOUT"):
                    meta = cached["meta"]
                else:
                    status = 404 if exc.code in ("E_SOURCE", "E_NO_FORMAT") else 502
                    raise HTTPException(status, {"error": {"code": exc.code,
                                                           "message": exc.message,
                                                           "retryable": exc.retryable}})
            db.upsert_video(meta)
        return video_payload(meta)

    @app.post("/api/v1/videos/{video_id}/prepare")
    def prepare(video_id: str, body: PrepareBody):
        if not _valid_video_id(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        quality = str(body.quality).strip()
        if not (quality.isascii() and quality.isdigit()) or int(quality) not in QUALITIES:
            raise HTTPException(400, {"error": {"code": "E_QUALITY",
                                                "message": "unsupported quality",
                                                "retryable": False}})
        target = int(quality)
        ready = cached_height(video_id, target)
        if ready is not None:
            return {"job_id": "cached-%s" % ready, "state": "ready",
                    "quality": str(ready),
                    "url": "/media/%s/%s.mp4" % (video_id, ready)}
        try:
            job = jobs.submit(video_id, str(target))
        except JobLimit:
            raise HTTPException(429, {"error": {"code": "E_BUSY",
                                                "message": "job queue is full",
                                                "retryable": True}})
        return {"job_id": job["id"], "state": job["state"], "quality": str(target)}

    @app.get("/api/v1/jobs/{job_id}")
    def job(job_id: str):
        data = jobs.get(job_id)
        if not data:
            raise HTTPException(404, {"error": {"code": "E_NO_JOB", "message": "job not found",
                                                "retryable": False}})
        data.pop("path", None)
        return data

    # ---------------------------------------------------------------- media
    @app.api_route("/media/{video_id}/{quality}.mp4", methods=["GET", "HEAD"])
    def media_file(video_id: str, quality: str):
        if not _valid_video_id(video_id) or not (quality.isascii() and quality.isdigit()):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad media path",
                                                "retryable": False}})
        key = "%s/%s" % (video_id, quality)
        path = cache.path_for(key)
        if not path.is_file():
            raise HTTPException(404, {"error": {"code": "E_NOT_READY",
                                                "message": "media is not prepared",
                                                "retryable": True}})
        # touch() moves atime only; mtime stays stable for the HTTP ETag.
        cache.touch(key)
        db.cache_touch(key)
        cache.pin(key)
        try:
            return FileResponse(path, media_type="video/mp4",
                                headers={"Cache-Control": "no-store"},
                                background=BackgroundTask(cache.unpin, key))
        except (OSError, RuntimeError):
            cache.unpin(key)
            raise HTTPException(404, {"error": {"code": "E_NOT_READY",
                                                "message": "media disappeared",
                                                "retryable": True}})

    @app.delete("/api/v1/jobs/{job_id}")
    def cancel_job(job_id: str):
        if not db.get_job(job_id):
            raise HTTPException(404, {"error": {"code": "E_NO_JOB", "message": "job not found",
                                                "retryable": False}})
        if not jobs.cancel(job_id):
            raise HTTPException(409, {"error": {"code": "E_NO_JOB", "message": "job is not active",
                                                "retryable": False}})
        return {"ok": True, "cancelled": True}

    @app.get("/api/v1/jobs/{job_id}/events")
    async def job_events(job_id: str):
        if not db.get_job(job_id):
            raise HTTPException(404, {"error": {"code": "E_NO_JOB", "message": "job not found",
                                                "retryable": False}})

        async def stream():
            last = None
            while True:
                data = jobs.get(job_id)
                if not data:
                    yield "event: error\ndata: %s\n\n" % json.dumps(
                        {"error": {"code": "E_NO_JOB", "message": "job not found"}},
                        ensure_ascii=False)
                    return
                data.pop("path", None)
                payload = json.dumps(data, ensure_ascii=False)
                if payload != last:
                    last = payload
                    yield "data: %s\n\n" % payload
                if data.get("state") in ("ready", "failed"):
                    return
                await asyncio.sleep(0.5)

        return StreamingResponse(
            stream(), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    def _source_failure(exc: SourceError):
        status = 404 if exc.code in ("E_SOURCE", "E_NO_FORMAT", "E_NO_SUB") else 502
        raise HTTPException(status, {"error": {"code": exc.code, "message": exc.message,
                                               "retryable": exc.retryable}})

    @app.get("/api/v1/videos/{video_id}/related")
    def related(video_id: str, limit: int = 20):
        if not _valid_video_id(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        limit = max(1, min(limit, 30))
        try:
            return {"items": source.related(video_id, limit)}
        except SourceError as exc:
            _source_failure(exc)

    @app.get("/api/v1/channels/{channel_id}")
    def channel(channel_id: str, limit: int = 20):
        if not re.match(r"^[A-Za-z0-9_@.-]{1,80}$", channel_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad channel id",
                                                "retryable": False}})
        limit = max(1, min(limit, 30))
        try:
            return {"id": channel_id, "items": source.channel(channel_id, limit)}
        except SourceError as exc:
            _source_failure(exc)

    @app.get("/api/v1/playlists/{playlist_id}")
    def playlist(playlist_id: str, limit: int = 50):
        if not re.match(r"^[A-Za-z0-9_-]{1,80}$", playlist_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad playlist id",
                                                "retryable": False}})
        limit = max(1, min(limit, 50))
        try:
            return {"id": playlist_id, "items": source.playlist(playlist_id, limit)}
        except SourceError as exc:
            _source_failure(exc)

    @app.get("/api/v1/suggest")
    def suggest(q: str):
        q = q.strip()
        if not q:
            return {"items": []}
        url = "https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&q=" + \
              urllib.parse.quote(q)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "koka/0.1"})
            with urllib.request.urlopen(request, timeout=4) as response:
                data = json.loads(response.read(1_000_000).decode("utf-8", "replace"))
            items = []
            for row in (data[1] if len(data) > 1 else []):
                if isinstance(row, list) and row:
                    items.append(str(row[0]))
                elif isinstance(row, str):
                    items.append(row)
            return {"items": items[:10]}
        except Exception:
            return {"items": []}

    @app.get("/api/v1/sponsor/{video_id}")
    def sponsor_segments(video_id: str):
        if not _valid_video_id(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        return {"items": sponsor.get(video_id)}

    @app.get("/api/v1/settings")
    def get_settings():
        return {"settings": db.settings()}

    @app.put("/api/v1/settings")
    def put_settings(body: dict):
        if not isinstance(body, dict):
            raise HTTPException(400, {"error": {"code": "E_REQUEST", "message": "invalid settings",
                                                "retryable": False}})
        for key, value in body.items():
            if not re.match(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$", str(key)):
                raise HTTPException(400, {"error": {"code": "E_SETTING",
                                                    "message": "bad setting key",
                                                    "retryable": False}})
            if isinstance(value, (dict, list)) or value is None:
                raise HTTPException(400, {"error": {"code": "E_SETTING",
                                                    "message": "bad setting value",
                                                    "retryable": False}})
            if len(str(value)) > 500:
                raise HTTPException(400, {"error": {"code": "E_SETTING",
                                                    "message": "setting value too long",
                                                    "retryable": False}})
            db.set_setting(str(key), str(value))
        return {"settings": db.settings()}

    @app.get("/api/v1/subtitles/{video_id}")
    def subtitles(video_id: str, lang: str = "en"):
        if not _valid_video_id(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        if not re.match(r"^[A-Za-z][A-Za-z-]{1,9}$", lang):
            raise HTTPException(400, {"error": {"code": "E_LANG", "message": "bad language",
                                                "retryable": False}})
        path = os.path.join(subs_dir, "%s.%s.vtt" % (video_id, lang))
        if not os.path.isfile(path):
            try:
                found = source.subtitles(video_id, lang, subs_dir)
            except SourceError as exc:
                _source_failure(exc)
                return
            if found and os.path.isfile(found):
                path = found
        if not os.path.isfile(path):
            raise HTTPException(404, {"error": {"code": "E_NO_SUB",
                                                "message": "subtitles are not available",
                                                "retryable": False}})
        return {"lang": lang, "url": "/media/subs/%s/%s.vtt" % (video_id, lang)}

    @app.api_route("/media/subs/{video_id}/{lang}.vtt", methods=["GET", "HEAD"])
    def subtitle_file(video_id: str, lang: str):
        if not _valid_video_id(video_id) or not re.match(r"^[A-Za-z][A-Za-z-]{1,9}$", lang):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad subtitle path",
                                                "retryable": False}})
        path = os.path.join(subs_dir, "%s.%s.vtt" % (video_id, lang))
        if not os.path.isfile(path):
            raise HTTPException(404, {"error": {"code": "E_NO_SUB",
                                                "message": "subtitles are not available",
                                                "retryable": False}})
        return FileResponse(path, media_type="text/vtt",
                            headers={"Cache-Control": "public, max-age=86400"})

    # ---------------------------------------------------------------- thumbs
    @app.get("/api/v1/thumb/{video_id}")
    def thumb(video_id: str, w: int = 320):
        if not _valid_video_id(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        path = os.path.join(thumb_dir, video_id + ".jpg")
        if not os.path.isfile(path) and settings.source == "youtube" and not _thumb_failed(video_id):
            with _thumb_lock(video_id):
                if not os.path.isfile(path) and not _thumb_failed(video_id):
                    _thumb_prune()
                    url = "https://i.ytimg.com/vi/%s/mqdefault.jpg" % video_id
                    tmp = path + ".part"
                    try:
                        request = urllib.request.Request(url, headers={"User-Agent": "koka/0.1"})
                        with urllib.request.urlopen(request, timeout=6) as src:
                            length = src.headers.get("Content-Length")
                            if length and int(length) > MAX_THUMB_BYTES:
                                raise ValueError("thumbnail too large")
                            data = src.read(MAX_THUMB_BYTES + 1)
                            if len(data) > MAX_THUMB_BYTES:
                                raise ValueError("thumbnail too large")
                        with open(tmp, "wb") as dst:
                            dst.write(data)
                            dst.flush()
                            os.fsync(dst.fileno())
                        os.replace(tmp, path)
                    except Exception:
                        try:
                            os.unlink(tmp)
                        except OSError:
                            pass
                        with thumb_lock_guard:
                            thumb_failures[video_id] = time.time()
        if not os.path.isfile(path):
            path = placeholder
        return FileResponse(path, media_type="image/jpeg",
                            headers={"Cache-Control": "public, max-age=86400"})

    # ---------------------------------------------------------------- state
    @app.put("/api/v1/progress/{video_id}")
    def set_progress(video_id: str, body: ProgressBody):
        if not _valid_video_id(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        position = max(0, int(body.position_ms))
        duration = body.duration_ms
        if duration is not None and duration < 0:
            duration = None
        if position == 0 and not duration:
            # An early Back before playback must not erase a saved resume point.
            return {"ok": True, "ignored": True}
        db.set_progress(video_id, position, duration)
        return {"ok": True}

    @app.get("/api/v1/history")
    def history(limit: int = 50):
        limit = max(1, min(limit, 200))
        items = []
        for row in db.history(limit):
            duration = row.get("duration_ms") or row.get("v_duration") or 0
            position = row.get("position_ms") or 0
            items.append({
                "id": row["video_id"],
                "title": row.get("title") or row["video_id"],
                "channel": row.get("channel") or "",
                "thumb": "/api/v1/thumb/%s" % row["video_id"],
                "position_ms": position,
                "duration_ms": duration,
                "fraction": (position / float(duration)) if duration else 0.0,
                "updated_at": row.get("updated_at"),
            })
        return {"items": items}

    def favorites_payload():
        items = []
        for row in db.favorites():
            items.append({
                "id": row["video_id"],
                "title": row.get("title") or row["video_id"],
                "channel": row.get("channel") or "",
                "thumb": "/api/v1/thumb/%s" % row["video_id"],
            })
        return items

    @app.get("/api/v1/favorites")
    def favorites():
        return {"items": favorites_payload()}

    @app.put("/api/v1/favorites/{video_id}")
    def favorite_add(video_id: str):
        if not _valid_video_id(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        db.add_favorite(video_id)
        return {"ok": True, "favorite": True}

    @app.delete("/api/v1/favorites/{video_id}")
    def favorite_remove(video_id: str):
        if not _valid_video_id(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        db.remove_favorite(video_id)
        return {"ok": True, "favorite": False}

    return app
