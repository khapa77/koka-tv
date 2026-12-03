import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from koka.app import create_app
from koka.cache import MediaCache
from koka.config import Settings
from koka.db import Database
from koka.jobs import JobManager


class SlowSource:
    """Source that ignores shutdown; used to prove the hard job deadline."""

    def prepare(self, video_id, quality, workdir, progress, cancel=None):
        progress(0.1)
        time.sleep(10)
        raise AssertionError("worker should have been killed")

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "fixtures", "sample_720.mp4")
if not os.path.isfile(FIXTURE):
    FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "fixtures", "sample_1080.mp4")


def make_app(**overrides):
    tmp = tempfile.mkdtemp(prefix="koka-jobs-test-")
    settings = Settings(
        data_dir=os.path.join(tmp, "data"),
        cache_dir=os.path.join(tmp, "cache"),
        source="stub",
        stub_fixture=FIXTURE,
        cache_limit_gb=overrides.pop("cache_limit_gb", 1.0),
        workers=2,
        max_jobs=overrides.pop("max_jobs", 8),
        log_level="ERROR",
    )
    app = create_app(settings)
    app.state.test_tmp = tmp
    return app


def wait_ready(db, job_id, timeout=30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = db.get_job(job_id)
        if job and job["state"] in ("ready", "failed"):
            return job
        time.sleep(0.05)
    return db.get_job(job_id)


class JobTest(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.db = self.app.state.db
        self.jobs = self.app.state.jobs

    def tearDown(self):
        self.jobs.shutdown()

    def test_concurrent_submit_is_single_flight(self):
        results = []
        barrier = threading.Barrier(4)

        def worker():
            barrier.wait()
            results.append(self.jobs.submit("stub1", "1080"))

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        ids = {item["id"] for item in results}
        self.assertEqual(len(ids), 1, ids)
        job = wait_ready(self.db, ids.pop())
        self.assertEqual(job["state"], "ready", job)

    def test_hard_timeout_kills_worker(self):
        tmp = tempfile.mkdtemp(prefix="koka-timeout-test-")
        db = Database(os.path.join(tmp, "db.sqlite3"))
        cache = MediaCache(os.path.join(tmp, "cache"), 1024 * 1024)
        jobs = JobManager(db, cache, SlowSource(), workers=1, job_timeout_s=1, max_jobs=4)
        started = time.time()
        try:
            job = jobs.submit("timeoutvid", "1080")
            done = None
            deadline = time.time() + 5
            while time.time() < deadline:
                done = db.get_job(job["id"])
                if done and done["state"] in ("ready", "failed"):
                    break
                time.sleep(0.05)
            self.assertIsNotNone(done)
            self.assertEqual(done["state"], "failed", done)
            self.assertEqual(done["error"], "E_TIMEOUT", done)
            self.assertLess(time.time() - started, 4.0)
            self.assertEqual(jobs._procs, {})
        finally:
            jobs.shutdown()

    def test_cancel_active_job(self):
        tmp = tempfile.mkdtemp(prefix="koka-cancel-test-")
        db = Database(os.path.join(tmp, "db.sqlite3"))
        cache = MediaCache(os.path.join(tmp, "cache"), 1024 * 1024)
        jobs = JobManager(db, cache, SlowSource(), workers=1, job_timeout_s=30, max_jobs=4)
        try:
            job = jobs.submit("cancelvid", "1080")
            time.sleep(0.2)
            self.assertTrue(jobs.cancel(job["id"]))
            done = None
            deadline = time.time() + 5
            while time.time() < deadline:
                done = db.get_job(job["id"])
                if done and done["state"] in ("ready", "failed"):
                    break
                time.sleep(0.05)
            self.assertEqual(done["state"], "failed", done)
            self.assertEqual(done["error"], "E_CANCELLED", done)
        finally:
            jobs.shutdown()

    def test_recover_marks_stale_jobs_failed(self):
        self.db.create_job("stale0001", "stub1", "720")
        self.db.update_job("stale0001", state="downloading", progress=0.4)
        self.assertEqual(self.jobs.recover(), 1)
        job = self.db.get_job("stale0001")
        self.assertEqual(job["state"], "failed")
        self.assertEqual(job["error"], "E_RESTART")

    def test_ready_job_with_missing_file_becomes_failed(self):
        job = self.jobs.submit("stub2", "720")
        ready = wait_ready(self.db, job["id"])
        self.assertEqual(ready["state"], "ready", ready)
        os.unlink(ready["path"])
        checked = self.jobs.get(job["id"])
        self.assertEqual(checked["state"], "failed")
        self.assertEqual(checked["error"], "E_MISSING")

    def test_oversized_file_fails_before_publish(self):
        app = make_app(cache_limit_gb=0.0001)  # ~107 KiB, fixture is larger
        try:
            job = app.state.jobs.submit("stub1", "1080")
            done = wait_ready(app.state.db, job["id"])
            self.assertEqual(done["state"], "failed", done)
            self.assertEqual(done["error"], "E_DISK")
        finally:
            app.state.jobs.shutdown()


if __name__ == "__main__":
    unittest.main()
