"""Pure text helpers for the Jarvis bot.

Free of Discord (and any other) runtime dependencies so they can be unit
tested directly - no stubbing required.
"""

import re
from datetime import datetime, timezone

# Characters that may legally follow the wake word ("jarvis, ..." etc.) and
# that are stripped from the front of the remaining prompt.
_BOUNDARY_CHARS = " \t\n,:;!?.-"


def parse_trigger(content, mentioned, bot_id, wake_word):
    """Pure trigger logic: strip the @mention and/or wake word from `content`.

    Returns (triggered, prompt). The wake word only triggers on a word
    boundary, so "jarvistown is nice" is ignored while "jarvis, hello" works.
    """
    content = content.strip()
    triggered = False

    if mentioned:
        triggered = True
        for token in (f"<@{bot_id}>", f"<@!{bot_id}>"):
            content = content.replace(token, "")
        content = content.strip()

    wake = wake_word.lower()
    if content.lower().startswith(wake):
        rest = content[len(wake):]
        if not rest or rest[0] in _BOUNDARY_CHARS:
            triggered = True
            content = rest.lstrip(_BOUNDARY_CHARS)

    return triggered, content


def chunk(text, size=2000):
    """Split text into Discord-sized (<=2000 char) pieces.

    Prefers to break at a newline, then at a space, so words and code lines
    are not cut mid-way; falls back to a hard split for unbroken runs.
    Joining the chunks always reproduces the original text.
    """
    if len(text) <= size:
        return [text]

    chunks = []
    remaining = text
    while len(remaining) > size:
        window = remaining[:size]
        cut = window.rfind("\n") + 1
        if cut <= size // 2:
            cut = window.rfind(" ") + 1
        if cut <= size // 2:
            cut = size
        chunks.append(remaining[:cut])
        remaining = remaining[cut:]
    chunks.append(remaining)
    return chunks


_DISCORD_TS_RE = re.compile(r"<t:(\d+)(?::[a-zA-Z])?>")


def humanize_timestamps(text, now=None):
    """Replace Discord <t:unix:style> markup with plain relative time.

    Discord clients render the markup as the viewer's local time, but spoken
    output and the companion overlay show it raw - they need readable text.
    """
    if now is None:
        now = datetime.now(timezone.utc)

    def phrase(match):
        delta = int(match.group(1)) - int(now.timestamp())
        seconds = abs(delta)
        if seconds < 60:
            return "in under a minute" if delta >= 0 else "moments ago"
        if seconds < 3600:
            n, unit = round(seconds / 60), "minute"
        elif seconds < 86400:
            n, unit = round(seconds / 3600), "hour"
        else:
            n, unit = round(seconds / 86400), "day"
        amount = f"{n} {unit}{'s' if n != 1 else ''}"
        return f"in {amount}" if delta >= 0 else f"{amount} ago"

    return _DISCORD_TS_RE.sub(phrase, text)


_CODE_FENCE_RE = re.compile(r"```.*?(```|$)", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]*)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_URL_RE = re.compile(r"https?://\S+")
_HEADER_RE = re.compile(r"^\s{0,3}#{1,6}\s+", re.MULTILINE)
_QUOTE_RE = re.compile(r"^\s*>+\s?", re.MULTILINE)
_BULLET_RE = re.compile(r"^(\s*)[-*+]\s+", re.MULTILINE)


def tts_sanitize(text):
    """Strip markdown so spoken output doesn't read symbols aloud.

    Code blocks become a short spoken placeholder; links keep their label;
    bare URLs become "a link"; emphasis/heading/quote markers are dropped;
    Discord timestamp markup is spoken as relative time.
    """
    text = humanize_timestamps(text)
    text = _CODE_FENCE_RE.sub(" code omitted. ", text)
    text = _INLINE_CODE_RE.sub(r"\1", text)
    text = _LINK_RE.sub(r"\1", text)
    text = _URL_RE.sub("a link", text)
    text = _HEADER_RE.sub("", text)
    text = _QUOTE_RE.sub("", text)
    text = _BULLET_RE.sub(r"\1", text)
    text = text.replace("*", "").replace("~~", "").replace("__", "").replace("_", " ")
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()
