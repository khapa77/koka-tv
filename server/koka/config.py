"""Koka Hub configuration.

Values come from environment variables (KOKA_*) and an optional JSON file
pointed to by KOKA_CONFIG. Environment wins over the file.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict


@dataclass
class Settings:
    host: str = "0.0.0.0"
    port: int = 8080
    data_dir: str = "/var/lib/koka"
    cache_dir: str = "/var/cache/koka"
    cache_limit_gb: float = 100.0
    source: str = "youtube"          # youtube | stub
    stub_fixture: str = ""           # path to a valid H.264/AAC mp4 (stub mode)
    fixtures_dir: str = ""           # if set, /fixtures/<name> is served read-only
    workers: int = 2
    max_jobs: int = 16               # hard cap on queued + running jobs
    pot_url: str = "http://127.0.0.1:4416"
    clients: str = "tv_samsung,web_safari,android_vr,web"
    max_height: int = 1080
    max_fps: int = 30
    job_timeout_s: int = 900
    vaapi_device: str = ""           # e.g. /dev/dri/renderD128; empty disables
    cors_origins: str = "*"          # comma-separated; "*" keeps LAN dev working
    api_token: str = ""              # optional shared token for /api/v1 and /media
    thumb_max_bytes: int = 256 * 1024 * 1024
    thumb_fail_ttl_s: int = 600
    log_level: str = "INFO"


_ENV = {
    "KOKA_HOST": ("host", str),
    "KOKA_PORT": ("port", int),
    "KOKA_DATA_DIR": ("data_dir", str),
    "KOKA_CACHE_DIR": ("cache_dir", str),
    "KOKA_CACHE_LIMIT_GB": ("cache_limit_gb", float),
    "KOKA_SOURCE": ("source", str),
    "KOKA_STUB_FIXTURE": ("stub_fixture", str),
    "KOKA_FIXTURES_DIR": ("fixtures_dir", str),
    "KOKA_WORKERS": ("workers", int),
    "KOKA_MAX_JOBS": ("max_jobs", int),
    "KOKA_POT_URL": ("pot_url", str),
    "KOKA_CLIENTS": ("clients", str),
    "KOKA_MAX_HEIGHT": ("max_height", int),
    "KOKA_MAX_FPS": ("max_fps", int),
    "KOKA_JOB_TIMEOUT_S": ("job_timeout_s", int),
    "KOKA_VAAPI_DEVICE": ("vaapi_device", str),
    "KOKA_CORS_ORIGINS": ("cors_origins", str),
    "KOKA_THUMB_MAX_BYTES": ("thumb_max_bytes", int),
    "KOKA_THUMB_FAIL_TTL_S": ("thumb_fail_ttl_s", int),
    "KOKA_LOG_LEVEL": ("log_level", str),
}


def load_settings() -> Settings:
    values = {}
    config_path = os.environ.get("KOKA_CONFIG")
    if config_path:
        with open(config_path, "r", encoding="utf-8") as fh:
            values.update(json.load(fh))
    for env, (field, caster) in _ENV.items():
        raw = os.environ.get(env)
        if raw is not None and raw != "":
            values[field] = caster(raw)
    known = {f for f in asdict(Settings())}
    unknown = set(values) - known
    if unknown:
        raise SystemExit("unknown config keys: %s" % ", ".join(sorted(unknown)))
    settings = Settings(**values)
    if settings.max_jobs < 1:
        raise SystemExit("KOKA_MAX_JOBS must be >= 1")
    if settings.job_timeout_s < 1:
        raise SystemExit("KOKA_JOB_TIMEOUT_S must be >= 1")
    os.makedirs(settings.data_dir, exist_ok=True)
    os.makedirs(settings.cache_dir, exist_ok=True)
    return settings
