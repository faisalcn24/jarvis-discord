"""HTTP bridge for the voice companion app.

A small aiohttp server on the bot's event loop. The companion app records an
utterance on the user's machine and POSTs it here; the bridge transcribes it
(faster-whisper, in memory only - request audio is never written to disk),
routes the text through the same intent pipeline as Discord messages, posts
the exchange to a Discord log channel, and returns the reply as JSON.

Interface (all under BRIDGE_HOST:BRIDGE_PORT, loopback by default - expose it
only through a tunnel such as Tailscale Funnel):

- GET  /v1/health -> {"status": "ok"}; no auth, for connectivity checks.
- POST /v1/ask    -> {"transcript": ..., "reply": ...}. Requires
  "Authorization: Bearer <token>" where the token is configured in
  BRIDGE_TOKENS. Body is either JSON {"text": "..."} (debug/testing, skips
  speech-to-text) or multipart/form-data with a WAV file in field "audio".
"""

import asyncio
import logging
import re
from collections import namedtuple

from aiohttp import web

from . import config
from .text_utils import chunk, humanize_timestamps

log = logging.getLogger("jarvis.bridge")

# One authorized companion user: their Discord user id (for memory/reminder
# attribution) and a display name for the Discord log channel.
BridgeUser = namedtuple("BridgeUser", "user_id name")


def parse_tokens(raw):
    """Parse BRIDGE_TOKENS ("token:discord_user_id:Name,...") into a dict.

    Returns {token: BridgeUser}. Malformed entries are logged and skipped so
    one typo doesn't lock every user out.
    """
    tokens = {}
    for entry in (raw or "").split(","):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split(":", 2)
        if len(parts) != 3 or not parts[0] or not parts[1].strip().isdigit() or not parts[2].strip():
            log.warning("Ignoring malformed BRIDGE_TOKENS entry (want token:user_id:name).")
            continue
        tokens[parts[0]] = BridgeUser(int(parts[1].strip()), parts[2].strip())
    return tokens


def bearer_token(auth_header):
    """Extract the token from an "Authorization: Bearer x" header, else None."""
    if not auth_header:
        return None
    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() != "bearer":
        return None
    return token.strip() or None


def strip_wake(transcript, wake_word):
    """Remove wake-phrase residue the recording may have caught at the start.

    The companion starts recording right after wake-word detection, so the
    clip sometimes begins with a tail of "hey jarvis". Only a leading
    "[hey ]<wake_word>" is stripped; anything else is left untouched.
    """
    text = transcript.strip()
    match = re.match(
        rf"^(?:hey[\s,]+)?{re.escape(wake_word)}\b[\s,:;!?.-]*", text, re.IGNORECASE
    )
    return text[match.end():] if match else text


def format_log_post(name, transcript, reply):
    """The Q&A post for the Discord log channel."""
    return f"**{name}:** {transcript}\n**Jarvis:** {reply}"


# A 30 s clip of 16 kHz mono PCM16 is ~960 KB; aiohttp's 1 MB default is too tight.
MAX_UPLOAD_BYTES = 8 * 1024 * 1024

_NOT_HEARD = "I didn't catch that."


def create_app(ask, post_log, tokens):
    """Build the aiohttp application.

    `ask(user: BridgeUser, prompt: str) -> str` and
    `post_log(name, transcript, reply)` are injected async callables so this
    HTTP layer can be tested without Discord or an LLM.
    """

    async def health(request):
        return web.json_response({"status": "ok"})

    async def ask_route(request):
        user = tokens.get(bearer_token(request.headers.get("Authorization")))
        if user is None:
            return web.json_response({"error": "unauthorized"}, status=401)

        if request.content_type == "multipart/form-data":
            transcript = await _transcribe_upload(request)
            if transcript is None:
                return web.json_response(
                    {"error": "multipart body needs a WAV file in field 'audio'"},
                    status=400,
                )
        else:
            try:
                data = await request.json()
            except Exception:
                return web.json_response({"error": "invalid JSON body"}, status=400)
            transcript = data.get("text", "") if isinstance(data, dict) else ""
            if not isinstance(transcript, str) or not transcript.strip():
                return web.json_response({"error": "missing 'text'"}, status=400)

        prompt = strip_wake(transcript, config.WAKE_WORD)
        if not prompt:
            return web.json_response({"transcript": "", "reply": _NOT_HEARD})

        try:
            reply = await ask(user, prompt)
        except Exception:
            log.exception("Bridge request failed during intent handling")
            return web.json_response(
                {"error": "The assistant could not answer. Is Ollama running?"},
                status=502,
            )

        # Fire-and-forget: the companion should hear the reply without
        # waiting on the Discord round trip.
        async def log_post():
            try:
                await post_log(user.name, prompt, reply)
            except Exception:
                log.exception("Bridge log post to Discord failed")

        asyncio.get_running_loop().create_task(log_post())

        # The Discord log keeps <t:...> markup (it renders there); the
        # companion shows and speaks the reply, so it gets plain time text.
        return web.json_response(
            {"transcript": prompt, "reply": humanize_timestamps(reply)}
        )

    async def transcribe_route(request):
        """Transcribe an authenticated clip without invoking the LLM."""
        user = tokens.get(bearer_token(request.headers.get("Authorization")))
        if user is None:
            return web.json_response({"error": "unauthorized"}, status=401)
        if request.content_type != "multipart/form-data":
            return web.json_response(
                {"error": "multipart body needs a WAV file in field 'audio'"},
                status=400,
            )
        transcript = await _transcribe_upload(request)
        if transcript is None:
            return web.json_response(
                {"error": "multipart body needs a WAV file in field 'audio'"},
                status=400,
            )
        return web.json_response({"transcript": transcript})

    app = web.Application(client_max_size=MAX_UPLOAD_BYTES)
    app.router.add_get("/v1/health", health)
    app.router.add_post("/v1/ask", ask_route)
    app.router.add_post("/v1/transcribe", transcribe_route)
    return app


async def _transcribe_upload(request):
    """Read the multipart "audio" field into memory and transcribe it.

    Returns the transcript, or None if the field is missing. The audio bytes
    live only in this function - never written to disk.
    """
    import io

    from . import stt

    reader = await request.multipart()
    while True:
        part = await reader.next()
        if part is None:
            return None
        if part.name == "audio":
            audio = io.BytesIO(await part.read(decode=False))
            break
    return await asyncio.to_thread(stt.transcribe, audio)


async def start(bot):
    """Run the bridge server on the bot loop. Called once from on_ready.

    Never raises: any startup failure is logged and the Discord bot stays up.
    """
    from .bot import handle_core  # runtime import; bot.py imports this module

    tokens = parse_tokens(config.BRIDGE_TOKENS)
    if not tokens:
        log.warning("BRIDGE_ENABLED is set but BRIDGE_TOKENS has no valid entries; bridge not started.")
        return

    async def ask(user, prompt):
        return await handle_core(
            prompt,
            guild_id=config.BRIDGE_GUILD_ID,
            channel_key=f"bridge:{user.user_id}",
            user_id=user.user_id,
            reminder_channel_id=config.BRIDGE_CHANNEL_ID,
        )

    async def post_log(name, transcript, reply):
        if not config.BRIDGE_CHANNEL_ID:
            return
        channel = bot.get_channel(config.BRIDGE_CHANNEL_ID)
        if channel is None:
            log.warning("Bridge log channel %s not found.", config.BRIDGE_CHANNEL_ID)
            return
        for part in chunk(format_log_post(name, transcript, reply)):
            await channel.send(part)

    runner = web.AppRunner(create_app(ask, post_log, tokens))
    try:
        await runner.setup()
        await web.TCPSite(runner, config.BRIDGE_HOST, config.BRIDGE_PORT).start()
    except Exception:
        log.exception(
            "Bridge server failed to start on %s:%s", config.BRIDGE_HOST, config.BRIDGE_PORT
        )
        return
    log.info(
        "Bridge listening on http://%s:%s for %d user(s).",
        config.BRIDGE_HOST, config.BRIDGE_PORT, len(tokens),
    )

    # Preload the whisper model in the background so the first voice request
    # doesn't pay the model load (and, on a fresh machine, the download).
    from . import stt

    async def warm_stt():
        try:
            await asyncio.to_thread(stt.warmup)
            log.info("Whisper model preloaded.")
        except Exception:
            log.exception("Whisper preload failed; the first request will load it.")

    asyncio.get_running_loop().create_task(warm_stt())
