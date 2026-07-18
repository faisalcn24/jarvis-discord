"""Thin async wrapper around a local Ollama server."""

import asyncio

import ollama

from . import config

_client = ollama.AsyncClient(host=config.OLLAMA_HOST)


async def _chat(messages, **kwargs):
    """One chat call, bounded by LLM_TIMEOUT_SECONDS so a hung Ollama can't
    leave the bot stuck with a typing indicator forever.

    keep_alive=-1 keeps the model resident: Ollama's default unloads it after
    5 idle minutes, which cost ~9 s of reload on every sporadic request."""
    response = await asyncio.wait_for(
        _client.chat(
            model=config.OLLAMA_MODEL, messages=messages, keep_alive=-1, **kwargs
        ),
        timeout=config.LLM_TIMEOUT_SECONDS,
    )
    return response["message"]["content"].strip()


async def warmup(log):
    """Pre-load the model at startup so the first request doesn't pay the
    cold start. An empty messages list makes Ollama load without generating;
    keep_alive=-1 then keeps it resident."""
    try:
        await _client.chat(model=config.OLLAMA_MODEL, messages=[], keep_alive=-1)
        log.info("Ollama model '%s' loaded and kept resident.", config.OLLAMA_MODEL)
    except Exception:
        log.warning("Ollama warmup failed; the first request will load the model.")


async def generate_reply(history, extra_context=None):
    """Send the system prompt + conversation history to the model and return text.

    `history` is a list of {"role": "user"|"assistant", "content": str}.
    `extra_context` (e.g. stored memories) is appended to the system prompt.
    """
    system = config.SYSTEM_PROMPT
    if extra_context:
        system = f"{system}\n\n{extra_context}"
    messages = [{"role": "system", "content": system}, *history]
    return await _chat(messages, options={"temperature": 0.7})


async def generate_json(prompt, system):
    """Low-temperature JSON-mode call used for intent classification/extraction.

    Returns the raw JSON string; callers parse and validate it.
    """
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]
    return await _chat(messages, format="json", options={"temperature": 0})


def _model_names(data):
    """Extract model names from an Ollama list() response across lib versions."""
    raw = getattr(data, "models", None)
    if raw is None and isinstance(data, dict):
        raw = data.get("models", [])
    names = []
    for m in raw or []:
        name = getattr(m, "model", None)
        if name is None and isinstance(m, dict):
            name = m.get("model") or m.get("name")
        if name:
            names.append(name)
    return names


async def check_ollama(log):
    """Startup health check. Logs a helpful warning instead of crashing."""
    try:
        data = await _client.list()
    except Exception as exc:  # noqa: BLE001 - report any connection failure
        log.warning(
            "Could not reach Ollama at %s (%s). Start it with `ollama serve`.",
            config.OLLAMA_HOST,
            exc.__class__.__name__,
        )
        return False

    if config.OLLAMA_MODEL in _model_names(data):
        log.info("Ollama reachable; model '%s' is available.", config.OLLAMA_MODEL)
        return True

    log.warning(
        "Ollama reachable, but model '%s' was not found. Pull it with: ollama pull %s",
        config.OLLAMA_MODEL,
        config.OLLAMA_MODEL,
    )
    return False
