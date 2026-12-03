import os
import tempfile
import unittest

from koka.cache import MediaCache


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="koka-cache-test-")

    def _write(self, cache, key, size, atime):
        path = cache.path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"x" * size)
        os.utime(path, (atime, atime))
        return path

    def test_publish_and_has(self):
        cache = MediaCache(self.tmp, 1000)
        tmp_file = os.path.join(self.tmp, "in.mp4")
        with open(tmp_file, "wb") as fh:
            fh.write(b"abc")
        path = cache.publish(tmp_file, "vid1/1080")
        self.assertTrue(cache.has("vid1/1080"))
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(cache.usage_bytes(), 3)

    def test_evicts_coldest(self):
        cache = MediaCache(self.tmp, 100)
        old = self._write(cache, "a/1080", 40, 1000)
        mid = self._write(cache, "b/1080", 40, 2000)
        new = self._write(cache, "c/1080", 40, 3000)
        removed = cache.evict()
        self.assertEqual(removed, ["a/1080"])
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(mid))
        self.assertTrue(os.path.exists(new))
        self.assertLessEqual(cache.usage_bytes(), 100)

    def test_key_is_sanitized(self):
        cache = MediaCache(self.tmp, 1000)
        with self.assertRaises(ValueError):
            cache.path_for("../../etc/passwd")
        path = cache.path_for("vid1/1080")
        self.assertTrue(os.path.realpath(path).startswith(os.path.realpath(self.tmp)))

    def test_evict_protects_published_key(self):
        cache = MediaCache(self.tmp, 50)
        keep = self._write(cache, "keep/1080", 40, 1000)
        cold = self._write(cache, "cold/720", 40, 2000)
        removed = cache.evict(protect_key="keep/1080")
        self.assertEqual(removed, ["cold/720"])
        self.assertTrue(os.path.exists(keep))
        self.assertFalse(os.path.exists(cold))

    def test_evict_skips_pinned_key(self):
        cache = MediaCache(self.tmp, 50)
        playing = self._write(cache, "playing/1080", 40, 1000)
        cold = self._write(cache, "cold/720", 40, 2000)
        cache.pin("playing/1080")
        try:
            removed = cache.evict()
        finally:
            cache.unpin("playing/1080")
        self.assertEqual(removed, ["cold/720"])
        self.assertTrue(os.path.exists(playing))
        self.assertFalse(os.path.exists(cold))


if __name__ == "__main__":
    unittest.main()
