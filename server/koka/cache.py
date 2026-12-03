"""Media cache: content-addressed by video/quality key, LRU eviction by atime."""
from __future__ import annotations

import errno
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


class MediaCache:
    def __init__(self, root: str, limit_bytes: int):
        self.root = Path(root)
        self.limit_bytes = max(0, int(limit_bytes))
        self.root.mkdir(parents=True, exist_ok=True)
        # Work directories live on the cache filesystem, inside the cache root
        # but under .tmp: partial files must never be counted or evicted as
        # ready media, and the directory must stay writable by the service user.
        self.tmp_root = self.root / ".tmp"
        self.tmp_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._pins: dict[str, int] = {}

    def pin(self, key: str) -> None:
        """Keep a key from being evicted while a response is streaming."""
        safe = self._safe_key(key)
        with self._lock:
            self._pins[safe] = self._pins.get(safe, 0) + 1

    def unpin(self, key: str) -> None:
        safe = self._safe_key(key)
        with self._lock:
            count = self._pins.get(safe, 0) - 1
            if count > 0:
                self._pins[safe] = count
            else:
                self._pins.pop(safe, None)

    def pinned_keys(self) -> set[str]:
        with self._lock:
            return set(self._pins)

    def _safe_key(self, key: str) -> str:
        parts = []
        for part in str(key).split("/"):
            if not part:
                continue
            if part in (".", ".."):
                raise ValueError("unsafe cache key component")
            clean = _SAFE.sub("_", part)
            if not clean or clean in (".", ".."):
                raise ValueError("unsafe cache key component")
            parts.append(clean)
        if not parts:
            raise ValueError("empty cache key")
        return "/".join(parts)

    def path_for(self, key: str) -> Path:
        safe = self._safe_key(key)
        path = self.root / (safe + ".mp4")
        root = self.root.resolve()
        if not path.resolve().is_relative_to(root):
            raise ValueError("cache key escapes the cache root")
        return path

    def has(self, key: str) -> bool:
        return self.path_for(key).is_file()

    @staticmethod
    def _fsync_file(path: Path) -> None:
        try:
            fd = os.open(path, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    @staticmethod
    def _fsync_dir(path: Path) -> None:
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        except OSError:
            return
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def publish(self, tmp_path: str, key: str) -> Path:
        """Atomically move a finished file into the cache.

        If the work directory is on another filesystem (EXDEV), the file is
        copied into a temporary sibling first, fsynced, and then renamed.
        """
        dest = self.path_for(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(tmp_path, dest)
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            part = dest.with_name(dest.name + ".part-" + uuid.uuid4().hex)
            try:
                with open(tmp_path, "rb") as src, open(part, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                    dst.flush()
                    os.fsync(dst.fileno())
                os.replace(part, dest)
            except Exception:
                try:
                    part.unlink()
                except OSError:
                    pass
                raise
        self._fsync_file(dest)
        self._fsync_dir(dest.parent)
        now = time.time()
        os.utime(dest, (now, now))
        return dest

    def touch(self, key: str) -> None:
        """Update the LRU timestamp without changing mtime (HTTP ETag)."""
        path = self.path_for(key)
        try:
            st = path.stat()
            os.utime(path, (time.time(), st.st_mtime))
        except OSError:
            pass

    def _iter_media(self):
        for p in self.root.rglob("*.mp4"):
            if self.tmp_root in p.parents:
                continue
            yield p

    def usage_bytes(self) -> int:
        total = 0
        for p in self._iter_media():
            try:
                total += p.stat().st_size
            except OSError:
                pass
        return total

    def evict(self, protect_key: str | None = None) -> list[str]:
        """Delete coldest files until usage is under the limit.

        Returns the cache keys that were removed. The key currently being
        published/served can be protected from eviction.
        """
        if self.limit_bytes <= 0:
            return []
        protect = self._safe_key(protect_key) if protect_key else None
        removed: list[str] = []
        with self._lock:
            protected = {protect} if protect else set()
            protected.update(self._pins)
            files = []
            for p in self._iter_media():
                try:
                    st = p.stat()
                except OSError:
                    continue
                files.append((st.st_atime, st.st_size, p))
            files.sort(key=lambda t: t[0])
            total = sum(t[1] for t in files)
            for _atime, size, path in files:
                if total <= self.limit_bytes:
                    break
                try:
                    key = str(path.relative_to(self.root))
                except ValueError:
                    continue
                if key.endswith(".mp4"):
                    key = key[:-4]
                if key in protected:
                    continue
                try:
                    path.unlink()
                    removed.append(key)
                    total -= size
                except OSError:
                    pass
        return removed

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
            self.tmp_root.mkdir(parents=True, exist_ok=True)
