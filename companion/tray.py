"""System-tray UI (pystray). The icon color is the visible listening state:
gray = off, green = listening for the wake word, red = recording,
blue = thinking. Toggling "Listening" off fully releases the microphone.
"""

import pystray
from PIL import Image, ImageDraw

from . import client

STATE_COLORS = {
    "off": (128, 128, 128),
    "listening": (46, 164, 79),
    "recording": (207, 34, 46),
    "thinking": (9, 105, 218),
}


def _icon_image(color):
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(image).ellipse((8, 8, 56, 56), fill=color)
    return image


def build_icon(app):
    def toggle(icon, item):
        app.set_listening(not app.listening_enabled)
        refresh()

    def test_connection(icon, item):
        ok = client.check_health(app.cfg)
        icon.notify(
            "Bridge is reachable." if ok
            else "Bridge NOT reachable - check the url in companion.ini.",
            "Jarvis Companion",
        )

    def quit_app(icon, item):
        app.shutdown()
        icon.stop()

    icon = pystray.Icon(
        "jarvis-companion",
        _icon_image(STATE_COLORS["off"]),
        "Jarvis Companion",
        menu=pystray.Menu(
            pystray.MenuItem(
                "Listening", toggle,
                checked=lambda item: app.listening_enabled, default=True,
            ),
            pystray.MenuItem(lambda item: f"State: {app.state}", None, enabled=False),
            pystray.MenuItem("Test connection", test_connection),
            pystray.MenuItem("Quit", quit_app),
        ),
    )

    def refresh():
        icon.icon = _icon_image(STATE_COLORS.get(app.state, STATE_COLORS["off"]))
        icon.title = f"Jarvis Companion - {app.state}"
        icon.update_menu()

    app.on_state = refresh
    app.notify = lambda text: icon.notify(text, "Jarvis Companion")
    return icon
