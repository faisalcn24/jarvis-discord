"""Configuration for the Jarvis Discord prototype.

All values come from environment variables (see .env.example), with sensible
defaults so the bot can run with only DISCORD_TOKEN set.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Repository root (this file lives in the jarvis/ package one level down).
PROJECT_DIR = Path(__file__).resolve().parent.parent

# --- Discord ---
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")

# --- Ollama ---
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
# Give up on a hung model call after this many seconds.
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "60"))

# --- Behavior ---
WAKE_WORD = os.getenv("WAKE_WORD", "jarvis")

_channel = os.getenv("ALLOWED_CHANNEL_ID", "").strip()
ALLOWED_CHANNEL_ID = int(_channel) if _channel.isdigit() else None

MAX_TURNS = int(os.getenv("MAX_TURNS", "8"))

# --- Reminders & persistent memory (SQLite) ---
DB_PATH = os.getenv("DB_PATH", str(PROJECT_DIR / "jarvis.db"))
# Rolling retention for stored memories, per the PRD default.
MEMORY_RETENTION_DAYS = int(os.getenv("MEMORY_RETENTION_DAYS", "30"))
# How often the background task checks for due reminders.
REMINDER_POLL_SECONDS = int(os.getenv("REMINDER_POLL_SECONDS", "30"))

# --- Voice / text-to-speech (Jarvis speaking his replies aloud) ---
# Speak replies out loud on the PC running the bot. Output (speaking) is a
# separate path from input (listening), so it works even though Discord's DAVE
# encryption currently blocks receiving voice.
TTS_ENABLED = os.getenv("TTS_ENABLED", "1").strip().lower() not in ("0", "false", "no", "")
# Words per minute. pyttsx3/SAPI default is ~200; lower is calmer/clearer.
_tts_rate = os.getenv("TTS_RATE", "175").strip()
TTS_RATE = int(_tts_rate) if _tts_rate.lstrip("-").isdigit() else None
# Substring to pick a system voice (e.g. "Zira", "David" on Windows). Blank = default.
TTS_VOICE = os.getenv("TTS_VOICE", "").strip() or None

# --- Companion-app bridge (HTTP API for the voice companion app) ---
BRIDGE_ENABLED = os.getenv("BRIDGE_ENABLED", "0").strip().lower() not in ("0", "false", "no", "")
# Bind to loopback by default; expose only through a tunnel (e.g. Tailscale Funnel).
BRIDGE_HOST = os.getenv("BRIDGE_HOST", "127.0.0.1").strip() or "127.0.0.1"
BRIDGE_PORT = int(os.getenv("BRIDGE_PORT", "8765"))
# Comma-separated "token:discord_user_id:Display Name" entries, one per user.
BRIDGE_TOKENS = os.getenv("BRIDGE_TOKENS", "")
_bridge_channel = os.getenv("BRIDGE_CHANNEL_ID", "").strip()
BRIDGE_CHANNEL_ID = int(_bridge_channel) if _bridge_channel.isdigit() else None
_bridge_guild = os.getenv("BRIDGE_GUILD_ID", "").strip()
BRIDGE_GUILD_ID = int(_bridge_guild) if _bridge_guild.isdigit() else None
# faster-whisper model size for bridge speech-to-text (tiny/base/small/medium).
BRIDGE_WHISPER_MODEL = os.getenv("BRIDGE_WHISPER_MODEL", "small").strip() or "small"
# Fixed language code (e.g. "en") or blank for auto-detect.
BRIDGE_WHISPER_LANGUAGE = os.getenv("BRIDGE_WHISPER_LANGUAGE", "").strip() or None

# --- Music playback ---
# FFmpeg must be installed separately and available on PATH, unless this points
# to a specific ffmpeg.exe.
_local_ffmpeg = PROJECT_DIR / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
FFMPEG_EXECUTABLE = os.getenv(
    "FFMPEG_EXECUTABLE",
    str(_local_ffmpeg) if _local_ffmpeg.exists() else "ffmpeg",
).strip() or "ffmpeg"
_music_volume = os.getenv("MUSIC_VOLUME", "0.5").strip()
try:
    MUSIC_VOLUME = max(0.0, min(2.0, float(_music_volume)))
except ValueError:
    MUSIC_VOLUME = 0.5

# Persona for the prototype. Kept brief/conversational on purpose: the PRD is
# voice-first, so responses should read well when (eventually) spoken aloud.
SYSTEM_PROMPT = os.getenv(
    "SYSTEM_PROMPT",
    (
        "You are Jarvis, a helpful assistant on a private Discord server. "
        "You are voice-first by design, so keep replies brief, natural, and "
        "conversational - usually one to three sentences, since they are read "
        "aloud. If a request is ambiguous, ask one short clarifying question. "
        "If you cannot help with something, say so briefly and suggest a next step."
    ),
)
