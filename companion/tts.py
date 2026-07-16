"""Local SAPI text-to-speech: the reply is spoken on the machine that asked.

COM objects must be created and used on a single thread (same constraint as
jarvis/tts.py). Speaker is created lazily on the first speak() call, so the
audio worker thread - the only caller - owns the voice.
"""

import logging

log = logging.getLogger("companion.tts")


def _wpm_to_sapi_rate(wpm):
    """Approximate words-per-minute as SAPI's -10..10 rate (0 is ~200 wpm)."""
    return max(-10, min(10, round((wpm - 200) / 25)))


class Speaker:
    def __init__(self, rate=175, voice=None):
        self._rate = rate
        self._voice_name = voice
        self._voice = None
        self._failed = False

    def _make_voice(self):
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitialize()
        except Exception:
            pass
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        if self._rate:
            voice.Rate = _wpm_to_sapi_rate(self._rate)
        if self._voice_name:
            tokens = voice.GetVoices()
            for i in range(tokens.Count):
                token = tokens.Item(i)
                if self._voice_name.lower() in token.GetDescription().lower():
                    voice.Voice = token
                    break
            else:
                log.warning("TTS voice %r not found; using default.", self._voice_name)
        return voice

    def speak(self, text):
        """Speak `text`, blocking until done. Never raises: a broken audio
        stack disables speech but must not kill the listening loop."""
        if self._failed or not text or not text.strip():
            return
        try:
            if self._voice is None:
                self._voice = self._make_voice()
            self._voice.Speak(text)
        except Exception:
            log.exception("TTS failed; disabling speech for this session.")
            self._failed = True
