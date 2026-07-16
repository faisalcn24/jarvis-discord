"""Microphone capture and in-memory WAV encoding.

Raw audio only ever lives in RAM: frames flow through a queue into a rolling
buffer that is uploaded and dropped. Nothing is written to disk.
"""

import io
import queue
import wave

import sounddevice as sd

SAMPLE_RATE = 16000
FRAME_SAMPLES = 1280  # 80 ms at 16 kHz - the frame size openwakeword expects
FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE


def open_stream(device=None):
    """Open a 16 kHz mono int16 input stream feeding a queue of raw frames.

    Returns (stream, frames_queue); the caller must stream.stop() and
    stream.close() to release the microphone.
    """
    frames = queue.Queue()

    def callback(indata, frame_count, time_info, status):
        frames.put(bytes(indata))

    if isinstance(device, str) and device.isdigit():
        device = int(device)
    stream = sd.RawInputStream(
        samplerate=SAMPLE_RATE, channels=1, dtype="int16",
        blocksize=FRAME_SAMPLES, device=device, callback=callback,
    )
    stream.start()
    return stream, frames


def wav_bytes(frames):
    """Encode raw int16 mono frames into an in-memory WAV file."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(b"".join(frames))
    return buf.getvalue()
