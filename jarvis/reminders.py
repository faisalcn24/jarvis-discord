"""Reminder formatting and background delivery.

Creation/listing/completion are plain storage.py calls made from bot.py; this
module owns the user-facing formatting and the delivery loop.
"""

import asyncio
import logging
from datetime import datetime

from . import config
from . import storage
from . import tts

log = logging.getLogger("jarvis.reminders")


def due_stamp(due_at):
    """Discord timestamp markup that renders in each viewer's local time."""
    if isinstance(due_at, str):
        due_at = datetime.fromisoformat(due_at)
    return f"<t:{int(due_at.timestamp())}:R>"


def format_list(rows):
    if not rows:
        return "No active reminders."
    return "\n".join(
        f"#{r['id']} - {r['title']} - due {due_stamp(r['due_at'])}" for r in rows
    )


async def _deliver(bot, reminder):
    channel = bot.get_channel(reminder["channel_id"])
    if channel is None:
        log.warning(
            "Reminder #%s: channel %s not found; dropping it.",
            reminder["id"], reminder["channel_id"],
        )
    else:
        target = reminder["target_user_id"] or reminder["creator_id"]
        await channel.send(f"<@{target}> Reminder: {reminder['title']}")
        if tts.available():
            asyncio.ensure_future(tts.speak(f"Reminder: {reminder['title']}"))
    await asyncio.to_thread(storage.mark_delivered, reminder["id"])


async def scheduler(bot):
    """Poll for due reminders forever. A failed delivery is retried next poll;
    errors are logged and never kill the loop."""
    while True:
        try:
            for reminder in await asyncio.to_thread(storage.due_reminders):
                await _deliver(bot, reminder)
        except Exception:
            log.exception("Reminder delivery failed")
        await asyncio.sleep(config.REMINDER_POLL_SECONDS)
