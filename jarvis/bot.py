"""Jarvis - Discord assistant (local LLM + spoken replies).

Text chat -> intent routing -> local LLM (Ollama) / reminders / memory ->
text reply, spoken aloud on the PC running the bot (offline Windows TTS via
tts.py). Triggered by the wake word ("jarvis ...") or an @mention, with a
short rolling per-channel conversation window plus persistent memory and
reminders in SQLite. Model or speech hiccups are caught so the bot stays up.

Listening to a Discord voice channel is intentionally not implemented: Discord's
DAVE end-to-end encryption currently blocks audio *receive* for all Python (and
JS) bot libraries. Speaking (output) is unaffected and handled locally.
"""

import asyncio
import logging
import re
from collections import defaultdict, deque

import discord

from . import bridge
from . import config
from . import intents
from . import memory
from . import music
from . import reminders
from . import storage
from . import tts
from .llm import check_ollama, generate_reply, warmup as llm_warmup
from .text_utils import chunk, parse_trigger, tts_sanitize

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("jarvis")

bot_intents = discord.Intents.default()
bot_intents.message_content = True  # privileged - enable in the dev portal

bot = discord.Bot(intents=bot_intents, auto_sync_commands=False)

# Rolling per-channel conversation context, with a lock per channel so
# concurrent messages can't interleave user/assistant turns.
_history = defaultdict(lambda: deque(maxlen=config.MAX_TURNS * 2))
_channel_locks = defaultdict(asyncio.Lock)
_started = False  # one-time startup work; on_ready refires on reconnect

RESET_WORDS = {"reset", "clear", "forget"}


async def _wrong_channel(ctx):
    """Enforce ALLOWED_CHANNEL_ID for slash commands."""
    if config.ALLOWED_CHANNEL_ID and ctx.channel.id != config.ALLOWED_CHANNEL_ID:
        await ctx.respond("Jarvis commands are disabled in this channel.", ephemeral=True)
        return True
    return False


# --- Music ---

async def _music_autocomplete(ctx):
    return await music.search_choices(ctx.value)

@bot.slash_command(description="Play audio from a YouTube URL or search.")
async def play(
    ctx,
    query: discord.Option(
        str, "YouTube URL or search terms", autocomplete=_music_autocomplete
    ),
):
    if await _wrong_channel(ctx):
        return
    await ctx.defer()
    try:
        track, replaced = await music.play(ctx, query)
    except Exception as exc:
        log.exception("Music playback failed")
        await ctx.followup.send(f"Couldn't start playback: {exc}")
        return

    text = None
    if replaced:
        text = "Replaced the current track."
    await ctx.followup.send(
        text, embed=music.now_playing_embed(track), view=music.MusicControls()
    )


@bot.slash_command(description="Stop music playback and leave the voice channel.")
async def stopmusic(ctx):
    if await _wrong_channel(ctx):
        return
    await music.stop(ctx)
    await ctx.respond("Playback stopped.")


# --- Reminders ---

@bot.slash_command(description="Set a reminder.")
async def remind(
    ctx,
    what: discord.Option(str, "What to be reminded of"),
    when: discord.Option(str, "When, e.g. 'in 10 minutes' or 'tomorrow 9am'"),
):
    if await _wrong_channel(ctx):
        return
    await ctx.defer()
    try:
        _, due = await intents.extract_reminder(f"remind me to {what} at: {when}")
    except ValueError as exc:
        await ctx.followup.send(str(exc))
        return
    rid = await asyncio.to_thread(
        storage.add_reminder, ctx.guild_id, ctx.channel_id, ctx.author.id, what, due
    )
    await ctx.followup.send(f"Reminder #{rid} set: {what}, due {reminders.due_stamp(due)}.")


@bot.slash_command(name="reminders", description="List active reminders.")
async def list_reminders(ctx):
    if await _wrong_channel(ctx):
        return
    rows = await asyncio.to_thread(storage.active_reminders, ctx.guild_id)
    await ctx.respond(reminders.format_list(rows))


@bot.slash_command(description="Mark a reminder as done by its number.")
async def done(ctx, number: discord.Option(int, "Reminder number from /reminders")):
    if await _wrong_channel(ctx):
        return
    ok = await asyncio.to_thread(storage.complete_reminder, number, ctx.guild_id)
    await ctx.respond(
        f"Reminder #{number} completed." if ok else f"No open reminder #{number} here."
    )


# --- Memory controls ---

memory_group = bot.create_group("memory", "View or control what Jarvis remembers.")


@memory_group.command(description="Show what Jarvis remembers in this server.")
async def view(ctx):
    rows = await asyncio.to_thread(storage.get_memories, ctx.guild_id)
    if not rows:
        await ctx.respond("I don't have any stored memories here.", ephemeral=True)
        return
    lines = "\n".join(f"- {r['content']} (from <@{r['user_id']}>)" for r in rows)
    await ctx.respond(chunk(lines)[0], ephemeral=True)


@memory_group.command(description="Delete everything Jarvis remembers from you here.")
async def forget(ctx):
    count = await asyncio.to_thread(storage.delete_memories, ctx.guild_id, ctx.author.id)
    await ctx.respond(f"Deleted {count} stored memories of yours.", ephemeral=True)


@memory_group.command(description="Stop Jarvis from remembering new things about you.")
async def off(ctx):
    await asyncio.to_thread(storage.set_memory_enabled, ctx.author.id, False)
    await ctx.respond("Memory is off for you. Existing memories stay until /memory forget.", ephemeral=True)


@memory_group.command(description="Let Jarvis remember things about you again.")
async def on(ctx):
    await asyncio.to_thread(storage.set_memory_enabled, ctx.author.id, True)
    await ctx.respond("Memory is back on for you.", ephemeral=True)


# --- Chat handling ---

async def generate_for_channel(channel_id, guild_id, prompt):
    """Append prompt to the channel's history, get an LLM reply, and store it."""
    async with _channel_locks[channel_id]:
        history = _history[channel_id]
        turn = {"role": "user", "content": prompt}
        history.append(turn)
        try:
            reply = await generate_reply(
                list(history), extra_context=await memory.context_block(guild_id)
            )
        except Exception:
            # Drop the unanswered turn so failed calls don't pollute context.
            try:
                history.remove(turn)
            except ValueError:
                pass
            raise
        if not reply:
            reply = "(I didn't have anything to say to that.)"
        history.append({"role": "assistant", "content": reply})
        return reply


_FACT_PREFIX_RE = re.compile(r"^(please\s+)?remember\s+(that\s+)?", re.IGNORECASE)
# "remember that ..." is always a fact to store; don't rely on the model,
# which sometimes confuses it with recall_memory.
_FACT_SURE_RE = re.compile(r"^(please\s+)?remember\s+that\s+", re.IGNORECASE)


async def handle_core(prompt, *, guild_id, channel_key, user_id, reminder_channel_id):
    """Route a prompt by intent and return the reply text.

    Transport-agnostic: Discord messages and the companion-app bridge both land
    here. `channel_key` selects the rolling conversation window (any hashable);
    `reminder_channel_id` is the Discord channel reminders get delivered to.
    """
    if _FACT_SURE_RE.match(prompt):
        intent = "remember_fact"
    else:
        intent = await intents.classify(prompt)
    log.info("Intent %s for: %s", intent, prompt[:80])

    if intent == "set_reminder":
        try:
            title, due = await intents.extract_reminder(prompt)
        except ValueError as exc:
            return str(exc)
        rid = await asyncio.to_thread(
            storage.add_reminder, guild_id, reminder_channel_id, user_id, title, due
        )
        return f"Reminder #{rid} set: {title}, due {reminders.due_stamp(due)}."

    if intent == "list_reminders":
        rows = await asyncio.to_thread(storage.active_reminders, guild_id)
        return reminders.format_list(rows)

    if intent == "complete_task":
        if re.search(r"\b(all|every|everything)\b", prompt, re.IGNORECASE):
            count = await asyncio.to_thread(storage.complete_all_reminders, guild_id)
            if count:
                return f"Cleared {count} reminder{'s' if count != 1 else ''}."
            return "No active reminders."
        match = re.search(r"\d+", prompt)
        if match:
            number = int(match.group())
            ok = await asyncio.to_thread(storage.complete_reminder, number, guild_id)
            if ok:
                return f"Reminder #{number} completed."
        rows = await asyncio.to_thread(storage.active_reminders, guild_id)
        return ("Tell me which number (e.g. 'jarvis done 3'), or say 'clear all'.\n"
                + reminders.format_list(rows))

    if intent == "remember_fact":
        fact = _FACT_PREFIX_RE.sub("", prompt).strip() or prompt
        return await memory.remember(guild_id, user_id, fact)

    # answer_question, recall_memory, unknown: normal chat generation with
    # stored memories injected into the system prompt.
    return await generate_for_channel(channel_key, guild_id, prompt)


async def handle_prompt(message, prompt):
    """Route a triggered Discord message prompt (thin shim over handle_core)."""
    return await handle_core(
        prompt,
        guild_id=message.guild.id if message.guild else None,
        channel_key=message.channel.id,
        user_id=message.author.id,
        reminder_channel_id=message.channel.id,
    )


@bot.event
async def on_message(message):
    if message.author.bot or bot.user is None:
        return
    if config.ALLOWED_CHANNEL_ID and message.channel.id != config.ALLOWED_CHANNEL_ID:
        return

    triggered, prompt = parse_trigger(
        message.content, bot.user in message.mentions, bot.user.id, config.WAKE_WORD
    )
    if not triggered:
        return

    if prompt.lower() in RESET_WORDS:
        _history.pop(message.channel.id, None)
        await message.reply("Context cleared.", mention_author=False)
        return
    if not prompt:
        await message.reply("Yes? Ask me anything.", mention_author=False)
        return

    try:
        async with message.channel.typing():
            reply = await handle_prompt(message, prompt)
    except Exception:
        log.exception("Prompt handling failed")
        await message.reply(
            "Sorry - I couldn't reach my local model just now. Is Ollama running?",
            mention_author=False,
        )
        return

    for i, part in enumerate(chunk(reply)):
        if i == 0:
            await message.reply(part, mention_author=False)
        else:
            await message.channel.send(part)

    # Speak the reply aloud on the host PC. Fire-and-forget: runs on its own
    # thread and never breaks the text reply if it fails.
    if tts.available():
        bot.loop.create_task(tts.speak(tts_sanitize(reply)))


@bot.event
async def on_ready():
    global _started
    log.info("Logged in as %s (id=%s)", bot.user, bot.user.id)
    await check_ollama(log)
    if tts.available():
        tts.warmup()
        log.info("Text-to-speech ready; Jarvis will speak his replies aloud.")
    else:
        log.info("Text-to-speech disabled; Jarvis will reply in text only.")

    if not _started:
        _started = True
        bot.loop.create_task(llm_warmup(log))
        bot.add_view(music.MusicControls())  # revive buttons from before a restart
        bot.loop.create_task(reminders.scheduler(bot))
        if config.BRIDGE_ENABLED:
            bot.loop.create_task(bridge.start(bot))

    # Force-sync so new commands publish and stale ones clear on the guilds.
    try:
        guild_ids = [g.id for g in bot.guilds]
        if guild_ids:
            await bot.sync_commands(guild_ids=guild_ids, force=True)
            log.info("Synced commands to guild(s) %s.", guild_ids)
        else:
            await bot.sync_commands()
    except Exception:
        log.exception("Slash command sync failed")
    log.info("Ready. Say '%s ...' or @mention me in chat.", config.WAKE_WORD)


def main():
    if not config.DISCORD_TOKEN:
        raise SystemExit(
            "DISCORD_TOKEN is not set. Copy .env.example to .env and fill it in."
        )
    bot.run(config.DISCORD_TOKEN)


if __name__ == "__main__":
    main()
