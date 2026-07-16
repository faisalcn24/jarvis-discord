"""LLM-based intent routing for wake-word prompts.

Network calls (classify, extract_reminder) are thin wrappers around llm.py;
the JSON parsing/validation lives in pure functions so it can be unit tested.
Anything unclassifiable safely falls back to answer_question.
"""

import json
import logging
import re
from datetime import datetime, timedelta

from . import llm

log = logging.getLogger("jarvis.intents")

INTENTS = {
    "answer_question",
    "set_reminder",
    "list_reminders",
    "complete_task",
    "remember_fact",
    "recall_memory",
    "unknown",
}

_CLASSIFY_SYSTEM = (
    "Classify the user's message into exactly one intent:\n"
    "set_reminder - asks to be reminded of something at or after some time\n"
    "list_reminders - asks what reminders or tasks exist\n"
    "complete_task - says a reminder or task is done or should be cancelled\n"
    "remember_fact - gives you NEW information to store for later,"
    ' e.g. "remember that I like tea", "note that Sam is vegetarian"\n'
    "recall_memory - ASKS what you already remember or know,"
    ' e.g. "what do you remember about me?"\n'
    "answer_question - anything else that wants an answer or conversation\n"
    "unknown - unintelligible\n"
    'Reply with JSON only: {"intent": "<name>"}'
)

_REMINDER_SYSTEM = (
    "Extract a reminder from the user's message. The current local time is "
    "{now}. due_at must be in the future: for relative times, add the offset "
    "to the current time (if it is 15:00 and they say 'in 10 minutes', "
    "due_at is 15:10 today). Reply with JSON only: "
    '{{"title": "<what to remind them of, a few words>", '
    '"due_at": "<when, as ISO 8601 local time, e.g. 2026-07-14T15:30:00>"}}'
)

_REMINDER_HELP = (
    "I couldn't work out that reminder. Try: 'jarvis remind me to stretch in 10 minutes'."
)


def parse_intent(raw):
    """Validate a classification response; fall back to answer_question."""
    try:
        intent = json.loads(raw).get("intent")
    except (json.JSONDecodeError, AttributeError, TypeError):
        return "answer_question"
    return intent if intent in INTENTS else "answer_question"


_RELATIVE_RE = re.compile(
    r"\bin\s+(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)\b", re.IGNORECASE
)
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_TITLE_PREFIX_RE = re.compile(
    r"^(please\s+)?remind\s+(me|us)\s*(to\s+|about\s+|that\s+)?", re.IGNORECASE
)


def parse_relative_reminder(prompt, now):
    """Deterministically parse 'remind me to X in N minutes/hours/days'.

    Returns (title, due_at) or None if the prompt has no relative time. Small
    local models get time arithmetic wrong, so this common case never goes
    through the LLM.
    """
    match = _RELATIVE_RE.search(prompt)
    if not match:
        return None
    seconds = int(match.group(1)) * _UNIT_SECONDS[match.group(2)[0].lower()]
    title = (prompt[:match.start()] + prompt[match.end():]).strip()
    title = _TITLE_PREFIX_RE.sub("", title).strip(" .,!") or "reminder"
    return title, now + timedelta(seconds=seconds)


def parse_reminder(raw, now):
    """Validate an extraction response into (title, due_at datetime).

    Raises ValueError with a user-facing message on anything unusable.
    """
    try:
        data = json.loads(raw)
        title = (data.get("title") or "").strip()
        due_raw = (data.get("due_at") or "").strip()
    except (json.JSONDecodeError, AttributeError, TypeError):
        raise ValueError(_REMINDER_HELP)
    if not title:
        raise ValueError(_REMINDER_HELP)
    try:
        due = datetime.fromisoformat(due_raw)
    except ValueError:
        raise ValueError(_REMINDER_HELP)
    if due.tzinfo is None:
        due = due.astimezone()  # model answers in local time
    if due <= now:
        raise ValueError("That time is already in the past. When should I remind you?")
    return title, due


async def classify(prompt):
    try:
        raw = await llm.generate_json(prompt, _CLASSIFY_SYSTEM)
    except Exception:
        log.exception("Intent classification failed; treating as a question")
        return "answer_question"
    return parse_intent(raw)


async def extract_reminder(prompt):
    """Returns (title, due_at). Raises ValueError with a user-facing message."""
    now = datetime.now().astimezone()
    relative = parse_relative_reminder(prompt, now)
    if relative:
        return relative
    try:
        raw = await llm.generate_json(
            prompt, _REMINDER_SYSTEM.format(now=now.isoformat(timespec="seconds"))
        )
    except Exception:
        log.exception("Reminder extraction failed")
        raise ValueError(_REMINDER_HELP)
    return parse_reminder(raw, now)
