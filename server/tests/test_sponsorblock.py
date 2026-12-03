import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from koka.sponsorblock import SponsorBlock


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def read(self, _limit=None):
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class SponsorBlockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="koka-sb-test-")

    def test_normalizes_and_caches(self):
        payload = [
            {"category": "sponsor", "segment": [12.5, 45.0]},
            {"category": "intro", "segment": [0, 5]},
            {"category": "bad", "segment": [10]},
        ]
        block = SponsorBlock(self.tmp)
        with mock.patch("koka.sponsorblock.urllib.request.urlopen",
                        return_value=_Response(payload)) as fetched:
            items = block.get("vid1")
            self.assertEqual(items, [
                {"category": "intro", "start_ms": 0, "end_ms": 5000},
                {"category": "sponsor", "start_ms": 12500, "end_ms": 45000},
            ])
            self.assertEqual(fetched.call_count, 1)
            self.assertEqual(block.get("vid1"), items)
            self.assertEqual(fetched.call_count, 1)

    def test_bad_id_is_rejected(self):
        block = SponsorBlock(self.tmp)
        with self.assertRaises(ValueError):
            block.get("../secret")


if __name__ == "__main__":
    unittest.main()
