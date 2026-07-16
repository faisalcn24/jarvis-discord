"""YouTube music playback for Jarvis.

This sends audio *to* a Discord voice channel. It does not receive/listen to
Discord voice audio.
"""

import asyncio
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

import discord

from . import config

log = logging.getLogger("jarvis.music")

YOUTUBE_RE = re.compile(r"^https?://", re.IGNORECASE)


@dataclass
class Track:
    title: str
    webpage_url: str
    stream_url: str
    duration: Optional[int] = None
    thumbnail: Optional[str] = None


@dataclass
class GuildPlayer:
    voice: Optional[Any] = None
    current: Optional[Track] = None
    started_at: float = 0.0  # time.monotonic() when playback (re)started; 0 = stopped
    offset: int = 0
    # Incremented on every play/seek/stop so a late `after=` callback from a
    # replaced track can't clobber the state of the one now playing.
    session: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


_players: Dict[int, GuildPlayer] = {}


def _format_seconds(seconds: Optional[int]) -> str:
    if seconds is None:
        return "live"
    minutes, secs = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _query_to_source(query: str) -> str:
    query = query.strip()
    if not query:
        raise RuntimeError("Give me a YouTube URL or search terms.")
    if YOUTUBE_RE.match(query):
        return query
    return f"ytsearch1:{query}"


async def search_choices(query: str):
    if len(query.strip()) < 2:
        return []

    def search():
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "extract_flat": True}) as ydl:
            return ydl.extract_info(f"ytsearch10:{query}", download=False)["entries"]

    try:
        results = await asyncio.to_thread(search)
        return [discord.OptionChoice(
            name=item["title"][:100],
            value=item.get("webpage_url") or f"https://youtu.be/{item['id']}",
        ) for item in results if item]
    except Exception:
        return []


def _ffmpeg_available() -> bool:
    executable = config.FFMPEG_EXECUTABLE.strip().strip('"')
    if os.path.dirname(executable):
        return os.path.isfile(executable)
    return shutil.which(executable) is not None


def _ensure_ffmpeg_available():
    if not _ffmpeg_available():
        raise RuntimeError(
            "FFmpeg was not found. Install FFmpeg or set FFMPEG_EXECUTABLE in .env."
        )


def _require_guild(ctx):
    guild = getattr(ctx, "guild", None)
    if not guild:
        raise RuntimeError("Music playback only works in a server voice channel.")
    return guild


def _extract_track_sync(query: str) -> Track:
    try:
        import yt_dlp
    except ImportError as exc:
        raise RuntimeError(
            "yt-dlp is not installed. Run `pip install -r requirements.txt`."
        ) from exc

    options = {
        "format": "bestaudio/best",
        "default_search": "ytsearch1",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "extract_flat": False,
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(_query_to_source(query), download=False)

    if not info:
        raise RuntimeError("No YouTube results found.")

    if "entries" in info:
        entries = [entry for entry in info["entries"] if entry]
        if not entries:
            raise RuntimeError("No YouTube results found.")
        info = entries[0]

    stream_url = info.get("url")
    webpage_url = info.get("webpage_url") or info.get("original_url") or query
    title = info.get("title") or webpage_url
    duration = info.get("duration")
    thumbnail = info.get("thumbnail")
    if not stream_url:
        raise RuntimeError("Could not resolve an audio stream for that result.")
    return Track(
        title=title,
        webpage_url=webpage_url,
        stream_url=stream_url,
        duration=duration,
        thumbnail=thumbnail,
    )


async def extract_track(query: str) -> Track:
    return await asyncio.to_thread(_extract_track_sync, query)


async def _fresh_track(track: Track) -> Track:
    """Resolve a fresh stream URL while preserving the selected video."""
    fresh = await extract_track(track.webpage_url)
    if not fresh.duration:
        fresh.duration = track.duration
    return fresh


def _make_source(track: Track, start_at: int = 0):
    before_options = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
    if start_at > 0:
        before_options = f"-ss {start_at} {before_options}"
    audio = discord.FFmpegPCMAudio(
        track.stream_url,
        executable=config.FFMPEG_EXECUTABLE,
        before_options=before_options,
        options="-vn",
    )
    return discord.PCMVolumeTransformer(audio, volume=config.MUSIC_VOLUME)


def _clamp_position(track: Track, seconds: int) -> int:
    seconds = max(0, seconds)
    if track.duration is None:
        return seconds
    return min(seconds, max(0, track.duration - 1))


async def _connect_to_author_voice(ctx):
    guild = _require_guild(ctx)

    voice_state = getattr(ctx.author, "voice", None)
    channel = getattr(voice_state, "channel", None)
    if channel is None:
        raise RuntimeError("Join a voice channel first, then use `/play`.")

    voice = guild.voice_client
    if voice and hasattr(voice, "is_connected") and not voice.is_connected():
        voice = None
    if voice and voice.channel != channel:
        await voice.move_to(channel)
    elif not voice:
        voice = await channel.connect()
    return voice


def _elapsed(player: GuildPlayer) -> int:
    if not player.current:
        return 0
    if not player.voice or not player.voice.is_playing() or not player.started_at:
        return player.offset
    return player.offset + int(time.monotonic() - player.started_at)


def _on_playback_done(guild_id: int, session: int, error: Optional[Exception]):
    """Runs on the voice player thread when a track ends or is stopped."""
    if error:
        log.warning("Music playback ended with an error: %s", error)
    player = _players.get(guild_id)
    if not player or player.session != session:
        return  # a newer play/seek already owns this player
    if player.started_at:
        player.offset += int(time.monotonic() - player.started_at)
        player.started_at = 0.0


def _start(player: GuildPlayer, guild_id: int, track: Track, offset: int):
    """Swap in `track` at `offset` on the player's connected voice client."""
    player.session += 1
    session = player.session
    if player.voice.is_playing() or player.voice.is_paused():
        player.voice.stop()
    player.current = track
    player.offset = offset
    player.started_at = time.monotonic()
    player.voice.play(
        _make_source(track, start_at=offset),
        after=lambda error: _on_playback_done(guild_id, session, error),
    )


async def play(ctx, query: str) -> Tuple[Track, bool]:
    """Play `query`, returning (track, replaced_a_playing_track)."""
    guild = _require_guild(ctx)
    _ensure_ffmpeg_available()
    track = await extract_track(query)  # network lookup happens outside the lock
    player = _players.setdefault(guild.id, GuildPlayer())
    async with player.lock:
        voice = await _connect_to_author_voice(ctx)
        replaced = voice.is_playing() or voice.is_paused()
        player.voice = voice
        _start(player, guild.id, track, offset=0)
        return track, replaced


async def seek(ctx, seconds: int) -> Track:
    guild = _require_guild(ctx)
    player = _players.setdefault(guild.id, GuildPlayer())
    async with player.lock:
        if not player.current:
            raise RuntimeError("Nothing is playing.")
        if not player.voice:
            player.voice = await _connect_to_author_voice(ctx)
        seconds = _clamp_position(player.current, seconds)

        track = await _fresh_track(player.current)
        _start(player, guild.id, track, offset=seconds)
        return track


async def seek_relative(ctx, delta_seconds: int) -> Tuple[Track, int]:
    guild = _require_guild(ctx)
    player = _players.get(guild.id)
    if not player or not player.current:
        raise RuntimeError("Nothing is playing.")
    target = _elapsed(player) + delta_seconds
    position = _clamp_position(player.current, target)
    track = await seek(ctx, target)
    return track, position


async def toggle_pause(ctx) -> bool:
    guild = _require_guild(ctx)
    player = _players.get(guild.id)
    if not player or not player.voice:
        raise RuntimeError("Nothing is playing.")
    if player.voice.is_paused():
        player.started_at = time.monotonic()
        player.voice.resume()
        return False
    if player.voice.is_playing():
        player.offset = _elapsed(player)
        player.voice.pause()
        return True
    raise RuntimeError("Nothing is playing.")


async def stop(ctx):
    guild = _require_guild(ctx)
    player = _players.get(guild.id)
    if not player or not player.voice:
        return
    if player.voice.is_playing() or player.voice.is_paused():
        player.voice.stop()
    await player.voice.disconnect()
    _players.pop(guild.id, None)


def now_playing_text(track: Track, position: int = 0) -> str:
    return (
        f"Now playing: **{track.title}**\n"
        f"Position: `{_format_seconds(position)}` / `{_format_seconds(track.duration)}`"
    )


def now_playing_embed(track: Track, position: int = 0) -> discord.Embed:
    embed = discord.Embed(
        title=track.title,
        url=track.webpage_url,
        description=(
            f"`{_format_seconds(position)}` / `{_format_seconds(track.duration)}`"
        ),
        color=discord.Color.blurple(),
    )
    if track.thumbnail:
        embed.set_thumbnail(url=track.thumbnail)
    embed.set_author(name="Now playing")
    return embed


class MusicControls(discord.ui.View):
    """Playback buttons. Stable custom_ids + timeout=None make this a
    persistent view, so buttons keep working after a bot restart once
    `bot.add_view(MusicControls())` is registered in on_ready()."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="-30s", style=discord.ButtonStyle.secondary,
                       custom_id="jarvis:music:rewind")
    async def rewind(self, button, interaction):
        await _handle_seek_button(interaction, -30)

    @discord.ui.button(label="Pause", style=discord.ButtonStyle.secondary,
                       custom_id="jarvis:music:pause")
    async def pause(self, button, interaction):
        try:
            paused = await toggle_pause(interaction)
        except RuntimeError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        button.label = "Resume" if paused else "Pause"
        await interaction.response.edit_message(view=self)

    @discord.ui.button(label="+30s", style=discord.ButtonStyle.secondary,
                       custom_id="jarvis:music:forward")
    async def forward(self, button, interaction):
        await _handle_seek_button(interaction, 30)

    @discord.ui.button(label="Stop", style=discord.ButtonStyle.danger,
                       custom_id="jarvis:music:stop")
    async def stop_button(self, button, interaction):
        await stop(interaction)
        await interaction.response.edit_message(
            content="Playback stopped.", embed=None, view=None
        )


async def _handle_seek_button(interaction, delta_seconds: int):
    try:
        track, position = await seek_relative(interaction, delta_seconds)
    except RuntimeError as exc:
        await interaction.response.send_message(str(exc), ephemeral=True)
        return
    await interaction.response.edit_message(
        content=None,
        embed=now_playing_embed(track, position),
        view=MusicControls(),
    )
