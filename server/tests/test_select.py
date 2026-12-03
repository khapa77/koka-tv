import unittest

from koka.select import qualities_from_info, select_formats


def fmt(fid, vcodec, acodec, height=0, fps=30, tbr=1000.0, ext="mp4"):
    return {
        "format_id": fid,
        "vcodec": vcodec,
        "acodec": acodec,
        "height": height or None,
        "fps": fps or None,
        "tbr": tbr,
        "ext": ext,
    }


INFO = {
    "formats": [
        fmt("137", "avc1.640028", "none", 1080, 30, 4000),
        fmt("299", "avc1.64002A", "none", 1080, 60, 6000),
        fmt("136", "avc1.4d401f", "none", 720, 30, 2000),
        fmt("248", "vp9", "none", 1080, 30, 2500, "webm"),
        fmt("399", "av01.0.08M.08", "none", 1080, 30, 1800),
        fmt("140", "none", "mp4a.40.2", 0, 0, 128),
        fmt("251", "none", "opus", 0, 0, 160, "webm"),
    ]
}


class SelectTest(unittest.TestCase):
    def test_prefers_avc_1080p30(self):
        choice = select_formats(INFO)
        self.assertEqual(choice.video["format_id"], "137")
        self.assertEqual(choice.audio["format_id"], "140")
        self.assertFalse(choice.transcode)
        self.assertEqual(choice.height, 1080)

    def test_fps_cap(self):
        choice = select_formats(INFO, max_fps=60)
        self.assertEqual(choice.video["format_id"], "299")

    def test_height_cap(self):
        choice = select_formats(INFO, max_height=720)
        self.assertEqual(choice.video["format_id"], "136")
        self.assertEqual(choice.height, 720)

    def test_transcode_when_no_avc(self):
        info = {"formats": [
            fmt("248", "vp9", "none", 1080, 30, 2500, "webm"),
            fmt("251", "none", "opus", 0, 0, 160, "webm"),
        ]}
        choice = select_formats(info)
        self.assertEqual(choice.video["format_id"], "248")
        self.assertEqual(choice.audio["format_id"], "251")
        self.assertTrue(choice.transcode)

    def test_qualities_deduplicate_and_prefer_avc(self):
        qualities = qualities_from_info(INFO)
        heights = [q["height"] for q in qualities]
        self.assertEqual(heights, [1080, 720])
        self.assertEqual(qualities[0]["vcodec"], "avc1")
        self.assertFalse(qualities[0]["transcode"])

    def test_height_first_over_low_avc(self):
        info = {"formats": [
            fmt("18", "avc1.4d401e", "none", 360, 30, 800),
            fmt("248", "vp9", "none", 1080, 30, 2500, "webm"),
            fmt("140", "none", "mp4a.40.2", 0, 0, 128),
        ]}
        choice = select_formats(info)
        self.assertEqual(choice.video["format_id"], "248")
        self.assertEqual(choice.height, 1080)
        self.assertTrue(choice.transcode)

    def test_60fps_only_is_transcoded(self):
        info = {"formats": [
            fmt("299", "avc1.64002A", "none", 1080, 60, 6000),
            fmt("140", "none", "mp4a.40.2", 0, 0, 128),
        ]}
        choice = select_formats(info, max_fps=30)
        self.assertEqual(choice.video["format_id"], "299")
        self.assertTrue(choice.transcode)

    def test_no_format_above_height_raises(self):
        info = {"formats": [
            fmt("399", "av01.0.09M.08", "none", 2160, 30, 9000),
            fmt("140", "none", "mp4a.40.2", 0, 0, 128),
        ]}
        with self.assertRaises(ValueError):
            select_formats(info, max_height=1080)

    def test_qualities_skip_nonstandard_heights(self):
        info = {"formats": [
            fmt("1", "avc1", "none", 800, 30, 1000),
            fmt("2", "avc1", "none", 720, 30, 1000),
        ]}
        self.assertEqual([q["height"] for q in qualities_from_info(info)], [720])

    def test_no_video_raises(self):
        with self.assertRaises(ValueError):
            select_formats({"formats": [fmt("140", "none", "mp4a.40.2", 0, 0, 128)]})


if __name__ == "__main__":
    unittest.main()
