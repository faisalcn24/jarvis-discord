"""Unit tests for the companion's pure helpers (endpointing + config).

Run: python -m unittest test_companion_endpoint

Only imports companion.endpoint and companion.config, which are free of
audio-library dependencies by design.
"""

import os
import tempfile
import unittest

from companion.config import CompanionConfig, load_config
from companion.endpoint import Endpointer, rms

FRAME = 0.08  # seconds, matches the 1280-sample frames at 16 kHz


class RmsTests(unittest.TestCase):
    def test_silence_is_zero(self):
        self.assertEqual(rms([0, 0, 0, 0]), 0.0)

    def test_empty_frame(self):
        self.assertEqual(rms([]), 0.0)

    def test_known_value(self):
        self.assertAlmostEqual(rms([3, 4, 3, 4]), 3.5355, places=3)

    def test_negative_samples(self):
        self.assertEqual(rms([-100, 100]), 100.0)


class EndpointerTests(unittest.TestCase):
    def make(self, silence_seconds=0.4, max_seconds=2.0):
        return Endpointer(FRAME, silence_seconds, max_seconds)

    def feed_all(self, pointer, levels):
        for level in levels[:-1]:
            self.assertEqual(pointer.feed(level), "continue")
        return pointer.feed(levels[-1])

    def test_silence_only_times_out(self):
        pointer = self.make(max_seconds=0.8)  # 10 frames
        self.assertEqual(self.feed_all(pointer, [0] * 10), "timeout")

    def test_speech_then_silence_is_done(self):
        pointer = self.make(silence_seconds=0.4)  # 5 silent frames end it
        self.assertEqual(self.feed_all(pointer, [900] * 4 + [0] * 5), "done")

    def test_short_blip_keeps_waiting(self):
        # 2 speech frames < min_speech_frames(3), so silence can't end it;
        # it runs to the timeout instead.
        pointer = self.make(silence_seconds=0.4, max_seconds=0.96)  # 12 frames
        self.assertEqual(self.feed_all(pointer, [900] * 2 + [0] * 10), "timeout")

    def test_pause_mid_sentence_continues(self):
        pointer = self.make(silence_seconds=0.4, max_seconds=8.0)
        # A 3-frame pause (< 5 needed) between words must not end the utterance.
        levels = [900] * 4 + [0] * 3 + [900] * 3
        for level in levels:
            self.assertEqual(pointer.feed(level), "continue")
        self.assertEqual(self.feed_all(pointer, [0] * 5), "done")


class ConfigTests(unittest.TestCase):
    def write_ini(self, text):
        fd, path = tempfile.mkstemp(suffix=".ini")
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
        self.addCleanup(os.unlink, path)
        return path

    def test_missing_file_gives_defaults(self):
        cfg = load_config(os.path.join(tempfile.gettempdir(), "does-not-exist.ini"))
        self.assertEqual(cfg, CompanionConfig())

    def test_values_and_fallbacks(self):
        path = self.write_ini(
            "[bridge]\n"
            "url = https://pc.tail.ts.net/\n"
            "token = abc\n"
            "[audio]\n"
            "wake_threshold = 0.7\n"
        )
        cfg = load_config(path)
        self.assertEqual(cfg.url, "https://pc.tail.ts.net")  # trailing / stripped
        self.assertEqual(cfg.token, "abc")
        self.assertEqual(cfg.wake_threshold, 0.7)
        self.assertEqual(cfg.silence_seconds, 1.0)  # untouched default
        self.assertTrue(cfg.tts_enabled)
        self.assertIsNone(cfg.input_device)


if __name__ == "__main__":
    unittest.main()
