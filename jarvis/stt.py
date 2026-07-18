"""Speech-to-text for the companion-app bridge (faster-whisper, CPU).

The model is lazy-loaded on the first request so bot startup stays fast; the
first call also downloads the model to the Hugging Face cache (~460 MB for
"small"), which can take minutes. A single lock serializes transcriptions -
with two users on a box that also runs Ollama, queueing is the right behavior.
"""

import logging
import threading

from . import config

log = logging.getLogger("jarvis.stt")

_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel

        log.info(
            "Loading whisper model %r (first run downloads it)...",
            config.BRIDGE_WHISPER_MODEL,
        )
        _model = WhisperModel(config.BRIDGE_WHISPER_MODEL, device="cpu", compute_type="int8")
        log.info("Whisper model ready.")
    return _model


def warmup():
    """Load the whisper model ahead of the first request. Blocking; call via
    asyncio.to_thread from async code."""
    with _lock:
        _get_model()


def transcribe(wav_file):
    """Transcribe a WAV file-like object to text. Blocking; call via
    asyncio.to_thread from async code."""
    with _lock:
        # beam_size=5 (the faster-whisper default) over greedy decoding:
        # noticeably fewer misheard words on real mic audio, worth the extra
        # decode time. condition_on_previous_text=False stops one misheard
        # segment from steering the rest of a longer clip.
        segments, _info = _get_model().transcribe(
            wav_file,
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
            language=config.BRIDGE_WHISPER_LANGUAGE,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
