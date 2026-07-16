"""Unit tests for the pure helpers in music.py.

music.py imports discord at module level, so we stub the `discord` module
before importing it. The helpers under test never touch Discord types.

Run: python -m unittest test_music
"""

import sys
import unittest
from unittest.mock import MagicMock, patch

sys.modules.setdefault("discord", MagicMock())

from jarvis import music  # noqa: E402 - must follow the stub above


class MusicHelperTests(unittest.TestCase):
    def test_format_seconds(self):
        self.assertEqual(music._format_seconds(None), "live")
        self.assertEqual(music._format_seconds(5), "0:05")
        self.assertEqual(music._format_seconds(65), "1:05")
        self.assertEqual(music._format_seconds(3661), "1:01:01")

    def test_query_to_source_preserves_urls(self):
        self.assertEqual(
            music._query_to_source(" https://www.youtube.com/watch?v=abc "),
            "https://www.youtube.com/watch?v=abc",
        )

    def test_query_to_source_uses_youtube_search_for_terms(self):
        self.assertEqual(
            music._query_to_source("never gonna give you up"),
            "ytsearch1:never gonna give you up",
        )

    def test_query_to_source_rejects_empty_query(self):
        with self.assertRaisesRegex(RuntimeError, "YouTube URL or search terms"):
            music._query_to_source("   ")

    def test_missing_ffmpeg_has_clear_error(self):
        with patch.object(music.config, "FFMPEG_EXECUTABLE", "jarvis-missing-ffmpeg"):
            with self.assertRaisesRegex(RuntimeError, "FFmpeg was not found"):
                music._ensure_ffmpeg_available()

    def test_require_guild_rejects_dm_context(self):
        ctx = MagicMock()
        ctx.guild = None
        with self.assertRaisesRegex(RuntimeError, "server voice channel"):
            music._require_guild(ctx)

    def test_clamp_position_bounds_to_track_duration(self):
        track = music.Track("title", "page", "stream", duration=120)
        self.assertEqual(music._clamp_position(track, -30), 0)
        self.assertEqual(music._clamp_position(track, 30), 30)
        self.assertEqual(music._clamp_position(track, 999), 119)

    def test_clamp_position_allows_live_stream_offsets(self):
        track = music.Track("title", "page", "stream", duration=None)
        self.assertEqual(music._clamp_position(track, -30), 0)
        self.assertEqual(music._clamp_position(track, 999), 999)

    def test_stale_playback_callback_is_ignored(self):
        player = music.GuildPlayer(session=2, offset=10, started_at=100.0)
        music._players[999] = player
        try:
            music._on_playback_done(999, session=1, error=None)  # stale session
            self.assertEqual(player.offset, 10)
            self.assertEqual(player.started_at, 100.0)
        finally:
            music._players.pop(999, None)

    def test_playback_done_freezes_elapsed_offset(self):
        with patch.object(music.time, "monotonic", return_value=130.0):
            player = music.GuildPlayer(session=1, offset=10, started_at=100.0)
            music._players[999] = player
            try:
                music._on_playback_done(999, session=1, error=None)
                self.assertEqual(player.offset, 40)  # 10 + (130 - 100)
                self.assertEqual(player.started_at, 0.0)
            finally:
                music._players.pop(999, None)


if __name__ == "__main__":
    unittest.main()
