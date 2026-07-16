"""Unit tests for the pure intent/reminder parsing in intents.py.

Run: python -m unittest test_intents
"""

import unittest
from datetime import datetime, timedelta

from jarvis.intents import parse_intent, parse_relative_reminder, parse_reminder

NOW = datetime.now().astimezone()


class ParseRelativeReminderTests(unittest.TestCase):
    def test_minutes(self):
        title, due = parse_relative_reminder("remind me to stretch in 10 minutes", NOW)
        self.assertEqual(title, "stretch")
        self.assertEqual(due, NOW + timedelta(minutes=10))

    def test_hours_and_prefix_variants(self):
        title, due = parse_relative_reminder("please remind us about the raid in 2 hrs", NOW)
        self.assertEqual(title, "the raid")
        self.assertEqual(due, NOW + timedelta(hours=2))

    def test_days(self):
        title, due = parse_relative_reminder("remind me to renew the sub in 3 days", NOW)
        self.assertEqual(title, "renew the sub")
        self.assertEqual(due, NOW + timedelta(days=3))

    def test_no_relative_time_returns_none(self):
        self.assertIsNone(parse_relative_reminder("remind me to call mom tomorrow at 9am", NOW))

    def test_time_phrase_only_gets_placeholder_title(self):
        title, _ = parse_relative_reminder("remind me in 5 minutes", NOW)
        self.assertEqual(title, "reminder")


class ParseIntentTests(unittest.TestCase):
    def test_valid_intent(self):
        self.assertEqual(parse_intent('{"intent": "set_reminder"}'), "set_reminder")

    def test_unknown_name_falls_back(self):
        self.assertEqual(parse_intent('{"intent": "order_pizza"}'), "answer_question")

    def test_bad_json_falls_back(self):
        self.assertEqual(parse_intent("not json"), "answer_question")

    def test_non_object_falls_back(self):
        self.assertEqual(parse_intent('["set_reminder"]'), "answer_question")


class ParseReminderTests(unittest.TestCase):
    def _due(self, minutes=10):
        return (NOW + timedelta(minutes=minutes)).replace(tzinfo=None).isoformat()

    def test_valid_reminder(self):
        raw = f'{{"title": "stretch", "due_at": "{self._due()}"}}'
        title, due = parse_reminder(raw, NOW)
        self.assertEqual(title, "stretch")
        self.assertIsNotNone(due.tzinfo)  # naive input gets local timezone
        self.assertGreater(due, NOW)

    def test_timezone_aware_input_kept(self):
        due_iso = (NOW + timedelta(minutes=5)).isoformat()
        _, due = parse_reminder(f'{{"title": "t", "due_at": "{due_iso}"}}', NOW)
        self.assertEqual(due.isoformat(), due_iso)

    def test_past_time_rejected(self):
        raw = f'{{"title": "stretch", "due_at": "{self._due(minutes=-5)}"}}'
        with self.assertRaisesRegex(ValueError, "past"):
            parse_reminder(raw, NOW)

    def test_missing_title_rejected(self):
        with self.assertRaises(ValueError):
            parse_reminder(f'{{"title": "", "due_at": "{self._due()}"}}', NOW)

    def test_bad_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            parse_reminder('{"title": "t", "due_at": "next tuesday"}', NOW)

    def test_bad_json_rejected(self):
        with self.assertRaises(ValueError):
            parse_reminder("not json", NOW)


if __name__ == "__main__":
    unittest.main()
