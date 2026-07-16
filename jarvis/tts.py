"""Local text-to-speech so Jarvis can speak his replies aloud.

Speaking is the *output* half of voice and is independent of the *input* half
(listening), which Discord's DAVE encryption blocks. So this works today: ask
Jarvis something in text chat and he answers out loud on the PC running the bot.

We drive Windows SAPI directly through comtypes (`SAPI.SpVoice`). An earlier
pyttsx3 version only spoke once per process - its run loop went silent after the
first `runAndWait()`. SAPI's synchronous `Speak()` is reliable call after call.

COM objects must be created and used on one thread, so we own a dedicated worker
thread that creates the voice once and plays queued lines in order. Callers
`await speak(text)`, which returns when the line finishes; everything degrades
gracefully (no audio backend, or a failed line, never breaks the text reply).
"""

import asyncio
import concurrent.futures
import logging
import queue
import threading

from . import config

log = logging.getLogger("jarvis.tts")

try:
    import comtypes  # noqa: F401 - Windows SAPI backend
    import comtypes.client  # noqa: F401

    _AVAILABLE = True
except Exception as exc:  # pragma: no cover - non-Windows / no SAPI
    comtypes = None
    _AVAILABLE = False
    log.warning("TTS unavailable (%s); Jarvis won't speak.", exc.__class__.__name__)

_jobs: "queue.Queue" = queue.Queue()
_worker = None
_start_lock = threading.Lock()


def available():
    return _AVAILABLE and config.TTS_ENABLED


def _wpm_to_sapi_rate(wpm):
    """SAPI Rate is an int -10..10 (0 = the voice's normal speed, ~200 wpm).

    Exact words-per-minute isn't controllable through SAPI, so this is an
    intuitive approximation: 200 -> 0, 175 -> -1, 150 -> -2, 250 -> +2.
    """
    return max(-10, min(10, round((wpm - 200) / 25)))


def _make_voice():
    voice = comtypes.client.CreateObject("SAPI.SpVoice")
    if config.TTS_RATE:
        try:
            voice.Rate = _wpm_to_sapi_rate(config.TTS_RATE)
        except Exception:
            log.exception("Setting TTS rate failed; using default.")
    if config.TTS_VOICE:
        try:
            tokens = voice.GetVoices()
            for i in range(tokens.Count):
                token = tokens.Item(i)
                if config.TTS_VOICE.lower() in token.GetDescription().lower():
                    voice.Voice = token
                    log.info("TTS using voice %r.", token.GetDescription())
                    break
            else:
                log.warning("TTS voice %r not found; using default.", config.TTS_VOICE)
        except Exception:
            log.exception("Selecting TTS voice failed; using default.")
    return voice


def _worker_loop():
    """Own one SAPI voice on this thread and speak queued lines in order."""
    try:
        comtypes.CoInitialize()
    except Exception:
        pass
    try:
        voice = _make_voice()
    except Exception:
        log.exception("TTS engine init failed; speaking disabled.")
        while True:  # drain so awaiting callers don't hang
            text, fut = _jobs.get()
            if text is None:
                return
            if not fut.done():
                fut.set_result(None)

    while True:
        text, fut = _jobs.get()
        if text is None:  # shutdown sentinel
            return
        try:
            voice.Speak(text)  # synchronous: returns when the line finishes
            if not fut.done():
                fut.set_result(None)
        except Exception as exc:
            log.exception("TTS synthesis failed")
            if not fut.done():
                fut.set_exception(exc)


def _ensure_worker():
    global _worker
    with _start_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_worker_loop, name="jarvis-tts", daemon=True)
            _worker.start()


def warmup():
    """Spin up the voice ahead of time so the first reply isn't slow."""
    if available():
        _ensure_worker()


async def speak(text):
    """Speak `text` aloud, returning once it has finished playing.

    A no-op (never raises) if TTS is unavailable or text is empty, so callers
    can fire-and-forget without guarding the bot's text reply path.
    """
    if not available() or not text or not text.strip():
        return
    _ensure_worker()
    fut: "concurrent.futures.Future" = concurrent.futures.Future()
    _jobs.put((text, fut))
    try:
        await asyncio.wrap_future(fut)
    except Exception:
        log.exception("speak() failed")
