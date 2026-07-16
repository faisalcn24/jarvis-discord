"""The companion state machine, run on a dedicated audio worker thread.

States: off -> listening (wake-word detection) -> recording (utterance
capture) -> thinking (upload + reply) -> listening. The tray thread drives
set_listening()/shutdown() and renders state changes via the on_state hook.
Toggling listening off closes the input stream entirely - the microphone is
fully released, not just ignored.
"""

import logging
import queue
import threading
import winsound

import numpy as np

from . import audio, client
from .endpoint import Endpointer, rms

log = logging.getLogger("companion.app")

CONNECTION_ERROR_LINE = "I couldn't reach Jarvis. Check the connection."


class App:
    def __init__(self, cfg, speaker=None, wake_factory=None):
        self.cfg = cfg
        self.state = "off"  # off | listening | recording | thinking
        self.on_state = lambda: None   # tray redraw hook
        self.notify = lambda text: None  # tray toast hook
        self._speaker = speaker
        self._wake_factory = wake_factory
        self._wake = None
        self._enabled = threading.Event()
        self._quit = threading.Event()

    @property
    def listening_enabled(self):
        return self._enabled.is_set()

    def set_listening(self, enabled):
        if enabled:
            self._enabled.set()
        else:
            self._enabled.clear()

    def shutdown(self):
        self._quit.set()
        self._enabled.clear()

    def _set_state(self, state):
        self.state = state
        self.on_state()

    def run(self):
        """Worker-thread main loop: one mic session per listening toggle."""
        while not self._quit.is_set():
            if not self._enabled.wait(timeout=0.25):
                continue
            self._run_session()

    def _run_session(self):
        try:
            if self._wake is None:
                self._wake = self._wake_factory(self.cfg.wake_threshold)
            stream, frames = audio.open_stream(self.cfg.input_device)
        except Exception:
            log.exception("Could not start listening")
            self.notify("Could not start listening - check the microphone "
                        "and wake-word model, then toggle Listening again.")
            self._enabled.clear()
            self._set_state("off")
            return

        self._set_state("listening")
        buffer = []
        pointer = None
        try:
            while self._enabled.is_set() and not self._quit.is_set():
                try:
                    frame = frames.get(timeout=0.25)
                except queue.Empty:
                    continue
                samples = np.frombuffer(frame, dtype=np.int16)

                if self.state == "listening":
                    if self._wake.feed(samples):
                        winsound.Beep(880, 150)  # audible "I'm recording" cue
                        buffer = []
                        pointer = Endpointer(
                            audio.FRAME_SECONDS,
                            self.cfg.silence_seconds,
                            self.cfg.max_utterance_seconds,
                        )
                        self._set_state("recording")
                elif self.state == "recording":
                    buffer.append(frame)
                    if pointer.feed(rms(samples)) != "continue":
                        self._finish_utterance(buffer, frames)
                        buffer = []
        finally:
            stream.stop()
            stream.close()
            self._set_state("off")

    def _finish_utterance(self, buffer, frames):
        self._set_state("thinking")
        try:
            transcript, reply = client.ask_audio(self.cfg, audio.wav_bytes(buffer))
        except Exception:
            log.exception("Bridge request failed")
            transcript, reply = "", CONNECTION_ERROR_LINE
        if self._speaker:
            self._speaker.speak(reply)
        self.notify(f"You: {transcript or '(unclear)'}\nJarvis: {reply}")

        # Drop the frames captured while we were busy, then re-arm.
        while True:
            try:
                frames.get_nowait()
            except queue.Empty:
                break
        self._wake.reset()
        self._set_state("listening")
