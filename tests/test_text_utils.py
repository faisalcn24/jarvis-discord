"""Unit tests for the pure text helpers in text_utils.py.

Run: python -m unittest test_text_utils
"""

import unittest
from datetime import datetime, timezone

from jarvis.text_utils import chunk, humanize_timestamps, parse_trigger, tts_sanitize

BOT_ID = 123456789


class ParseTriggerTests(unittest.TestCase):
    def test_plain_message_does_not_trigger(self):
        triggered, prompt = parse_trigger("hello there", False, BOT_ID, "jarvis")
        self.assertFalse(triggered)
        self.assertEqual(prompt, "hello there")

    def test_wake_word_prefix(self):
        triggered, prompt = parse_trigger("jarvis what's up", False, BOT_ID, "jarvis")
        self.assertTrue(triggered)
        self.assertEqual(prompt, "what's up")

    def test_wake_word_is_case_insensitive(self):
        triggered, prompt = parse_trigger("JARVIS hello", False, BOT_ID, "jarvis")
        self.assertTrue(triggered)
        self.assertEqual(prompt, "hello")

    def test_wake_word_strips_leading_punctuation(self):
        for raw in ("jarvis, hello", "jarvis: hello", "jarvis - hello", "jarvis! hello"):
            triggered, prompt = parse_trigger(raw, False, BOT_ID, "jarvis")
            self.assertTrue(triggered, raw)
            self.assertEqual(prompt, "hello", raw)

    def test_wake_word_requires_word_boundary(self):
        triggered, prompt = parse_trigger("jarvistown is nice", False, BOT_ID, "jarvis")
        self.assertFalse(triggered)
        self.assertEqual(prompt, "jarvistown is nice")

    def test_wake_word_only_yields_empty_prompt(self):
        triggered, prompt = parse_trigger("jarvis", False, BOT_ID, "jarvis")
        self.assertTrue(triggered)
        self.assertEqual(prompt, "")

    def test_mention_triggers_and_is_stripped(self):
        triggered, prompt = parse_trigger(f"<@{BOT_ID}> hello", True, BOT_ID, "jarvis")
        self.assertTrue(triggered)
        self.assertEqual(prompt, "hello")

    def test_nickname_mention_is_stripped(self):
        triggered, prompt = parse_trigger(f"<@!{BOT_ID}> hello", True, BOT_ID, "jarvis")
        self.assertTrue(triggered)
        self.assertEqual(prompt, "hello")

    def test_mention_plus_wake_word(self):
        triggered, prompt = parse_trigger(
            f"<@{BOT_ID}> jarvis hello", True, BOT_ID, "jarvis"
        )
        self.assertTrue(triggered)
        self.assertEqual(prompt, "hello")

    def test_mentioned_flag_without_token_still_triggers(self):
        # Discord reports the mention even when the raw token isn't in content.
        triggered, prompt = parse_trigger("hello", True, BOT_ID, "jarvis")
        self.assertTrue(triggered)
        self.assertEqual(prompt, "hello")


class ChunkTests(unittest.TestCase):
    def test_short_text_single_chunk(self):
        self.assertEqual(chunk("hi"), ["hi"])

    def test_empty_text_yields_one_empty_chunk(self):
        self.assertEqual(chunk(""), [""])

    def test_long_text_split_without_losing_content(self):
        text = "x" * 4500
        chunks = chunk(text)
        self.assertEqual([len(c) for c in chunks], [2000, 2000, 500])
        self.assertEqual("".join(chunks), text)

    def test_exact_boundary_single_chunk(self):
        text = "y" * 2000
        self.assertEqual(chunk(text), [text])

    def test_split_prefers_word_boundary(self):
        text = ("word " * 500).strip()  # 2499 chars of 5-char words
        chunks = chunk(text)
        self.assertEqual("".join(chunks), text)
        for c in chunks:
            self.assertLessEqual(len(c), 2000)
        # No word is cut in half: each chunk ends at a word boundary.
        self.assertTrue(chunks[0].endswith(" "))

    def test_split_prefers_newline_boundary(self):
        line = "z" * 99 + "\n"
        text = line * 30  # 3000 chars
        chunks = chunk(text)
        self.assertEqual("".join(chunks), text)
        self.assertTrue(chunks[0].endswith("\n"))


class TtsSanitizeTests(unittest.TestCase):
    def test_plain_text_unchanged(self):
        self.assertEqual(tts_sanitize("Hello there."), "Hello there.")

    def test_emphasis_stripped(self):
        self.assertEqual(tts_sanitize("**bold** and *italic*"), "bold and italic")

    def test_code_fence_replaced(self):
        out = tts_sanitize("Try this:\n```python\nprint('hi')\n```\nDone.")
        self.assertNotIn("print", out)
        self.assertIn("code omitted", out)

    def test_inline_code_keeps_content(self):
        self.assertEqual(tts_sanitize("run `ollama serve` now"), "run ollama serve now")

    def test_link_keeps_label(self):
        self.assertEqual(tts_sanitize("see [the docs](https://x.y) here"), "see the docs here")

    def test_bare_url_replaced(self):
        self.assertEqual(tts_sanitize("go to https://example.com/a?b=c now"), "go to a link now")

    def test_headers_and_quotes_stripped(self):
        self.assertEqual(tts_sanitize("## Title\n> quoted"), "Title\nquoted")

    def test_discord_timestamp_spoken_as_relative_time(self):
        now = int(datetime.now(timezone.utc).timestamp())
        self.assertEqual(tts_sanitize(f"due <t:{now + 600}:R>"), "due in 10 minutes")


class HumanizeTimestampsTests(unittest.TestCase):
    NOW = datetime(2026, 7, 17, 12, 0, tzinfo=timezone.utc)

    def stamp(self, offset_seconds):
        return f"<t:{int(self.NOW.timestamp()) + offset_seconds}:R>"

    def test_future_minutes_hours_days(self):
        self.assertEqual(
            humanize_timestamps(f"due {self.stamp(25 * 60)}", self.NOW),
            "due in 25 minutes",
        )
        self.assertEqual(
            humanize_timestamps(f"due {self.stamp(2 * 3600)}", self.NOW),
            "due in 2 hours",
        )
        self.assertEqual(
            humanize_timestamps(f"due {self.stamp(3 * 86400)}", self.NOW),
            "due in 3 days",
        )

    def test_singular_unit(self):
        self.assertEqual(
            humanize_timestamps(self.stamp(60), self.NOW), "in 1 minute"
        )

    def test_past_and_imminent(self):
        self.assertEqual(
            humanize_timestamps(self.stamp(-90), self.NOW), "2 minutes ago"
        )
        self.assertEqual(
            humanize_timestamps(self.stamp(30), self.NOW), "in under a minute"
        )

    def test_style_suffix_optional_and_text_untouched(self):
        ts = int(self.NOW.timestamp()) + 300
        self.assertEqual(
            humanize_timestamps(f"a <t:{ts}> b <t:{ts}:F> c", self.NOW),
            "a in 5 minutes b in 5 minutes c",
        )
        self.assertEqual(humanize_timestamps("no markup here", self.NOW),
                         "no markup here")


if __name__ == "__main__":
    unittest.main()
