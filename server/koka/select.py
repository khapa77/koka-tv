"""Format selection: the only place that decides what the TV can decode.

The TV is a 2017 17TV_STANDARD (FHD) panel: H.264 High@4.1 + AAC-LC only.
VP9/AV1/Opus sources are selected only when no AVC/AAC rendition exists, and
then the job pipeline transcodes them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass
class Selection:
    video: dict
    audio: dict | None
    transcode: bool
    height: int
    fps: int


def _vcodec(fmt: dict) -> str:
    return str(fmt.get("vcodec") or "none")


def _acodec(fmt: dict) -> str:
    return str(fmt.get("acodec") or "none")


def _is_video(fmt: dict) -> bool:
    return _vcodec(fmt) != "none"


def _is_audio(fmt: dict) -> bool:
    return _acodec(fmt) != "none" and _vcodec(fmt) == "none"


def _height(fmt: dict) -> int:
    try:
        return int(fmt.get("height") or 0)
    except (TypeError, ValueError):
        return 0


def _fps(fmt: dict) -> int:
    try:
        return int(float(fmt.get("fps") or 0))
    except (TypeError, ValueError):
        return 0


def _tbr(fmt: dict) -> float:
    try:
        return float(fmt.get("tbr") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _best(formats: Iterable[dict]) -> dict | None:
    candidates = list(formats)
    if not candidates:
        return None
    return max(candidates, key=lambda f: (_height(f), _fps(f), _tbr(f)))


def select_formats(info: dict, max_height: int = 1080, max_fps: int = 30) -> Selection:
    formats = [f for f in (info.get("formats") or []) if isinstance(f, dict)]

    avc = [
        f for f in formats
        if _vcodec(f).startswith("avc1")
        and 0 < _height(f) <= max_height
        and (_fps(f) == 0 or _fps(f) <= max_fps)
    ]
    video = _best(avc)
    transcode = False

    if video is None:
        # No AVC at a usable height/fps: fall back to the best modern codec and
        # let ffmpeg transcode. 60 fps is skipped on purpose (level 4.1 ceiling).
        modern = [
            f for f in formats
            if _vcodec(f).startswith(("vp9", "vp09", "av01", "av1"))
            and 0 < _height(f) <= max_height
            and (_fps(f) == 0 or _fps(f) <= max_fps)
        ]
        video = _best(modern)
        transcode = video is not None

    if video is None:
        # Last resort: any video stream (progressive muxed files included).
        video = _best(f for f in formats if _is_video(f))
        transcode = video is not None and not _vcodec(video).startswith("avc1")

    if video is None:
        raise ValueError("no video formats in extractor output")

    audio_formats = [f for f in formats if _is_audio(f)]
    aac = [f for f in audio_formats if _acodec(f).startswith("mp4a")]
    audio = _best(aac) or _best(audio_formats)
    if audio is not None and not _acodec(audio).startswith("mp4a"):
        transcode = True

    return Selection(
        video=video,
        audio=audio,
        transcode=transcode,
        height=_height(video),
        fps=_fps(video),
    )


def qualities_from_info(info: dict, max_height: int = 1080, max_fps: int = 30) -> list[dict]:
    """Distinct playable heights, best first, with the codec that will be used."""
    formats = [f for f in (info.get("formats") or []) if isinstance(f, dict)]
    heights: dict[int, dict] = {}

    for fmt in formats:
        codec = _vcodec(fmt)
        height = _height(fmt)
        if height <= 0 or height > max_height:
            continue
        if _fps(fmt) > max_fps:
            continue
        if codec.startswith("avc1"):
            kind = "avc1"
        elif codec.startswith(("vp9", "vp09", "av01", "av1")):
            kind = codec.split(".")[0]
        else:
            continue
        current = heights.get(height)
        candidate = {
            "label": "%dp" % height,
            "height": height,
            "fps": _fps(fmt),
            "vcodec": kind,
            "transcode": kind != "avc1",
        }
        if current is None or candidate["vcodec"] == "avc1":
            heights[height] = candidate

    return [heights[h] for h in sorted(heights, reverse=True)]
