"""Format selection: the only place that decides what the TV can decode.

The TV is a 2017 17TV_STANDARD (FHD) panel: H.264 High@4.1 + AAC-LC only.
The requested height is honoured first; AVC is preferred at the same height,
and everything else is transcoded by the job pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

PLAYABLE_HEIGHTS = (144, 240, 360, 480, 720, 1080)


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


def _is_avc(fmt: dict) -> bool:
    return _vcodec(fmt).startswith("avc1")


def _is_modern(fmt: dict) -> bool:
    return _vcodec(fmt).startswith(("vp9", "vp09", "av01", "av1"))


def select_formats(info: dict, max_height: int = 1080, max_fps: int = 30) -> Selection:
    formats = [f for f in (info.get("formats") or []) if isinstance(f, dict)]

    candidates = [
        f for f in formats
        if _is_video(f) and _height(f) in PLAYABLE_HEIGHTS
        and 0 < _height(f) <= max_height
        and (_is_avc(f) or _is_modern(f))
    ]
    if not candidates:
        # Never silently fall back to a larger/60 fps stream: that produced
        # files the TV cannot decode and broke the key/URL contract.
        raise ValueError("no video formats at or below %dp" % max_height)

    best_height = max(_height(f) for f in candidates)
    top = [f for f in candidates if _height(f) == best_height]

    within_fps = [f for f in top if _fps(f) == 0 or _fps(f) <= max_fps]
    if within_fps:
        pool = within_fps
        force_transcode = False
    else:
        # A higher frame rate is acceptable only through a transcode that caps
        # it back to max_fps (see media._SCALE_FILTER).
        pool = top
        force_transcode = True

    avc = [f for f in pool if _is_avc(f)]
    video = _best(avc) if avc else _best(pool)
    if video is None:
        raise ValueError("no video formats at or below %dp" % max_height)
    transcode = force_transcode or not _is_avc(video)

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
    by_height: dict[int, list[dict]] = {}

    for fmt in formats:
        codec = _vcodec(fmt)
        height = _height(fmt)
        if height not in PLAYABLE_HEIGHTS or height > max_height:
            continue
        if not (_is_avc(fmt) or _is_modern(fmt)):
            continue
        by_height.setdefault(height, []).append(fmt)

    def score(fmt: dict):
        fps = _fps(fmt)
        return (
            1 if (fps == 0 or fps <= max_fps) else 0,
            1 if _is_avc(fmt) else 0,
            -fps,
            _tbr(fmt),
        )

    qualities = []
    for height in sorted(by_height, reverse=True):
        fmt = max(by_height[height], key=score)
        codec = _vcodec(fmt)
        kind = "avc1" if _is_avc(fmt) else codec.split(".")[0]
        fps = _fps(fmt)
        qualities.append({
            "label": "%dp" % height,
            "height": height,
            "fps": fps,
            "vcodec": kind,
            "transcode": kind != "avc1" or (fps > max_fps),
        })
    return qualities
