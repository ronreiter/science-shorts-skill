"""SQLite record of what was posted where, so every run is idempotent."""
from __future__ import annotations

import datetime as dt
import sqlite3

from ..config import STATE_DIR


class MaybePosted(RuntimeError):
    """The video was sent and may be live, but the outcome is unknown (e.g. a timeout after publishing).
    Never retried automatically: a retry could post it twice. Check the app, then record the result."""


def db() -> sqlite3.Connection:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(STATE_DIR / "state.db")
    con.execute("""CREATE TABLE IF NOT EXISTS posts (
        video TEXT, platform TEXT, status TEXT, remote_id TEXT, url TEXT,
        attempts INTEGER DEFAULT 0, error TEXT, updated TEXT, PRIMARY KEY (video, platform))""")
    con.execute("""CREATE TABLE IF NOT EXISTS reviews (
        video TEXT PRIMARY KEY, verdict TEXT, note TEXT, updated TEXT)""")
    return con


def review(con, video: str) -> str | None:
    row = con.execute("SELECT verdict FROM reviews WHERE video = ?", (video,)).fetchone()
    return row[0] if row else None


def set_review(con, video: str, verdict: str, note: str = "") -> None:
    now = dt.datetime.now().isoformat(timespec="seconds")
    con.execute("""INSERT INTO reviews (video, verdict, note, updated) VALUES (?, ?, ?, ?)
                   ON CONFLICT(video) DO UPDATE SET verdict=excluded.verdict, note=excluded.note,
                   updated=excluded.updated""", (video, verdict, note, now))
    con.commit()


def get(con, video: str, platform: str) -> dict | None:
    row = con.execute("SELECT status, remote_id, url, attempts, error FROM posts WHERE video=? AND platform=?",
                      (video, platform)).fetchone()
    return dict(zip(("status", "remote_id", "url", "attempts", "error"), row)) if row else None


def mark(con, video: str, platform: str, status: str, remote_id: str = "", url: str = "", error: str = "",
         bump: bool = False) -> None:
    now = dt.datetime.now().isoformat(timespec="seconds")
    con.execute("""INSERT INTO posts (video, platform, status, remote_id, url, attempts, error, updated)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(video, platform) DO UPDATE SET status=excluded.status,
                     remote_id=COALESCE(NULLIF(excluded.remote_id, ''), remote_id),
                     url=COALESCE(NULLIF(excluded.url, ''), url), error=excluded.error,
                     attempts=attempts + ?, updated=excluded.updated""",
                (video, platform, status, remote_id, url, 1 if bump else 0, error, now, 1 if bump else 0))
    con.commit()


def all_rows(con) -> list[tuple]:
    return con.execute("SELECT video, platform, status, url, attempts, error, updated FROM posts ORDER BY updated").fetchall()
