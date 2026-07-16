# Jarvis - Discord assistant (local LLM)

A staged build of the [PRD](./prd.md). It validates the core understand ->
respond loop with local models before reminders and memory are layered on.

- **Milestone 1 (done):** text chat -> local LLM (Ollama) -> text reply.
- **Spoken replies (done):** Jarvis reads each reply aloud on the PC running
  the bot, using an offline Windows SAPI voice.
- **Music playback (prototype):** `/play` joins your current voice channel and
  plays audio resolved from a YouTube URL or search using `yt-dlp` and FFmpeg.
- **Reminders/tasks (done):** natural language ("jarvis remind me to stretch
  in 10 minutes") or `/remind`, listed with `/reminders`, completed with
  `/done`. Stored in SQLite and delivered to the source channel when due.
- **Persistent memory (done):** "jarvis remember that ..." stores facts in
  SQLite with 30-day rolling retention; they feed later answers. Controlled
  with `/memory view`, `/memory forget`, `/memory off`, `/memory on`.
- **Intent routing (done):** wake-word messages are classified locally
  (reminders, memory, or general Q&A) before dispatch.
- **Next:** the opt-in companion app for voice input.

> **Voice listening is not supported.** Receiving audio from a Discord voice
> channel is blocked by Discord's DAVE end-to-end encryption, which no Python
> or JS bot library can currently decrypt. Speaking/output is a separate path:
> Jarvis can speak replies locally and can send music audio to Discord voice.

**How to talk to it:**

- **Trigger:** start with `jarvis ...` or @mention the bot.
- **Context:** short rolling window per channel, controlled by `MAX_TURNS`.
- **Reset:** `jarvis reset`, `jarvis clear`, or `jarvis forget` wipes a
  channel's context.

---

## 1. Prerequisites

- Python 3.9+
- Ollama: https://ollama.com/download
- FFmpeg on PATH for Discord music playback

## 2. Set Up The Local LLM

```powershell
ollama pull llama3.2:3b
ollama list
```

Want a different model? Pull any Ollama model and set `OLLAMA_MODEL` in `.env`
such as `qwen2.5:3b` or `llama3.1:8b`.

## 3. Create The Discord Bot

1. Go to https://discord.com/developers/applications and create an application.
2. Open the **Bot** tab and add a bot.
3. Under **Privileged Gateway Intents**, enable **MESSAGE CONTENT INTENT**.
4. Reset/copy the bot token for `.env`.
5. Open **OAuth2 -> URL Generator**:
   - Scopes: `bot`, `applications.commands`
   - Bot Permissions: `View Channels`, `Send Messages`, `Read Message History`,
     `Connect`, `Speak`
   - Copy the generated URL, open it, and invite the bot to your server.

## 4. Install And Configure

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

Copy-Item .env.example .env
notepad .env
```

Paste your `DISCORD_TOKEN` into `.env`.

## 5. Run

```powershell
python -m jarvis
```

You should see `Logged in as ...`, an Ollama health-check line, and the TTS
status. Slash commands may take a moment to appear after startup.

## 6. Try It

Text assistant:

```text
jarvis what's the capital of France?
jarvis explain recursion in one sentence
@Jarvis what did I just ask you?
jarvis reset
```

Reminders and memory:

```text
jarvis remind me to stretch in 10 minutes
jarvis what are my reminders?
jarvis done 3
jarvis remember that Faisal prefers short answers
/remind what: stretch  when: tomorrow 9am
/reminders
/done number: 3
/memory view
/memory forget
/memory off
```

Music playback:

```text
/play query: never gonna give you up
/play query: https://www.youtube.com/watch?v=...
/stopmusic
```

The playback message includes buttons for pause/resume, stop, and 30-second
seek steps. Discord does not provide a true draggable slider in bot messages; a
web dashboard would be needed for that.

Assistant replies are posted in chat and spoken aloud on the PC running the bot
when TTS is enabled. Tuning knobs in `.env`: `TTS_VOICE`, `TTS_RATE`,
`TTS_ENABLED`, `FFMPEG_EXECUTABLE`, and `MUSIC_VOLUME`.

---

## Voice Companion & Bridge

Voice input does not use Discord (DAVE encryption blocks bot audio receive).
Instead, each user runs a small opt-in tray app on their own PC that listens
for **"hey Jarvis"**, records the request, and sends it to the bot over an
authenticated HTTP bridge. The bot transcribes it (faster-whisper, in memory
only - audio is never stored), answers with the same intent/LLM pipeline as
chat, posts the exchange to a Discord log channel, and the reply is spoken
aloud on the machine that asked.

### Bridge (on the bot PC)

1. In `.env`, set:

   ```
   BRIDGE_ENABLED=1
   BRIDGE_TOKENS=<token>:<discord-user-id>:<Name>,<token2>:<id2>:<Name2>
   BRIDGE_CHANNEL_ID=<channel for Q&A log + voice reminders>
   BRIDGE_GUILD_ID=<your server id>
   ```

   Generate each token with
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. Restart the bot. Test without any audio:

   ```powershell
   curl http://127.0.0.1:8765/v1/health
   curl -X POST http://127.0.0.1:8765/v1/ask -H "Authorization: Bearer <token>" -H "Content-Type: application/json" -d "{\"text\": \"what time is it\"}"
   ```

   The first *voice* request downloads the whisper model (~460 MB) and is slow.

### Remote access (Tailscale Funnel, bot PC only)

The bridge binds to `127.0.0.1`; expose it through a tunnel instead of the
router. Install Tailscale on the bot PC, then:

```powershell
tailscale funnel --bg 8765
tailscale funnel status   # prints https://<machine>.<tailnet>.ts.net
```

That HTTPS URL is what a remote companion puts in `companion.ini`. Remote users
need nothing except the companion app - no VPN, no port forwarding.

### Companion app (each user's PC)

Development: `pip install -r requirements-companion.txt`, copy
`companion.ini.example` to `companion.ini` (repo root), fill in `url` + `token`,
run `python -m companion`. A tray icon appears: right-click and enable
**Listening** (gray = off, green = listening, red = recording, blue =
thinking). Say "hey Jarvis" - after the beep, the rest of your
sentence is recorded until you pause. Toggling Listening off fully releases the microphone.

To test the microphone, transcription, and bridge without relying on wake-word
detection, run:

```powershell
python -m companion.mic_test
```

Press Enter, speak, then pause. The console displays the live microphone level
and prints what the bridge transcribed. Audio remains in memory. To inspect the
available microphone names/indices, run `python -m companion.mic_test --list-devices`.
Add `--ask` when you also want to test intent routing and Ollama's reply.

Packaging for someone without Python:

```powershell
pip install pyinstaller
python -c "import openwakeword.utils; openwakeword.utils.download_models()"
pyinstaller --noconfirm companion.spec
```

Send them the `dist/JarvisCompanion/` folder zipped, with a filled-in
`companion.ini` next to `JarvisCompanion.exe`. Auto-start: put a shortcut to
the exe in `shell:startup`. If antivirus complains, the fallback is installing
Python and running `python -m companion`.

Privacy: wake-word detection is fully local; audio leaves the machine only
after "hey Jarvis" fires, is transcribed in memory on the bot PC, and is never
written to disk anywhere.

## How It Fits The PRD

| PRD v1 capability    | This build                                     |
| -------------------- | ---------------------------------------------- |
| Local-first LLM      | Done: Ollama, `llama3.2:3b` default            |
| Intent understanding | Done: local LLM routes to PRD intents          |
| Wake word "Jarvis"   | Done: text prefix or @mention                  |
| Spoken replies       | Done: offline Windows SAPI voice               |
| Music playback       | Prototype: `/play` YouTube/FFmpeg playback     |
| Voice listening      | Via opt-in companion app + bridge (not Discord)|
| Conversation memory  | Done: SQLite, 30-day rolling window + controls |
| Reminders/tasks      | Done: text-first create/list/complete/deliver  |

## Files

Source is the `jarvis/` package (run with `python -m jarvis`); tests are in
`tests/`.

- `jarvis/bot.py` - Discord client, message handling, slash commands, intent dispatch
- `jarvis/text_utils.py` - pure helpers: trigger parsing, chunking, TTS sanitizing
- `jarvis/intents.py` - local-LLM intent classification and reminder extraction
- `jarvis/storage.py` - SQLite layer for reminders and memories
- `jarvis/reminders.py` - reminder formatting and background delivery
- `jarvis/memory.py` - persistent memory helpers (opt-out aware)
- `jarvis/music.py` - YouTube resolution, Discord voice playback, seek controls
- `jarvis/llm.py` - async Ollama wrapper and startup health check
- `jarvis/tts.py` - offline text-to-speech for spoken local replies
- `jarvis/bridge.py` - HTTP bridge API for the voice companion app
- `jarvis/stt.py` - faster-whisper speech-to-text for bridge audio uploads
- `jarvis/config.py` - env-driven settings and the system prompt
- `companion/` - voice companion tray app (run with `python -m companion`)
- `companion.spec` / `companion.ini.example` - companion packaging and config
- `.env.example` - copy to `.env` and fill in

## Troubleshooting

- **Bot ignores messages:** confirm MESSAGE CONTENT INTENT is enabled and you
  used `jarvis` or an @mention.
- **Slash commands do not appear:** invite with `applications.commands`, restart
  the bot, and wait briefly for command sync.
- **No local TTS sound:** turn up PC volume, check `TTS_ENABLED=1`, and try
  `TTS_VOICE=Zira`.
- **Music does not start:** install FFmpeg and confirm `ffmpeg -version` works;
  reinstall dependencies so PyNaCl and `yt-dlp` are present.
- **Could not reach local model:** run `ollama serve` or `ollama list`, then
  check `OLLAMA_HOST`.
- **Model not found warning:** run `ollama pull llama3.2:3b` or pull the model
  named by `OLLAMA_MODEL`.
