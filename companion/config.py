"""Companion configuration, read from companion.ini.

When frozen (PyInstaller), the ini lives next to the exe; in development it
lives at the repository root. Missing sections/keys fall back to defaults so a
minimal ini only needs [bridge] url and token.
"""

import configparser
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CompanionConfig:
    url: str = "http://127.0.0.1:8765"
    token: str = ""
    input_device: str = None  # sounddevice name/index; None = system default
    wake_threshold: float = 0.5
    silence_seconds: float = 1.0
    max_utterance_seconds: float = 15.0
    tts_enabled: bool = True
    tts_rate: int = 175
    tts_voice: str = None


def base_dir():
    """Directory holding companion.ini: next to the exe when frozen."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def load_config(path=None):
    parser = configparser.ConfigParser()
    parser.read(str(path) if path else str(base_dir() / "companion.ini"))
    return CompanionConfig(
        url=parser.get("bridge", "url", fallback=CompanionConfig.url).strip().rstrip("/"),
        token=parser.get("bridge", "token", fallback="").strip(),
        input_device=parser.get("audio", "input_device", fallback="").strip() or None,
        wake_threshold=parser.getfloat("audio", "wake_threshold", fallback=0.5),
        silence_seconds=parser.getfloat("audio", "silence_seconds", fallback=1.0),
        max_utterance_seconds=parser.getfloat("audio", "max_utterance_seconds", fallback=15.0),
        tts_enabled=parser.getboolean("tts", "enabled", fallback=True),
        tts_rate=parser.getint("tts", "rate", fallback=175),
        tts_voice=parser.get("tts", "voice", fallback="").strip() or None,
    )
