"""HTTP client for the Jarvis bridge API."""

import requests

# Intercontinental upload + whisper + LLM can legitimately take a while.
ASK_TIMEOUT = 90
HEALTH_TIMEOUT = 10


def ask_audio(cfg, wav):
    """Upload a WAV clip to /v1/ask; returns (transcript, reply).

    Raises requests exceptions on network/HTTP errors - the caller turns those
    into a spoken error line.
    """
    resp = requests.post(
        f"{cfg.url}/v1/ask",
        headers={"Authorization": f"Bearer {cfg.token}"},
        files={"audio": ("clip.wav", wav, "audio/wav")},
        timeout=ASK_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    return data.get("transcript", ""), data.get("reply", "")


def transcribe_audio(cfg, wav):
    """Upload a WAV clip for speech recognition without invoking Jarvis."""
    resp = requests.post(
        f"{cfg.url}/v1/transcribe",
        headers={"Authorization": f"Bearer {cfg.token}"},
        files={"audio": ("clip.wav", wav, "audio/wav")},
        timeout=ASK_TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json().get("transcript", "")


def check_health(cfg):
    """True when the bridge answers its health endpoint."""
    try:
        return requests.get(f"{cfg.url}/v1/health", timeout=HEALTH_TIMEOUT).status_code == 200
    except requests.RequestException:
        return False
