"""ffmpeg/ffprobe helpers: remux to faststart MP4, transcode, verify."""
from __future__ import annotations

import errno
import json
import logging
import os
import signal
import subprocess
import tempfile
import time

log = logging.getLogger("koka.media")


class MediaError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code


class Cancelled(Exception):
    """Raised when a job deadline/cancel request stops an external process."""


def _decode(raw: bytes | None) -> str:
    return (raw or b"").decode("utf-8", "replace")


def _kill(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except OSError:
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


def run(cmd: list[str], timeout: int = 900, cancel=None) -> tuple[int, str, str]:
    """Run an external command with a hard timeout and optional cancellation."""
    if cancel is None:
        try:
            proc = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout
            )
        except subprocess.TimeoutExpired as exc:
            raise MediaError("E_TIMEOUT", "command timed out: %s" % cmd[0]) from exc
        except OSError as exc:
            code = "E_DISK" if exc.errno == errno.ENOSPC else "E_INTERNAL"
            raise MediaError(code, str(exc)) from exc
        return proc.returncode, _decode(proc.stdout), _decode(proc.stderr)

    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as exc:
        code = "E_DISK" if exc.errno == errno.ENOSPC else "E_INTERNAL"
        raise MediaError(code, str(exc)) from exc

    deadline = time.monotonic() + max(1, timeout)
    out = err = b""
    try:
        while True:
            if cancel.is_set():
                _kill(proc)
                raise Cancelled("job cancelled")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _kill(proc)
                raise MediaError("E_TIMEOUT", "command timed out: %s" % cmd[0])
            try:
                out, err = proc.communicate(timeout=min(0.25, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        if proc.poll() is None:
            _kill(proc)
    return proc.returncode, _decode(out), _decode(err)


def ffprobe(path: str, ffprobe_bin: str = "ffprobe", cancel=None) -> dict:
    code, out, err = run(
        [ffprobe_bin, "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", path],
        timeout=60, cancel=cancel,
    )
    if code != 0:
        raise MediaError("E_PROBE", err[-400:])
    try:
        return json.loads(out)
    except ValueError as exc:
        raise MediaError("E_PROBE", str(exc)) from exc


def _stream_fps(stream: dict) -> float:
    for key in ("avg_frame_rate", "r_frame_rate"):
        value = stream.get(key)
        if not value or value == "0/0":
            continue
        try:
            num, den = str(value).split("/")
            if float(den) > 0:
                return float(num) / float(den)
        except (TypeError, ValueError, ZeroDivisionError):
            continue
    return 0.0


def validate_probe_info(info: dict) -> dict:
    """Enforce the 17TV_STANDARD media contract on an ffprobe result."""
    streams = info.get("streams") or []
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]

    if not video:
        raise MediaError("E_PROBE", "no video stream")
    v = video[0]
    if v.get("codec_name") != "h264":
        raise MediaError("E_PROBE", "video codec is %s, expected h264" % v.get("codec_name"))
    profile = str(v.get("profile") or "").strip().lower()
    if profile and profile not in ("baseline", "constrained baseline", "main", "high"):
        raise MediaError("E_PROBE", "h264 profile is %s, expected baseline/main/high" % profile)
    if v.get("pix_fmt") not in ("yuv420p", "yuvj420p"):
        raise MediaError("E_PROBE", "pix_fmt is %s, expected yuv420p" % v.get("pix_fmt"))
    try:
        level = int(str(v.get("level", "0")))
    except ValueError:
        level = 0
    if level > 41:
        raise MediaError("E_PROBE", "h264 level %s > 4.1" % level)
    try:
        width = int(v.get("width") or 0)
        height = int(v.get("height") or 0)
    except (TypeError, ValueError):
        width = height = 0
    if width > 1920 or height > 1080:
        raise MediaError("E_PROBE", "resolution %sx%s exceeds 1920x1080" % (width, height))
    fps = _stream_fps(v)
    if fps > 60.5:
        raise MediaError("E_PROBE", "fps %.1f exceeds 60" % fps)

    if not audio:
        raise MediaError("E_PROBE", "no audio stream")
    a = audio[0]
    if a.get("codec_name") != "aac":
        raise MediaError("E_PROBE", "audio codec is %s, expected aac" % a.get("codec_name"))
    aprofile = str(a.get("profile") or "").strip().lower()
    if aprofile and aprofile not in ("lc", "aac lc"):
        raise MediaError("E_PROBE", "audio profile is %s, expected AAC-LC" % aprofile)
    try:
        sample_rate = int(a.get("sample_rate") or 0)
        channels = int(a.get("channels") or 0)
    except (TypeError, ValueError):
        sample_rate, channels = 0, 0
    if sample_rate not in (0, 44100, 48000):
        raise MediaError("E_PROBE", "sample rate %s is not 44.1/48 kHz" % sample_rate)
    if channels > 2:
        raise MediaError("E_PROBE", "%s audio channels, expected stereo" % channels)

    fmt = info.get("format") or {}
    bitrate = 0
    for source in (fmt.get("bit_rate"), v.get("bit_rate")):
        try:
            bitrate = int(source or 0)
        except (TypeError, ValueError):
            bitrate = 0
        if bitrate:
            break
    if bitrate > 20_000_000:
        raise MediaError("E_PROBE", "bitrate %s exceeds 20 Mbps" % bitrate)

    try:
        duration = float(fmt.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= 0:
        raise MediaError("E_PROBE", "zero duration")

    return info


def verify_mp4(path: str, ffprobe_bin: str = "ffprobe", cancel=None) -> dict:
    """Reject anything the 2017 TV cannot decode. Returns probe info."""
    return validate_probe_info(ffprobe(path, ffprobe_bin, cancel=cancel))


def remux(src: str, out: str, ffmpeg_bin: str = "ffmpeg", cancel=None) -> None:
    """Copy streams into an MP4 with moov at the front (faststart)."""
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
        "-i", src,
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c", "copy", "-movflags", "+faststart",
        "-f", "mp4", out,
    ]
    code, _out, err = run(cmd, timeout=900, cancel=cancel)
    if code != 0 or not os.path.isfile(out):
        raise MediaError("E_MUX", err[-400:])


# Keep 1920x1080 / 30 fps no matter what the source was.  The service limits
# are deliberately lower than the panel's documented 1080p60 ceiling.
_SCALE_FILTER = (
    "scale=w='min(1920,iw)':h='min(1080,ih)':"
    "force_original_aspect_ratio=decrease,fps=30"
)


def _x264_cmd(ffmpeg_bin: str, src: str, out: str) -> list[str]:
    return [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
        "-i", src,
        "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", _SCALE_FILTER + ",format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-profile:v", "high", "-level", "4.1",
        "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-ar", "48000",
        "-movflags", "+faststart", "-f", "mp4", out,
    ]


def _vaapi_cmd(ffmpeg_bin: str, vaapi_device: str, src: str, out: str) -> list[str]:
    return [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
        "-vaapi_device", vaapi_device,
        "-i", src,
        "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", _SCALE_FILTER + ",format=nv12,hwupload",
        "-c:v", "h264_vaapi", "-qp", "22",
        "-profile:v", "high", "-level", "4.1",
        "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-ar", "48000",
        "-movflags", "+faststart", "-f", "mp4", out,
    ]


def transcode(src: str, out: str, ffmpeg_bin: str = "ffmpeg",
              vaapi_device: str = "", cancel=None) -> None:
    """Transcode to H.264 High@4.1 + AAC-LC. VAAPI first, x264 fallback."""
    errors: list[str] = []
    if vaapi_device and os.path.exists(vaapi_device):
        try:
            code, _out, err = run(
                _vaapi_cmd(ffmpeg_bin, vaapi_device, src, out),
                timeout=3600, cancel=cancel,
            )
            if code == 0 and os.path.isfile(out):
                return
            errors.append(err[-300:])
            log.warning("VAAPI transcode failed, falling back to libx264: %s", err[-300:])
        except MediaError as exc:
            if exc.code == "E_TIMEOUT":
                raise
            errors.append(exc.message)
            log.warning("VAAPI transcode failed, falling back to libx264: %s", exc.message)
    code, _out, err = run(_x264_cmd(ffmpeg_bin, src, out), timeout=3600, cancel=cancel)
    if code != 0 or not os.path.isfile(out):
        message = err[-400:] or (errors[-1] if errors else "")
        raise MediaError("E_TRANSCODE", message)


def make_placeholder_jpeg(out: str, ffmpeg_bin: str = "ffmpeg") -> bool:
    code, _out, _err = run(
        [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=0x1b1d23:s=320x180",
         "-frames:v", "1", out],
        timeout=30,
    )
    return code == 0 and os.path.isfile(out)


def temp_workdir(prefix: str = "koka-", parent: str | None = None) -> str:
    return tempfile.mkdtemp(prefix=prefix, dir=parent)
