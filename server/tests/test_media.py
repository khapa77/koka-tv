import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from koka.media import MediaError, validate_probe_info


def probe_info(**overrides):
    video = {
        "codec_type": "video",
        "codec_name": "h264",
        "profile": "High",
        "level": 41,
        "pix_fmt": "yuv420p",
        "width": 1920,
        "height": 1080,
        "avg_frame_rate": "30/1",
        "r_frame_rate": "30/1",
        "bit_rate": "5000000",
    }
    audio = {
        "codec_type": "audio",
        "codec_name": "aac",
        "profile": "LC",
        "sample_rate": "48000",
        "channels": 2,
    }
    video.update(overrides.pop("video", {}))
    audio.update(overrides.pop("audio", {}))
    info = {
        "streams": [video, audio],
        "format": {"duration": "10.0", "bit_rate": "5200000"},
    }
    for key, value in overrides.items():
        info[key] = value
    return info


class ProbeContractTest(unittest.TestCase):
    def test_valid_contract_passes(self):
        self.assertTrue(validate_probe_info(probe_info()))

    def test_level_42_is_rejected(self):
        with self.assertRaises(MediaError):
            validate_probe_info(probe_info(video={"level": 42}))

    def test_missing_audio_is_rejected(self):
        info = probe_info()
        info["streams"] = [info["streams"][0]]
        with self.assertRaises(MediaError):
            validate_probe_info(info)

    def test_4k_is_rejected(self):
        with self.assertRaises(MediaError):
            validate_probe_info(probe_info(video={"width": 3840, "height": 2160}))

    def test_high_frame_rate_is_rejected(self):
        with self.assertRaises(MediaError):
            validate_probe_info(probe_info(video={"avg_frame_rate": "120/1"}))

    def test_vp9_is_rejected(self):
        with self.assertRaises(MediaError):
            validate_probe_info(probe_info(video={"codec_name": "vp9"}))

    def test_he_aac_is_rejected(self):
        with self.assertRaises(MediaError):
            validate_probe_info(probe_info(audio={"profile": "HE-AAC"}))


if __name__ == "__main__":
    unittest.main()
