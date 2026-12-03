"""SponsorBlock skip segments with a small on-disk TTL cache.

The hub never blocks playback on SponsorBlock: network/API failures return an
empty list (or a stale cached list), and the client simply does not skip.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("koka.sponsorblock")

API = "https://sponsor.ajay.app/api/skipSegments"
CATEGORIES = "sponsor,selfpromo,interaction,intro,outro,preview,music_offtopic,filler"


class SponsorBlock:
    def __init__(self, cache_dir: str, ttl_s: int = 6 * 3600, timeout: float = 8.0):
        self.root = Path(cache_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.ttl_s = max(60, int(ttl_s))
        self.timeout = max(1.0, float(timeout))
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock(self, video_id: str) -> threading.Lock:
        with self._guard:
            lock = self._locks.get(video_id)
            if lock is None:
                lock = threading.Lock()
                self._locks[video_id] = lock
            return lock

    def _path(self, video_id: str) -> Path:
        if not video_id or "/" in video_id or ".." in video_id:
            raise ValueError("bad video id")
        return self.root / (video_id + ".json")

    @staticmethod
    def _normalize(rows) -> list[dict]:
        out = []
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            # Cached rows are already normalized (start_ms/end_ms); raw
            # SponsorBlock rows use segment=[start_s, end_s].  Accept both so
            # an on-disk cache written by an older/newer version stays usable.
            if row.get("start_ms") is not None and row.get("end_ms") is not None:
                try:
                    start = float(row["start_ms"]) / 1000.0
                    end = float(row["end_ms"]) / 1000.0
                except (TypeError, ValueError):
                    continue
                category = str(row.get("category") or "sponsor")
            else:
                segment = row.get("segment") or []
                if len(segment) != 2:
                    continue
                try:
                    start = float(segment[0])
                    end = float(segment[1])
                except (TypeError, ValueError):
                    continue
                category = str(row.get("category") or "sponsor")
            if end <= start:
                continue
            out.append({
                "category": category,
                "start_ms": int(round(start * 1000)),
                "end_ms": int(round(end * 1000)),
            })
        out.sort(key=lambda item: item["start_ms"])
        return out

    def get(self, video_id: str) -> list[dict]:
        path = self._path(video_id)
        cached = None
        try:
            if path.is_file():
                age = time.time() - path.stat().st_mtime
                with open(path, "r", encoding="utf-8") as fh:
                    cached = json.load(fh)
                if age < self.ttl_s:
                    return self._normalize(cached.get("items"))
        except (OSError, ValueError):
            cached = None

        with self._lock(video_id):
            # Re-check after waiting for another request.
            try:
                if path.is_file() and time.time() - path.stat().st_mtime < self.ttl_s:
                    with open(path, "r", encoding="utf-8") as fh:
                        return self._normalize(json.load(fh).get("items"))
            except (OSError, ValueError):
                pass

            query = urllib.parse.urlencode({
                "videoID": video_id,
                "categories": "[" + ",".join(
                    '"%s"' % c for c in CATEGORIES.split(",")) + "]",
            })
            url = API + "?" + query
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": "koka/0.1", "Accept": "application/json"})
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw = response.read(2 * 1024 * 1024)
                items = self._normalize(json.loads(raw.decode("utf-8")))
                tmp = path.with_name(path.name + ".part")
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump({"saved_at": int(time.time()), "items": items}, fh)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, path)
                return items
            except Exception as exc:
                log.warning("sponsorblock %s: %s", video_id, exc)
                if cached is not None:
                    return self._normalize(cached.get("items"))
                return []
