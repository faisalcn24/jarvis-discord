"""Unit tests for the SQLite storage layer.

Run: python -m unittest test_storage
"""

import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from jarvis import storage

GUILD = 42
CHANNEL = 7
USER = 100


class StorageTests(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        patcher = patch.object(storage.config, "DB_PATH", self.db_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(os.unlink, self.db_path)

    def test_reminder_create_list_complete(self):
        due = datetime.now(timezone.utc) + timedelta(hours=1)
        rid = storage.add_reminder(GUILD, CHANNEL, USER, "stretch", due)

        active = storage.active_reminders(GUILD)
        self.assertEqual([r["id"] for r in active], [rid])
        self.assertEqual(active[0]["title"], "stretch")
        self.assertEqual(storage.active_reminders(999), [])

        self.assertTrue(storage.complete_reminder(rid, GUILD))
        self.assertFalse(storage.complete_reminder(rid, GUILD))  # already done
        self.assertEqual(storage.active_reminders(GUILD), [])

    def test_complete_requires_matching_guild(self):
        due = datetime.now(timezone.utc) + timedelta(hours=1)
        rid = storage.add_reminder(GUILD, CHANNEL, USER, "stretch", due)
        self.assertFalse(storage.complete_reminder(rid, 999))

    def test_complete_all_reminders(self):
        due = datetime.now(timezone.utc) + timedelta(hours=1)
        storage.add_reminder(GUILD, CHANNEL, USER, "one", due)
        storage.add_reminder(GUILD, CHANNEL, USER, "two", due)
        other = storage.add_reminder(999, CHANNEL, USER, "other guild", due)

        self.assertEqual(storage.complete_all_reminders(GUILD), 2)
        self.assertEqual(storage.active_reminders(GUILD), [])
        self.assertEqual(storage.complete_all_reminders(GUILD), 0)  # nothing left
        self.assertEqual([r["id"] for r in storage.active_reminders(999)], [other])

    def test_due_reminders_and_delivery(self):
        past = datetime.now(timezone.utc) - timedelta(minutes=1)
        future = datetime.now(timezone.utc) + timedelta(hours=1)
        due_id = storage.add_reminder(GUILD, CHANNEL, USER, "now", past)
        storage.add_reminder(GUILD, CHANNEL, USER, "later", future)

        due = storage.due_reminders()
        self.assertEqual([r["id"] for r in due], [due_id])

        storage.mark_delivered(due_id)
        self.assertEqual(storage.due_reminders(), [])

    def test_memory_add_get_delete(self):
        storage.add_memory(GUILD, USER, "likes short answers")
        storage.add_memory(GUILD, USER + 1, "plays guitar")

        self.assertEqual(len(storage.get_memories(GUILD)), 2)
        mine = storage.get_memories(GUILD, user_id=USER)
        self.assertEqual([m["content"] for m in mine], ["likes short answers"])

        self.assertEqual(storage.delete_memories(GUILD, USER), 1)
        self.assertEqual(storage.get_memories(GUILD, user_id=USER), [])
        self.assertEqual(len(storage.get_memories(GUILD)), 1)

    def test_memory_retention_pruning(self):
        storage.add_memory(GUILD, USER, "fresh")
        old = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
        conn = sqlite3.connect(self.db_path)
        with conn:
            conn.execute(
                "INSERT INTO memories (guild_id, user_id, content, created_at)"
                " VALUES (?, ?, ?, ?)",
                (GUILD, USER, "stale", old),
            )
        conn.close()
        contents = [m["content"] for m in storage.get_memories(GUILD)]
        self.assertEqual(contents, ["fresh"])

    def test_memory_optout_roundtrip(self):
        self.assertFalse(storage.is_opted_out(USER))
        storage.set_memory_enabled(USER, False)
        self.assertTrue(storage.is_opted_out(USER))
        storage.set_memory_enabled(USER, True)
        self.assertFalse(storage.is_opted_out(USER))


if __name__ == "__main__":
    unittest.main()
