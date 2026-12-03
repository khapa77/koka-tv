"""SQLite storage: video metadata cache, jobs, progress, favorites, cache index."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    channel TEXT,
    duration_ms INTEGER,
    published TEXT,
    thumb TEXT,
    meta_json TEXT,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS progress (
    video_id TEXT PRIMARY KEY,
    position_ms INTEGER NOT NULL,
    duration_ms INTEGER,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS favorites (
    video_id TEXT PRIMARY KEY,
    added_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL,
    quality TEXT NOT NULL,
    state TEXT NOT NULL,
    progress REAL DEFAULT 0,
    eta_s INTEGER,
    error TEXT,
    path TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    size INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    last_access INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_active_idx ON jobs (video_id, quality, state);
CREATE INDEX IF NOT EXISTS progress_updated_idx ON progress (updated_at);
"""

ACTIVE_STATES = ("queued", "resolving", "downloading", "muxing", "verifying")


class Database:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as db:
            db.executescript(SCHEMA)
            db.execute("PRAGMA journal_mode=WAL")

    @contextmanager
    def conn(self):
        db = sqlite3.connect(self.path, timeout=15.0)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        finally:
            db.close()

    # -- videos ---------------------------------------------------------
    def upsert_video(self, meta: dict) -> None:
        now = int(time.time())
        with self.conn() as db:
            db.execute(
                """INSERT INTO videos (id, title, channel, duration_ms, published, thumb,
                                       meta_json, updated_at)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET
                     title=excluded.title, channel=excluded.channel,
                     duration_ms=excluded.duration_ms, published=excluded.published,
                     thumb=excluded.thumb, meta_json=excluded.meta_json,
                     updated_at=excluded.updated_at""",
                (
                    meta["id"],
                    meta.get("title", ""),
                    meta.get("channel"),
                    meta.get("duration_ms"),
                    meta.get("published"),
                    meta.get("thumb"),
                    json.dumps(meta, ensure_ascii=False),
                    now,
                ),
            )

    def get_video(self, video_id: str):
        with self.conn() as db:
            row = db.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["meta"] = json.loads(data.pop("meta_json") or "{}")
        return data

    # -- progress / history --------------------------------------------
    def set_progress(self, video_id: str, position_ms: int, duration_ms: int | None) -> None:
        now = int(time.time())
        with self.conn() as db:
            db.execute(
                """INSERT INTO progress (video_id, position_ms, duration_ms, updated_at)
                   VALUES (?,?,?,?)
                   ON CONFLICT(video_id) DO UPDATE SET
                     position_ms=excluded.position_ms,
                     duration_ms=excluded.duration_ms,
                     updated_at=excluded.updated_at""",
                (video_id, int(position_ms), duration_ms, now),
            )

    def get_progress(self, video_id: str):
        with self.conn() as db:
            row = db.execute("SELECT * FROM progress WHERE video_id=?", (video_id,)).fetchone()
        return dict(row) if row else None

    def history(self, limit: int = 50):
        with self.conn() as db:
            rows = db.execute(
                """SELECT p.*, v.title, v.channel, v.duration_ms AS v_duration, v.thumb
                   FROM progress p LEFT JOIN videos v ON v.id = p.video_id
                   ORDER BY p.updated_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def prune_history(self, keep: int = 500) -> int:
        """Keep only the newest `keep` progress rows; returns rows deleted."""
        keep = max(1, int(keep))
        with self.conn() as db:
            cur = db.execute(
                """DELETE FROM progress WHERE video_id NOT IN (
                       SELECT video_id FROM progress ORDER BY updated_at DESC LIMIT ?
                   )""",
                (keep,),
            )
            return cur.rowcount or 0

    # -- favorites ------------------------------------------------------
    def add_favorite(self, video_id: str) -> None:
        with self.conn() as db:
            db.execute(
                "INSERT OR IGNORE INTO favorites (video_id, added_at) VALUES (?,?)",
                (video_id, int(time.time())),
            )

    def remove_favorite(self, video_id: str) -> None:
        with self.conn() as db:
            db.execute("DELETE FROM favorites WHERE video_id=?", (video_id,))

    def is_favorite(self, video_id: str) -> bool:
        with self.conn() as db:
            row = db.execute("SELECT 1 FROM favorites WHERE video_id=?", (video_id,)).fetchone()
        return row is not None

    def favorites(self, limit: int = 100):
        with self.conn() as db:
            rows = db.execute(
                """SELECT f.video_id, f.added_at, v.title, v.channel, v.thumb
                   FROM favorites f LEFT JOIN videos v ON v.id = f.video_id
                   ORDER BY f.added_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # -- jobs -----------------------------------------------------------
    def create_job(self, job_id: str, video_id: str, quality: str) -> dict:
        now = int(time.time())
        with self.conn() as db:
            db.execute(
                """INSERT INTO jobs (id, video_id, quality, state, progress, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (job_id, video_id, quality, "queued", 0.0, now, now),
            )
        return self.get_job(job_id)

    def update_job(self, job_id: str, **fields) -> None:
        fields["updated_at"] = int(time.time())
        cols = ", ".join("%s=?" % k for k in fields)
        with self.conn() as db:
            db.execute("UPDATE jobs SET %s WHERE id=?" % cols, (*fields.values(), job_id))

    def get_job(self, job_id: str):
        with self.conn() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return dict(row) if row else None

    def find_active_job(self, video_id: str, quality: str):
        with self.conn() as db:
            row = db.execute(
                """SELECT * FROM jobs
                   WHERE video_id=? AND quality=?
                     AND state IN ('queued','resolving','downloading','muxing','verifying')
                   ORDER BY created_at DESC LIMIT 1""",
                (video_id, quality),
            ).fetchone()
        return dict(row) if row else None

    def count_active_jobs(self) -> int:
        marks = ",".join("?" * len(ACTIVE_STATES))
        with self.conn() as db:
            row = db.execute(
                "SELECT COUNT(*) AS n FROM jobs WHERE state IN (%s)" % marks,
                ACTIVE_STATES,
            ).fetchone()
        return int(row["n"]) if row else 0

    def fail_stale_jobs(self, error: str = "E_RESTART") -> int:
        """Mark jobs left in non-terminal states by a previous process as failed."""
        marks = ",".join("?" * len(ACTIVE_STATES))
        now = int(time.time())
        with self.conn() as db:
            cur = db.execute(
                "UPDATE jobs SET state='failed', error=?, updated_at=? WHERE state IN (%s)" % marks,
                (error, now, *ACTIVE_STATES),
            )
            return cur.rowcount or 0

    def prune_jobs(self, days: int = 7) -> int:
        cutoff = int(time.time()) - max(1, int(days)) * 86400
        with self.conn() as db:
            cur = db.execute(
                """DELETE FROM jobs
                   WHERE state IN ('ready','failed') AND updated_at < ?""",
                (cutoff,),
            )
            return cur.rowcount or 0

    # -- cache index ----------------------------------------------------
    def cache_register(self, key: str, path: str, size: int) -> None:
        now = int(time.time())
        with self.conn() as db:
            db.execute(
                """INSERT INTO cache (key, path, size, created_at, last_access)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(key) DO UPDATE SET path=excluded.path,
                     size=excluded.size, last_access=excluded.last_access""",
                (key, path, size, now, now),
            )

    def cache_touch(self, key: str) -> None:
        with self.conn() as db:
            db.execute("UPDATE cache SET last_access=? WHERE key=?", (int(time.time()), key))

    def cache_forget(self, key: str) -> None:
        with self.conn() as db:
            db.execute("DELETE FROM cache WHERE key=?", (key,))

    def cache_rows(self):
        with self.conn() as db:
            rows = db.execute("SELECT * FROM cache ORDER BY last_access ASC").fetchall()
        return [dict(r) for r in rows]

    # -- settings -------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self.conn() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.conn() as db:
            db.execute(
                """INSERT INTO settings (key, value, updated_at) VALUES (?,?,?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value,
                     updated_at=excluded.updated_at""",
                (key, str(value), int(time.time())),
            )

    def settings(self) -> dict[str, str]:
        with self.conn() as db:
            rows = db.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
        return {row["key"]: row["value"] for row in rows}
