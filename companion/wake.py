"""Wake-word detection via openWakeWord's pretrained "hey jarvis" model.

The trigger phrase is "hey Jarvis" - there is no pretrained bare-"jarvis"
model. Detection runs fully locally (ONNX on CPU); nothing leaves the machine
until after the wake word fires.
"""

import logging
import sys
from pathlib import Path

log = logging.getLogger("companion.wake")

MODEL_FILE = "hey_jarvis_v0.1.onnx"


def _model_path():
    import openwakeword

    path = Path(openwakeword.__file__).parent / "resources" / "models" / MODEL_FILE
    if not path.exists():
        if getattr(sys, "frozen", False):
            raise FileNotFoundError(
                f"{MODEL_FILE} was not bundled with the exe (build with --collect-all openwakeword)."
            )
        # First dev run: fetch the pretrained models (a few MB) into the package.
        log.info("Downloading openWakeWord models (first run)...")
        openwakeword.utils.download_models()
    return path


class WakeDetector:
    def __init__(self, threshold=0.5):
        from openwakeword.model import Model

        self.threshold = threshold
        self._model = Model(wakeword_models=[str(_model_path())], inference_framework="onnx")

    def feed(self, samples):
        """Feed one 1280-sample int16 frame; True when the wake word fired."""
        scores = self._model.predict(samples)
        return max(scores.values()) >= self.threshold

    def reset(self):
        """Clear internal audio buffers (call after handling an utterance)."""
        self._model.reset()
