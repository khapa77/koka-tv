"""FastAPI application: JSON API + MP4 Range server."""
from __future__ import annotations

import logging
import os
import re
import shutil
import socket
import subprocess
import time
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import media
from .cache import MediaCache
from .config import Settings, load_settings
from .db import Database
from .jobs import JobManager
from .sources import SourceError, StubSource, YouTubeSource

log = logging.getLogger("koka")

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
QUALITIES = (144, 240, 360, 480, 720, 1080)


class PrepareBody(BaseModel):
    quality: str = "1080"


class ProgressBody(BaseModel):
    position_ms: int = 0
    duration_ms: int | None = None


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
    return YouTubeSource(settings.clients, settings.max_height, settings.max_fps)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    db = Database(os.path.join(settings.data_dir, "koka.sqlite3"))
    cache = MediaCache(settings.cache_dir, int(settings.cache_limit_gb * 1024 ** 3))
    source = make_source(settings)
    jobs = JobManager(db, cache, source, settings.workers)

    thumb_dir = os.path.join(settings.data_dir, "thumbs")
    os.makedirs(thumb_dir, exist_ok=True)
    placeholder = os.path.join(thumb_dir, "_placeholder.jpg")
    if not os.path.isfile(placeholder):
        media.make_placeholder_jpeg(placeholder)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        log.info("koka hub started: source=%s data=%s cache=%s",
                 settings.source, settings.data_dir, settings.cache_dir)
        yield
        jobs.shutdown()

    app = FastAPI(title="Koka Hub", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.db = db
    app.state.cache = cache
    app.state.jobs = jobs
    app.state.source = source

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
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

    # ---------------------------------------------------------------- meta
    @app.get("/")
    def root():
        return {"name": "koka-hub", "version": "0.1.0", "api": "/api/v1"}

    @app.get("/api/v1/health")
    def health():
        usage = shutil.disk_usage(settings.cache_dir)
        return {
            "ok": True,
            "source": settings.source,
            "yt_dlp": _ytdlp_version(),
            "ffmpeg": _ffmpeg_version("ffmpeg"),
            "pot": _pot_alive(settings.pot_url),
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

    @app.get("/api/v1/videos/{video_id}")
    def video(video_id: str):
        if not VIDEO_ID.match(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        cached = db.get_video(video_id)
        if cached and time.time() - cached["updated_at"] < 6 * 3600:
            meta = cached["meta"]
        else:
            try:
                meta = source.video(video_id)
            except SourceError as exc:
                if cached and exc.code in ("E_AUTH", "E_DL"):
                    meta = cached["meta"]
                else:
                    raise HTTPException(502, {"error": {"code": exc.code, "message": exc.message,
                                                        "retryable": exc.retryable}})
            db.upsert_video(meta)
        return video_payload(meta)

    @app.post("/api/v1/videos/{video_id}/prepare")
    def prepare(video_id: str, body: PrepareBody):
        if not VIDEO_ID.match(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        quality = str(body.quality)
        if not quality.isdigit() or int(quality) not in QUALITIES:
            raise HTTPException(400, {"error": {"code": "E_QUALITY", "message": "unsupported quality",
                                                "retryable": False}})
        key = "%s/%s" % (video_id, quality)
        if cache.has(key):
            return {"job_id": "cached-%s" % quality, "state": "ready",
                    "url": "/media/%s/%s.mp4" % (video_id, quality)}
        job = jobs.submit(video_id, quality)
        return {"job_id": job["id"], "state": job["state"], "quality": quality}

    @app.get("/api/v1/jobs/{job_id}")
    def job(job_id: str):
        data = jobs.get(job_id)
        if not data:
            raise HTTPException(404, {"error": {"code": "E_NO_JOB", "message": "job not found",
                                                "retryable": False}})
        return data

    # ---------------------------------------------------------------- media
    @app.api_route("/media/{video_id}/{quality}.mp4", methods=["GET", "HEAD"])
    def media_file(video_id: str, quality: str):
        if not VIDEO_ID.match(video_id) or not quality.isdigit():
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad media path",
                                                "retryable": False}})
        key = "%s/%s" % (video_id, quality)
        path = cache.path_for(key)
        if not path.is_file():
            raise HTTPException(404, {"error": {"code": "E_NOT_READY",
                                                "message": "media is not prepared",
                                                "retryable": True}})
        cache.touch(key)
        db.cache_touch(key)
        return FileResponse(path, media_type="video/mp4",
                            headers={"Cache-Control": "no-store"})

    # ---------------------------------------------------------------- thumbs
    @app.get("/api/v1/thumb/{video_id}")
    def thumb(video_id: str):
        if not VIDEO_ID.match(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        path = os.path.join(thumb_dir, video_id + ".jpg")
        if not os.path.isfile(path) and settings.source == "youtube":
            url = "https://i.ytimg.com/vi/%s/mqdefault.jpg" % video_id
            tmp = path + ".part"
            try:
                with urllib.request.urlopen(url, timeout=6) as src, open(tmp, "wb") as dst:
                    dst.write(src.read())
                os.replace(tmp, path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        if not os.path.isfile(path):
            path = placeholder
        return FileResponse(path, media_type="image/jpeg",
                            headers={"Cache-Control": "public, max-age=86400"})

    # ---------------------------------------------------------------- state
    @app.put("/api/v1/progress/{video_id}")
    def set_progress(video_id: str, body: ProgressBody):
        if not VIDEO_ID.match(video_id):
            raise HTTPException(400, {"error": {"code": "E_ID", "message": "bad video id",
                                                "retryable": False}})
        db.set_progress(video_id, max(0, body.position_ms), body.duration_ms)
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
        db.add_favorite(video_id)
        return {"ok": True, "favorite": True}

    @app.delete("/api/v1/favorites/{video_id}")
    def favorite_remove(video_id: str):
        db.remove_favorite(video_id)
        return {"ok": True, "favorite": False}

    return app
