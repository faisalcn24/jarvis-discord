"""Entry point: python -m companion (or the packaged JarvisCompanion.exe).

The tray icon runs on the main thread; audio/wake/upload work runs on one
daemon worker thread, and the conversation overlay window on another.
Listening starts OFF - the user opts in via the tray.
"""

import logging
import threading

from . import tray, tts
from .app import App
from .config import load_config
from .overlay import Overlay
from .wake import WakeDetector


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = load_config()
    if not cfg.token:
        logging.warning("No bridge token in companion.ini; requests will be rejected.")

    speaker = tts.Speaker(cfg.tts_rate, cfg.tts_voice) if cfg.tts_enabled else None
    app = App(cfg, speaker=speaker, wake_factory=WakeDetector, overlay=Overlay())
    icon = tray.build_icon(app)

    threading.Thread(target=app.run, name="companion-audio", daemon=True).start()
    icon.run()  # blocks until Quit


if __name__ == "__main__":
    main()
