"""Pure utterance-endpointing helpers.

No audio-library imports, so this module is unit-testable in any environment
(mirrors the jarvis text_utils.py convention).
"""

import math


def rms(frame):
    """Root-mean-square level of a sequence of int16 samples.

    Accepts any sequence of numbers (list, array, numpy array).
    """
    if len(frame) == 0:
        return 0.0
    return math.sqrt(sum(int(s) * int(s) for s in frame) / len(frame))


class Endpointer:
    """Decide when an utterance has ended, from per-frame RMS levels.

    feed() returns "continue" while the utterance is ongoing, "done" once
    enough speech was heard followed by silence_seconds of silence, and
    "timeout" when max_seconds elapsed first (including never hearing speech).
    """

    def __init__(self, frame_seconds, silence_seconds, max_seconds,
                 silence_rms=300, min_speech_frames=3):
        self.silence_frames_needed = max(1, round(silence_seconds / frame_seconds))
        self.max_frames = max(1, round(max_seconds / frame_seconds))
        self.silence_rms = silence_rms
        self.min_speech_frames = min_speech_frames
        self.frames = 0
        self.speech_frames = 0
        self.trailing_silence = 0

    def feed(self, frame_rms):
        self.frames += 1
        if frame_rms >= self.silence_rms:
            self.speech_frames += 1
            self.trailing_silence = 0
        else:
            self.trailing_silence += 1

        if (self.speech_frames >= self.min_speech_frames
                and self.trailing_silence >= self.silence_frames_needed):
            return "done"
        if self.frames >= self.max_frames:
            return "timeout"
        return "continue"
