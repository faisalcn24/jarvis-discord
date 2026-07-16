"""Persistent memory helpers (opt-out aware) on top of storage.py.

Recall needs no special path: stored facts are injected into the system prompt
of every chat generation via context_block(), so "what do you remember?" is
answered by the normal LLM reply.
"""

import asyncio

from . import storage

# Cap how many facts ride along in the system prompt.
MAX_CONTEXT_FACTS = 20


async def remember(guild_id, user_id, fact):
    """Store a fact unless the user opted out. Returns a short spoken-friendly reply."""
    if await asyncio.to_thread(storage.is_opted_out, user_id):
        return "You've turned memory off, so I won't store that. Use /memory on to re-enable it."
    await asyncio.to_thread(storage.add_memory, guild_id, user_id, fact)
    return f"Noted, I'll remember that: {fact}"


async def context_block(guild_id):
    """A short 'known facts' block for the system prompt, or None if empty."""
    rows = await asyncio.to_thread(storage.get_memories, guild_id)
    if not rows:
        return None
    facts = [r["content"] for r in rows[-MAX_CONTEXT_FACTS:]]
    return "Facts you remember from earlier conversations:\n" + "\n".join(
        f"- {fact}" for fact in facts
    )
