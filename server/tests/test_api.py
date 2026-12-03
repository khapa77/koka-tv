import logging
import os
import tempfile
import time
import unittest

from fastapi.testclient import TestClient

from koka import media
from koka.app import create_app
from koka.config import Settings


def make_fixture(path):
    if os.path.isfile(path):
        return True
    code, _out, _err = media.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
        "-t", "3",
        "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high",
        "-level", "4.1", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", "-ac", "2",
        "-movflags", "+faststart", path,
    ], timeout=120)
    return code == 0 and os.path.isfile(path)


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpx2").setLevel(logging.WARNING)
        cls.tmp = tempfile.mkdtemp(prefix="koka-api-test-")
        fixture = os.path.join(cls.tmp, "fixture.mp4")
        if not make_fixture(fixture):
            raise unittest.SkipTest("ffmpeg is not available")
        cls.fixture = fixture

        settings = Settings(
            data_dir=os.path.join(cls.tmp, "data"),
            cache_dir=os.path.join(cls.tmp, "cache"),
            source="stub",
            stub_fixture=fixture,
            cache_limit_gb=0.01,
            log_level="WARNING",
        )
        cls.app = create_app(settings)
        cls.client = TestClient(cls.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_health(self):
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["source"], "stub")

    def test_search_and_validation(self):
        response = self.client.get("/api/v1/search", params={"q": "stub"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["items"]), 3)
        self.assertEqual(self.client.get("/api/v1/search", params={"q": " "}).status_code, 400)

    def test_video_payload(self):
        response = self.client.get("/api/v1/videos/stub1")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], "stub1")
        self.assertIn("qualities", data)
        self.assertIn("playback", data)
        self.assertIn(data["playback"]["state"], ("none", "ready"))

    def test_prepare_media_and_range(self):
        response = self.client.post("/api/v1/videos/stub1/prepare", json={"quality": "1080"})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        job_id = payload["job_id"]

        job = payload
        if payload.get("state") != "ready":
            deadline = time.time() + 60
            while time.time() < deadline:
                job = self.client.get("/api/v1/jobs/%s" % job_id).json()
                if job.get("state") in ("ready", "failed"):
                    break
                time.sleep(0.2)
        self.assertIsNotNone(job)
        self.assertEqual(job["state"], "ready", job)
        media_url = job.get("url") or payload.get("url") or "/media/stub1/1080.mp4"

        media_response = self.client.get(media_url)
        self.assertEqual(media_response.status_code, 200)
        total = len(media_response.content)
        self.assertGreater(total, 1000)
        self.assertEqual(media_response.headers.get("accept-ranges"), "bytes")

        partial = self.client.get(media_url, headers={"Range": "bytes=0-99"})
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(len(partial.content), 100)
        self.assertTrue(partial.headers["content-range"].startswith("bytes 0-99/"))

        suffix = self.client.get(media_url, headers={"Range": "bytes=-50"})
        self.assertEqual(suffix.status_code, 206)
        self.assertEqual(len(suffix.content), 50)

        invalid = self.client.get(media_url,
                                  headers={"Range": "bytes=999999999-"})
        self.assertEqual(invalid.status_code, 416)

    def test_cached_prepare_is_immediate(self):
        self.client.post("/api/v1/videos/stub2/prepare", json={"quality": "720"})
        # Wait for the first job, then the second prepare must hit the cache.
        deadline = time.time() + 60
        while time.time() < deadline:
            payload = self.client.get("/api/v1/videos/stub2").json()
            if payload["playback"]["state"] == "ready":
                break
            time.sleep(0.2)
        response = self.client.post("/api/v1/videos/stub2/prepare", json={"quality": "720"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["state"], "ready")
        self.assertTrue(response.json()["url"].endswith("/media/stub2/720.mp4"))

    def test_bad_quality_and_unknown_video(self):
        response = self.client.post("/api/v1/videos/stub1/prepare", json={"quality": "9000"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "E_QUALITY")
        self.assertEqual(self.client.get("/api/v1/videos/unknown").status_code, 404)

    def test_progress_history_favorites(self):
        self.client.put("/api/v1/progress/stub1",
                        json={"position_ms": 5000, "duration_ms": 10000})
        history = self.client.get("/api/v1/history").json()["items"]
        self.assertEqual(history[0]["id"], "stub1")
        self.assertAlmostEqual(history[0]["fraction"], 0.5, places=2)

        self.assertEqual(self.client.put("/api/v1/favorites/stub1").json()["favorite"], True)
        favorites = self.client.get("/api/v1/favorites").json()["items"]
        self.assertEqual(len(favorites), 1)
        self.assertEqual(self.client.delete("/api/v1/favorites/stub1").json()["favorite"], False)
        self.assertEqual(len(self.client.get("/api/v1/favorites").json()["items"]), 0)

    def test_progress_zero_does_not_erase_resume(self):
        self.client.put("/api/v1/progress/stub3",
                        json={"position_ms": 5000, "duration_ms": 10000})
        response = self.client.put("/api/v1/progress/stub3",
                                   json={"position_ms": 0, "duration_ms": 0})
        self.assertEqual(response.status_code, 200)
        items = self.client.get("/api/v1/history").json()["items"]
        row = [x for x in items if x["id"] == "stub3"][0]
        self.assertEqual(row["position_ms"], 5000)
        self.assertAlmostEqual(row["fraction"], 0.5, places=2)

    def test_favorites_reject_bad_video_id(self):
        response = self.client.put("/api/v1/favorites/bad%20id")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "E_ID")

    def test_media_etag_survives_lru_touch(self):
        response = self.client.post("/api/v1/videos/stub3/prepare",
                                    json={"quality": "1080"})
        payload = response.json()
        if payload.get("state") != "ready":
            job_id = payload["job_id"]
            deadline = time.time() + 60
            while time.time() < deadline:
                job = self.client.get("/api/v1/jobs/%s" % job_id).json()
                if job.get("state") in ("ready", "failed"):
                    break
                time.sleep(0.2)
            self.assertEqual(job.get("state"), "ready", job)

        first = self.client.head("/media/stub3/1080.mp4")
        etag = first.headers["etag"]
        time.sleep(1.1)
        second = self.client.head("/media/stub3/1080.mp4")
        self.assertEqual(second.headers["etag"], etag)

        partial = self.client.get("/media/stub3/1080.mp4",
                                  headers={"Range": "bytes=0-99", "If-Range": etag})
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(len(partial.content), 100)

    def test_job_does_not_expose_filesystem_path(self):
        response = self.client.post("/api/v1/videos/stub2/prepare",
                                    json={"quality": "720"})
        payload = response.json()
        if payload.get("state") != "ready":
            job_id = payload["job_id"]
            deadline = time.time() + 60
            while time.time() < deadline:
                job = self.client.get("/api/v1/jobs/%s" % job_id).json()
                if job.get("state") in ("ready", "failed"):
                    break
                time.sleep(0.2)
        else:
            job = payload
        self.assertEqual(job.get("state"), "ready", job)
        self.assertNotIn("path", job)

    def test_health_reports_source_readiness(self):
        payload = self.client.get("/api/v1/health").json()
        self.assertIn("ready", payload)
        self.assertTrue(payload["ready"])
        self.assertIsNone(payload["source_error"])

    def test_optional_api_token(self):
        tmp = tempfile.mkdtemp(prefix="koka-token-test-")
        settings = Settings(
            data_dir=os.path.join(tmp, "data"),
            cache_dir=os.path.join(tmp, "cache"),
            source="stub",
            stub_fixture=self.fixture,
            api_token="secret",
            cache_limit_gb=0.01,
            log_level="ERROR",
        )
        app = create_app(settings)
        client = TestClient(app)
        with client:
            self.assertEqual(client.get("/api/v1/health").status_code, 200)
            self.assertEqual(client.get("/api/v1/search", params={"q": "stub"}).status_code, 401)
            self.assertEqual(
                client.get("/api/v1/search", params={"q": "stub"},
                           headers={"X-Koka-Token": "secret"}).status_code,
                200,
            )

    def test_thumb_placeholder(self):
        response = self.client.get("/api/v1/thumb/stub1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "image/jpeg")

    def test_detail_support_endpoints(self):
        related = self.client.get("/api/v1/videos/stub1/related").json()["items"]
        self.assertGreaterEqual(len(related), 1)
        self.assertTrue(all(item["id"] != "stub1" for item in related))

        channel = self.client.get("/api/v1/channels/UCstub").json()
        self.assertEqual(channel["id"], "UCstub")
        self.assertTrue(channel["items"])

        playlist = self.client.get("/api/v1/playlists/PLstub").json()
        self.assertEqual(playlist["id"], "PLstub")
        self.assertTrue(playlist["items"])

        self.assertEqual(self.client.get("/api/v1/subtitles/stub1?lang=en").status_code, 404)
        self.assertEqual(
            self.client.get("/api/v1/channels/bad%20id").status_code, 400
        )

    def test_job_events_stream_reaches_ready(self):
        response = self.client.post("/api/v1/videos/stub1/prepare", json={"quality": "720"})
        job_id = response.json()["job_id"]
        deadline = time.time() + 60
        while time.time() < deadline:
            job = self.client.get("/api/v1/jobs/%s" % job_id).json()
            if job["state"] in ("ready", "failed"):
                break
            time.sleep(0.2)
        self.assertEqual(job["state"], "ready", job)
        events = self.client.get("/api/v1/jobs/%s/events" % job_id)
        self.assertEqual(events.status_code, 200)
        self.assertIn('"state": "ready"', events.text)

    def test_cancel_unknown_job(self):
        self.assertEqual(self.client.delete("/api/v1/jobs/nope").status_code, 404)

    def test_settings_endpoint(self):
        response = self.client.put("/api/v1/settings", json={"ui.locale": "ru"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["settings"]["ui.locale"], "ru")
        self.assertEqual(self.client.get("/api/v1/settings").json()["settings"]["ui.locale"], "ru")
        self.assertEqual(self.client.put("/api/v1/settings", json={"bad key": "x"}).status_code, 400)
        self.assertEqual(self.client.put("/api/v1/settings", json={"x": None}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
