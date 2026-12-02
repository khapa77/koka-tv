"""Async preparation jobs: resolve -> download -> mux/transcode -> verify -> publish."""
from __future__ import annotations

import logging
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import media
from .cache import MediaCache
from .db import Database
from .media import MediaError
from .sources import SourceError

log = logging.getLogger("koka.jobs")


class JobManager:
    def __init__(self, db: Database, cache: MediaCache, source, workers: int = 2):
        self.db = db
        self.cache = cache
        self.source = source
        self.executor = ThreadPoolExecutor(max_workers=max(1, workers),
                                           thread_name_prefix="koka-job")

    def submit(self, video_id: str, quality: str) -> dict:
        active = self.db.find_active_job(video_id, quality)
        if active:
            return active
        job_id = uuid.uuid4().hex[:12]
        job = self.db.create_job(job_id, video_id, quality)
        self.executor.submit(self._run, job_id)
        return job

    def get(self, job_id: str) -> dict | None:
        job = self.db.get_job(job_id)
        if job and job["state"] == "ready" and job.get("path"):
            job["url"] = "/media/%s/%s.mp4" % (job["video_id"], job["quality"])
        return job

    def _run(self, job_id: str) -> None:
        job = self.db.get_job(job_id)
        if not job:
            return
        video_id = job["video_id"]
        quality = job["quality"]
        workdir = media.temp_workdir()

        def progress(value: float) -> None:
            self.db.update_job(job_id, state="downloading", progress=round(max(0.0, min(1.0, value)), 3))

        try:
            self.db.update_job(job_id, state="resolving", progress=0.02)
            prepared = self.source.prepare(video_id, quality, workdir, progress)

            self.db.update_job(job_id, state="verifying", progress=0.95)
            media.verify_mp4(prepared.path)

            key = "%s/%s" % (video_id, quality)
            dest = self.cache.publish(prepared.path, key)
            self.db.cache_register(key, str(dest), dest.stat().st_size)
            self.db.upsert_video(prepared.meta)
            self.db.update_job(job_id, state="ready", progress=1.0, path=str(dest))
            self.db.update_job(job_id, error=None)
            self.cache.evict()
            log.info("job %s ready: %s", job_id, dest)
        except SourceError as exc:
            log.warning("job %s failed: %s %s", job_id, exc.code, exc.message)
            self.db.update_job(job_id, state="failed", error=exc.code)
        except MediaError as exc:
            log.warning("job %s failed: %s %s", job_id, exc.code, exc.message)
            self.db.update_job(job_id, state="failed", error=exc.code)
        except Exception:
            log.exception("job %s failed with an unexpected error", job_id)
            self.db.update_job(job_id, state="failed", error="E_INTERNAL")
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False)
