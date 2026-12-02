"""Media cache: content-addressed by video/quality key, LRU eviction by atime."""
from __future__ import annotations

import os
import re
import shutil
import threading
import time
from pathlib import Path

_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


class MediaCache:
    def __init__(self, root: str, limit_bytes: int):
        self.root = Path(root)
        self.limit_bytes = max(0, int(limit_bytes))
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _safe_key(self, key: str) -> str:
        parts = [_SAFE.sub("_", p) for p in key.split("/") if p]
        if not parts:
            raise ValueError("empty cache key")
        return "/".join(parts)

    def path_for(self, key: str) -> Path:
        return self.root / (self._safe_key(key) + ".mp4")

    def has(self, key: str) -> bool:
        return self.path_for(key).is_file()

    def publish(self, tmp_path: str, key: str) -> Path:
        dest = self.path_for(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp_path, dest)
        now = time.time()
        os.utime(dest, (now, now))
        return dest

    def touch(self, key: str) -> None:
        try:
            os.utime(self.path_for(key), None)
        except OSError:
            pass

    def usage_bytes(self) -> int:
        total = 0
        for p in self.root.rglob("*.mp4"):
            try:
                total += p.stat().st_size
            except OSError:
                pass
        return total

    def evict(self) -> int:
        """Delete coldest files until usage is under the limit. Returns freed bytes."""
        if self.limit_bytes <= 0:
            return 0
        with self._lock:
            files = []
            for p in self.root.rglob("*.mp4"):
                try:
                    st = p.stat()
                except OSError:
                    continue
                files.append((st.st_atime, st.st_size, p))
            files.sort(key=lambda t: t[0])
            total = sum(t[1] for t in files)
            freed = 0
            for _atime, size, path in files:
                if total <= self.limit_bytes:
                    break
                try:
                    path.unlink()
                    freed += size
                    total -= size
                except OSError:
                    pass
            return freed

    def clear(self) -> None:
        with self._lock:
            for child in self.root.iterdir():
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    try:
                        child.unlink()
                    except OSError:
                        pass
