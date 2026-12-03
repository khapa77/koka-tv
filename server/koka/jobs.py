"""Async preparation jobs: resolve -> download -> mux/transcode -> verify -> publish."""
from __future__ import annotations

import logging
import os
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import media
from .cache import MediaCache
from .db import Database
from .media import MediaError
from .sources import SourceError

log = logging.getLogger("koka.jobs")


class JobLimit(Exception):
    """Raised when the configured queue/worker budget is exhausted."""


class JobManager:
    def __init__(self, db: Database, cache: MediaCache, source, workers: int = 2,
                 job_timeout_s: int = 900, max_jobs: int = 16):
        self.db = db
        self.cache = cache
        self.source = source
        self.job_timeout_s = max(1, int(job_timeout_s))
        self.max_jobs = max(1, int(max_jobs))
        self._lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=max(1, workers),
                                           thread_name_prefix="koka-job")

    def recover(self) -> int:
        """Terminate jobs left non-terminal by a previous process."""
        failed = self.db.fail_stale_jobs()
        if failed:
            log.warning("marked %s stale job(s) as failed after restart", failed)
        return failed

    def submit(self, video_id: str, quality: str) -> dict:
        # Check-and-insert is atomic inside this process; a single hub worker
        # is the deployment model (see docs/INSTALL_HUB.md).
        with self._lock:
            active = self.db.find_active_job(video_id, quality)
            if active:
                return active
            if self.db.count_active_jobs() >= self.max_jobs:
                raise JobLimit("too many active jobs")
            job_id = uuid.uuid4().hex[:12]
            job = self.db.create_job(job_id, video_id, quality)
            self.executor.submit(self._run, job_id)
        return job

    def get(self, job_id: str) -> dict | None:
        job = self.db.get_job(job_id)
        if not job:
            return None
        if job["state"] == "ready":
            path = job.get("path")
            if not path or not os.path.isfile(path):
                self.db.update_job(job_id, state="failed", error="E_MISSING")
                job = self.db.get_job(job_id) or job
            else:
                job["url"] = "/media/%s/%s.mp4" % (job["video_id"], job["quality"])
        return job

    def _run(self, job_id: str) -> None:
        job = self.db.get_job(job_id)
        if not job:
            return
        video_id = job["video_id"]
        requested = job["quality"]
        workdir = None
        cancel = threading.Event()
        timer = None
        started_at = time.monotonic()

        def progress(value: float) -> None:
            if cancel.is_set():
                raise media.Cancelled("job cancelled")
            state = "muxing" if value >= 0.9 else "downloading"
            fields = {
                "state": state,
                "progress": round(max(0.0, min(1.0, value)), 3),
            }
            if 0 < value < 0.99:
                elapsed = time.monotonic() - started_at
                fields["eta_s"] = int(elapsed * (1.0 - value) / value)
            self.db.update_job(job_id, **fields)

        try:
            timer = threading.Timer(self.job_timeout_s, cancel.set)
            timer.daemon = True
            timer.start()
            workdir = media.temp_workdir(parent=str(self.cache.tmp_root))
            self.db.update_job(job_id, state="resolving", progress=0.02)
            prepared = self.source.prepare(video_id, requested, workdir, progress,
                                           cancel=cancel)
            if cancel.is_set():
                raise media.Cancelled("job cancelled")

            self.db.update_job(job_id, state="verifying", progress=0.95)
            media.verify_mp4(prepared.path, cancel=cancel)

            height = int(prepared.height or 0)
            if height <= 0:
                raise MediaError("E_PROBE", "selector returned no height")
            # The cache key, URL and job quality all use the height that was
            # actually produced, never the client's requested label.
            key = "%s/%s" % (video_id, height)
            size = os.path.getsize(prepared.path)
            if self.cache.limit_bytes and size > self.cache.limit_bytes:
                raise MediaError("E_DISK", "file exceeds the cache limit")
            dest = self.cache.publish(prepared.path, key)
            self.db.cache_register(key, str(dest), size)
            self.db.upsert_video(prepared.meta)

            removed = self.cache.evict(protect_key=key)
            for stale in removed:
                self.db.cache_forget(stale)
            if not dest.is_file():
                raise MediaError("E_DISK", "published file is missing")
            self.db.update_job(job_id, state="ready", progress=1.0, path=str(dest),
                               quality=str(height), error=None)
            log.info("job %s ready: %s", job_id, dest)
        except media.Cancelled:
            log.warning("job %s cancelled after %s s", job_id, self.job_timeout_s)
            self.db.update_job(job_id, state="failed", error="E_TIMEOUT")
        except SourceError as exc:
            log.warning("job %s failed: %s %s", job_id, exc.code, exc.message)
            self.db.update_job(job_id, state="failed", error=exc.code)
        except MediaError as exc:
            log.warning("job %s failed: %s %s", job_id, exc.code, exc.message)
            self.db.update_job(job_id, state="failed", error=exc.code)
        except OSError as exc:
            log.warning("job %s failed with OSError: %s", job_id, exc)
            self.db.update_job(job_id, state="failed", error="E_DISK")
        except Exception:
            log.exception("job %s failed with an unexpected error", job_id)
            self.db.update_job(job_id, state="failed", error="E_INTERNAL")
        finally:
            if timer is not None:
                timer.cancel()
            if workdir:
                shutil.rmtree(workdir, ignore_errors=True)

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
