"""ffmpeg/ffprobe helpers: remux to faststart MP4, transcode, verify."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile


class MediaError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code


def run(cmd: list[str], timeout: int = 900) -> tuple[int, str, str]:
    proc = subprocess.run(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout
    )
    return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")


def ffprobe(path: str, ffprobe_bin: str = "ffprobe") -> dict:
    code, out, err = run(
        [ffprobe_bin, "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", path],
        timeout=60,
    )
    if code != 0:
        raise MediaError("E_PROBE", err[-400:])
    try:
        return json.loads(out)
    except ValueError as exc:
        raise MediaError("E_PROBE", str(exc)) from exc


def verify_mp4(path: str, ffprobe_bin: str = "ffprobe") -> dict:
    """Reject anything the 2017 TV cannot decode. Returns probe info."""
    info = ffprobe(path, ffprobe_bin)
    streams = info.get("streams") or []
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]

    if not video:
        raise MediaError("E_PROBE", "no video stream")
    v = video[0]
    if v.get("codec_name") != "h264":
        raise MediaError("E_PROBE", "video codec is %s, expected h264" % v.get("codec_name"))
    if v.get("pix_fmt") not in ("yuv420p", "yuvj420p"):
        raise MediaError("E_PROBE", "pix_fmt is %s, expected yuv420p" % v.get("pix_fmt"))
    try:
        level = int(str(v.get("level", "0")))
    except ValueError:
        level = 0
    if level > 42:
        raise MediaError("E_PROBE", "h264 level %s > 4.2" % level)

    if audio:
        a = audio[0]
        if a.get("codec_name") != "aac":
            raise MediaError("E_PROBE", "audio codec is %s, expected aac" % a.get("codec_name"))

    fmt = info.get("format") or {}
    try:
        duration = float(fmt.get("duration") or 0)
    except ValueError:
        duration = 0.0
    if duration <= 0:
        raise MediaError("E_PROBE", "zero duration")

    return info


def remux(src: str, out: str, ffmpeg_bin: str = "ffmpeg") -> None:
    """Copy streams into an MP4 with moov at the front (faststart)."""
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
        "-i", src,
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c", "copy", "-movflags", "+faststart",
        "-f", "mp4", out,
    ]
    code, _out, err = run(cmd, timeout=900)
    if code != 0 or not os.path.isfile(out):
        raise MediaError("E_MUX", err[-400:])


def transcode(src: str, out: str, ffmpeg_bin: str = "ffmpeg",
              vaapi_device: str = "") -> None:
    """Transcode to H.264 High@4.1 + AAC-LC. VAAPI when available, x264 otherwise."""
    if vaapi_device and os.path.exists(vaapi_device):
        cmd = [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
            "-vaapi_device", vaapi_device,
            "-i", src,
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", "format=nv12,hwupload",
            "-c:v", "h264_vaapi", "-qp", "22",
            "-profile:v", "high", "-level", "4.1",
            "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-ar", "48000",
            "-movflags", "+faststart", "-f", "mp4", out,
        ]
    else:
        cmd = [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
            "-i", src,
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", "format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-profile:v", "high", "-level", "4.1",
            "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-ar", "48000",
            "-movflags", "+faststart", "-f", "mp4", out,
        ]
    code, _out, err = run(cmd, timeout=3600)
    if code != 0 or not os.path.isfile(out):
        raise MediaError("E_TRANSCODE", err[-400:])


def make_placeholder_jpeg(out: str, ffmpeg_bin: str = "ffmpeg") -> bool:
    code, _out, _err = run(
        [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=0x1b1d23:s=320x180",
         "-frames:v", "1", out],
        timeout=30,
    )
    return code == 0 and os.path.isfile(out)


def temp_workdir(prefix: str = "koka-") -> str:
    return tempfile.mkdtemp(prefix=prefix)
