# Voice Companion App + Bridge Server

Why: Discord voice receive is blocked (DAVE encryption), so voice input uses an
opt-in companion app on each user's own machine, talking to the single Jarvis
bot process over an authenticated HTTP bridge. Two users (the owner, plus one
remote user in another country) run the same app against the same bot; the
remote user needs nothing but the app - the tunnel runs on the bot host.

## Architecture

```
[Remote PC]                                [Owner's PC = bot host]
JarvisCompanion.exe                        python -m jarvis
  tray toggle ON                             |- Discord bot (unchanged)
  |- openwakeword "hey jarvis" (local)       |- aiohttp bridge on 127.0.0.1:8765
  |- record utterance (RMS endpointing)      |    POST /v1/ask: token auth -> STT
  |- POST WAV -- Tailscale Funnel ---------->|    (faster-whisper) -> handle_core
  |- SAPI speaks reply + toast               |    -> JSON {transcript, reply}
  '- no audio ever stored                    |    -> Q&A posted to Discord log channel
                                             '- Ollama (existing)
Owner's companion points at http://127.0.0.1:8765 directly.
```

## Decisions

- Wake phrase is **"hey Jarvis"**: openWakeWord's pretrained `hey_jarvis_v0.1`
  model; there is no pretrained bare-"jarvis" model. Detection is local (ONNX,
  CPU); `wake_threshold` is a config knob.
- STT on the bot host: companion machines stay lightweight; one whisper model
  install; request audio is transcribed **in memory** and never written to disk.
- Replies are spoken on the machine that asked (companion SAPI TTS), and the
  exchange is logged to `BRIDGE_CHANNEL_ID` on Discord.
- `handle_core()` in `jarvis/bot.py` is the transport-agnostic intent dispatch;
  Discord's `handle_prompt()` and the bridge both call it. Bridge requests use
  a per-user context window (`channel_key="bridge:<user_id>"`), the configured
  `BRIDGE_GUILD_ID` for memory scope, and `BRIDGE_CHANNEL_ID` for reminder
  delivery, so memories/reminders work unchanged.
- Tunnel: **Tailscale Funnel** on the bot host (`tailscale funnel --bg 8765`).
  Free, stable HTTPS URL, no bandwidth cap. Rejected: ngrok free (1 GB/month
  cap), Cloudflare named tunnels (require owning a domain). The bridge binds
  loopback only; every request needs a bearer token even through the tunnel.
- Packaging: PyInstaller **one-dir** build (`companion.spec`) - one-file starts
  slowly and trips antivirus more often. Ship `dist/JarvisCompanion/` + a
  filled-in `companion.ini`.

## Pieces

- `jarvis/bridge.py` - aiohttp app: `GET /v1/health`, `POST /v1/ask`
  (JSON `{"text": ...}` debug path, or multipart WAV in field `audio`).
  Injected `ask`/`post_log` callables keep it testable without Discord.
- `jarvis/stt.py` - lazy faster-whisper singleton (CPU int8) behind a lock.
- `companion/` - standalone package (never imports `jarvis`): `endpoint.py`
  (pure RMS endpointing), `wake.py`, `audio.py`, `client.py`, `tts.py`,
  `tray.py` (pystray; gray/green/red/blue = off/listening/recording/thinking),
  `app.py` (state machine), `config.py` (`companion.ini`).
- Config: `BRIDGE_*` vars in `.env` (see `.env.example`); `companion.ini.example`.
- Tests: `tests/test_bridge.py`, `tests/test_companion_endpoint.py`.

## Known tradeoffs

- First bridge voice request downloads the whisper model (~460 MB) and is slow.
- Intercontinental round trip is realistically 5-15 s; the beep and the blue
  "thinking" icon manage expectations. No streaming STT by design.
- If antivirus flags the exe, fall back to installing Python + running
  `python -m companion` on the remote machine.
