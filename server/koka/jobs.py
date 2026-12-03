"""Async preparation jobs: resolve -> download -> mux/transcode -> verify -> publish.

Each job's source work runs in a separate `multiprocessing` child process.  A
thread in the hub supervises it: the deadline is enforced by killing the whole
process group, so a hung yt-dlp/ffmpeg extraction cannot keep a job alive past
`KOKA_JOB_TIMEOUT_S`.
"""
from __future__ import annotations

import logging
import multiprocessing
import os
import queue
import shutil
import signal
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import media
from .cache import MediaCache
from .db import Database
from .media import MediaError
from .sources import Prepared, SourceError

log = logging.getLogger("koka.jobs")


class JobLimit(Exception):
    """Raised when the configured queue/worker budget is exhausted."""


def _worker_entry(source, video_id: str, quality: str, workdir: str, q) -> None:
    """Child process entry point: run one source.prepare() and report back.

    The parent owns the database and cache.  The child only writes into
    `workdir` and sends `("progress", value)`, `("done", Prepared)` or
    `("error", code, message)` messages through the queue.
    """
    try:
        os.setsid()  # parent can kill the whole yt-dlp/ffmpeg process group
    except OSError:
        pass

    def progress(value: float) -> None:
        try:
            q.put(("progress", float(value)))
        except Exception:
            pass

    try:
        prepared = source.prepare(video_id, quality, workdir, progress, cancel=None)
        q.put(("done", prepared))
    except media.Cancelled:
        q.put(("error", "E_TIMEOUT", "cancelled"))
    except SourceError as exc:
        q.put(("error", exc.code, exc.message))
    except MediaError as exc:
        q.put(("error", exc.code, exc.message))
    except Exception as exc:  # yt-dlp raises DownloadError and friends
        q.put(("error", "E_INTERNAL", repr(exc)[-400:]))


class JobManager:
    def __init__(self, db: Database, cache: MediaCache, source, workers: int = 2,
                 job_timeout_s: int = 900, max_jobs: int = 16):
        self.db = db
        self.cache = cache
        self.source = source
        self.job_timeout_s = max(1, int(job_timeout_s))
        self.max_jobs = max(1, int(max_jobs))
        self._lock = threading.Lock()
        self._ctx = multiprocessing.get_context("spawn")
        self._procs: dict[str, multiprocessing.Process] = {}
        self._cancels: dict[str, threading.Event] = {}
        self._shutdown = threading.Event()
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
            cancel = threading.Event()
            self._cancels[job_id] = cancel
            self.executor.submit(self._run, job_id, cancel)
        return job

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            cancel = self._cancels.get(job_id)
        if cancel is None:
            return False
        cancel.set()
        return True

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

    @staticmethod
    def _kill(proc: multiprocessing.Process) -> None:
        """Kill the child and every process it spawned (yt-dlp, ffmpeg)."""
        pid = proc.pid
        if pid is not None:
            try:
                pgid = os.getpgid(pid)
                # Never killpg our own group: the child may not have reached
                # os.setsid() yet when a very fast cancel arrives.
                if pgid != os.getpgrp():
                    os.killpg(pgid, signal.SIGKILL)
                else:
                    proc.kill()
            except OSError:
                try:
                    proc.terminate()
                except Exception:
                    pass
        try:
            proc.join(timeout=2.0)
        except Exception:
            pass
        if proc.is_alive():
            try:
                proc.kill()
            except Exception:
                pass

    def _prepare_isolated(self, job_id: str, video_id: str, quality: str,
                          workdir: str, cancel: threading.Event, progress) -> Prepared:
        q = self._ctx.Queue()
        proc = self._ctx.Process(
            target=_worker_entry,
            args=(self.source, video_id, quality, workdir, q),
            daemon=True,
        )
        proc.start()
        with self._lock:
            self._procs[job_id] = proc
        deadline = time.monotonic() + self.job_timeout_s
        result: Prepared | None = None
        error: tuple[str, str] | None = None
        try:
            while True:
                if self._shutdown.is_set() or cancel.is_set():
                    self._kill(proc)
                    raise media.Cancelled("job cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._kill(proc)
                    raise media.Cancelled("job deadline exceeded")
                try:
                    kind, *payload = q.get(timeout=min(0.25, remaining))
                except queue.Empty:
                    if proc.exitcode is not None:
                        # Drain any last message, then fail instead of waiting
                        # for a deadline when the child crashed.
                        try:
                            kind, *payload = q.get_nowait()
                        except queue.Empty:
                            break
                    else:
                        continue
                except (EOFError, OSError):
                    break

                if kind == "progress":
                    progress(float(payload[0]))
                elif kind == "done":
                    result = payload[0]
                    break
                elif kind == "error":
                    error = (str(payload[0]), str(payload[1]) if len(payload) > 1 else "")
                    break
        finally:
            with self._lock:
                self._procs.pop(job_id, None)
            if proc.is_alive():
                self._kill(proc)
            else:
                try:
                    proc.join(timeout=1.0)
                except Exception:
                    pass
            try:
                q.close()
                q.join_thread()
            except Exception:
                pass

        if error is not None:
            raise SourceError(error[0], error[1])
        if result is None:
            raise SourceError("E_INTERNAL", "job worker produced no result")
        return result

    def _run(self, job_id: str, cancel: threading.Event | None = None) -> None:
        job = self.db.get_job(job_id)
        if not job:
            return
        video_id = job["video_id"]
        requested = job["quality"]
        workdir = None
        cancel = cancel or threading.Event()
        started_at = time.monotonic()
        last_write = [0.0]

        def progress(value: float) -> None:
            if cancel.is_set():
                raise media.Cancelled("job cancelled")
            # yt-dlp calls the hook for every fragment.  Keep DB writes
            # bounded; the UI polls at 1 s anyway.
            now = time.monotonic()
            if now - last_write[0] < 0.5 and value < 0.99:
                return
            last_write[0] = now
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
            workdir = media.temp_workdir(parent=str(self.cache.tmp_root))
            self.db.update_job(job_id, state="resolving", progress=0.02)
            prepared = self._prepare_isolated(job_id, video_id, requested, workdir,
                                               cancel, progress)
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
            reason = "E_CANCELLED" if cancel.is_set() else "E_TIMEOUT"
            log.warning("job %s stopped: %s after %s s", job_id, reason, self.job_timeout_s)
            self.db.update_job(job_id, state="failed", error=reason)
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
            with self._lock:
                self._cancels.pop(job_id, None)
            if workdir:
                shutil.rmtree(workdir, ignore_errors=True)

    def shutdown(self) -> None:
        self._shutdown.set()
        with self._lock:
            procs = list(self._procs.values())
        for proc in procs:
            self._kill(proc)
        self.executor.shutdown(wait=False, cancel_futures=True)
