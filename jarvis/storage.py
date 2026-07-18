"""SQLite persistence for reminders and memories.

All functions are synchronous and open a short-lived connection per call, so
they are safe to run from any thread - async callers use
`asyncio.to_thread(storage.fn, ...)`. Timestamps are stored as ISO-8601 UTC
strings. Memories follow a rolling retention window (MEMORY_RETENTION_DAYS)
and are pruned on every read/write.
"""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from . import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER,
    channel_id INTEGER NOT NULL,
    creator_id INTEGER NOT NULL,
    target_user_id INTEGER,
    title TEXT NOT NULL,
    due_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0,
    delivered INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER,
    user_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory_optout (
    user_id INTEGER PRIMARY KEY
);
"""


def _connect():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


# --- Reminders ---

def add_reminder(guild_id, channel_id, creator_id, title, due_at, target_user_id=None):
    """Insert a reminder; `due_at` is a datetime. Returns the new reminder id."""
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO reminders (guild_id, channel_id, creator_id, target_user_id,"
            " title, due_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (guild_id, channel_id, creator_id, target_user_id, title,
             _iso(due_at), _iso(_now())),
        )
        return cur.lastrowid


def active_reminders(guild_id):
    """All not-yet-completed reminders for a guild, soonest first."""
    with closing(_connect()) as conn, conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE guild_id IS ? AND completed = 0"
            " ORDER BY due_at",
            (guild_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def due_reminders():
    """Undelivered, uncompleted reminders whose due time has passed."""
    with closing(_connect()) as conn, conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE completed = 0 AND delivered = 0"
            " AND due_at <= ?",
            (_iso(_now()),),
        ).fetchall()
    return [dict(r) for r in rows]


def mark_delivered(reminder_id):
    with closing(_connect()) as conn, conn:
        conn.execute("UPDATE reminders SET delivered = 1 WHERE id = ?", (reminder_id,))


def complete_reminder(reminder_id, guild_id):
    """Mark a reminder complete. Returns True if it existed and was open."""
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE reminders SET completed = 1"
            " WHERE id = ? AND guild_id IS ? AND completed = 0",
            (reminder_id, guild_id),
        )
        return cur.rowcount > 0


def complete_all_reminders(guild_id):
    """Mark every open reminder in a guild complete. Returns how many."""
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE reminders SET completed = 1 WHERE guild_id IS ? AND completed = 0",
            (guild_id,),
        )
        return cur.rowcount


# --- Memories ---

def _prune(conn):
    cutoff = _iso(_now() - timedelta(days=config.MEMORY_RETENTION_DAYS))
    conn.execute("DELETE FROM memories WHERE created_at < ?", (cutoff,))


def add_memory(guild_id, user_id, content):
    with closing(_connect()) as conn, conn:
        _prune(conn)
        conn.execute(
            "INSERT INTO memories (guild_id, user_id, content, created_at)"
            " VALUES (?, ?, ?, ?)",
            (guild_id, user_id, content, _iso(_now())),
        )


def get_memories(guild_id, user_id=None):
    """Memories for a guild (optionally one user's), oldest first."""
    with closing(_connect()) as conn, conn:
        _prune(conn)
        query = "SELECT * FROM memories WHERE guild_id IS ?"
        params = [guild_id]
        if user_id is not None:
            query += " AND user_id = ?"
            params.append(user_id)
        rows = conn.execute(query + " ORDER BY created_at", params).fetchall()
    return [dict(r) for r in rows]


def delete_memories(guild_id, user_id):
    """Delete one user's memories in a guild. Returns how many were removed."""
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "DELETE FROM memories WHERE guild_id IS ? AND user_id = ?",
            (guild_id, user_id),
        )
        return cur.rowcount


def is_opted_out(user_id):
    with closing(_connect()) as conn, conn:
        row = conn.execute(
            "SELECT 1 FROM memory_optout WHERE user_id = ?", (user_id,)
        ).fetchone()
    return row is not None


def set_memory_enabled(user_id, enabled):
    with closing(_connect()) as conn, conn:
        if enabled:
            conn.execute("DELETE FROM memory_optout WHERE user_id = ?", (user_id,))
        else:
            conn.execute(
                "INSERT OR IGNORE INTO memory_optout (user_id) VALUES (?)", (user_id,)
            )
