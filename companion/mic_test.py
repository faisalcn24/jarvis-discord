"""Interactive microphone/bridge diagnostic for the companion app.

Run with ``python -m companion.mic_test``. Audio stays in memory and uses the
same capture, endpointing, configuration, and bridge client as the tray app.
Wake-word detection and text-to-speech are intentionally bypassed.
"""

import argparse
import queue
import sys

import numpy as np

from . import audio, client
from .config import load_config
from .endpoint import Endpointer, rms


def _meter(level):
    bars = min(40, round(level / 250))
    return "#" * bars + "-" * (40 - bars)


def record_once(cfg):
    """Record one utterance and return its in-memory WAV bytes."""
    stream, frames = audio.open_stream(cfg.input_device)
    pointer = Endpointer(
        audio.FRAME_SECONDS,
        cfg.silence_seconds,
        cfg.max_utterance_seconds,
    )
    captured = []
    try:
        print("Recording now -- speak, then pause.")
        while True:
            try:
                frame = frames.get(timeout=1.0)
            except queue.Empty as exc:
                raise RuntimeError("The microphone opened but supplied no audio.") from exc
            captured.append(frame)
            level = rms(np.frombuffer(frame, dtype=np.int16))
            print(f"\rMic level [{_meter(level)}] {level:7.0f}", end="", flush=True)
            result = pointer.feed(level)
            if result != "continue":
                print(f"\nCapture ended: {result}")
                break
    finally:
        stream.stop()
        stream.close()
    return audio.wav_bytes(captured)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Record speech without the wake word and print Jarvis' transcription."
    )
    parser.add_argument(
        "--list-devices", action="store_true", help="list available audio devices and exit"
    )
    parser.add_argument(
        "--ask", action="store_true",
        help="also send the transcript through Jarvis/Ollama and print its reply",
    )
    args = parser.parse_args(argv)

    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return 0

    cfg = load_config()
    print(f"Input device: {cfg.input_device or 'system default'}")
    print(f"Bridge: {cfg.url}")
    print("No audio is written to disk. Press Ctrl+C to quit.")

    while True:
        try:
            input("\nPress Enter to record a test utterance...")
            wav = record_once(cfg)
            print("Uploading for transcription only...")
            if args.ask:
                transcript, reply = client.ask_audio(cfg, wav)
            else:
                transcript = client.transcribe_audio(cfg, wav)
                reply = None
            print(f"Heard: {transcript or '(nothing recognized)'}")
            if args.ask:
                print(f"Jarvis: {reply or '(no reply)'}")
        except KeyboardInterrupt:
            print("\nStopped.")
            return 0
        except Exception as exc:
            print(f"Test failed: {type(exc).__name__}: {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
