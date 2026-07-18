"""Translucent conversation overlay (tkinter), shown when Jarvis is called.

Tkinter is single-threaded, so the window lives on its own daemon thread and
every public method is thread-safe: it enqueues a callable that the Tk thread
drains via after(). The window is borderless, always on top, and hidden until
the wake word fires; ✕ hides it again (history is kept). If Tk cannot start,
`available` turns False and the caller falls back to tray notifications.
"""

import logging
import queue
import threading

log = logging.getLogger("companion.overlay")

_POLL_MS = 50
_BG = "#14161f"
_FG = "#e8e8e8"
_MUTED = "#9aa0b0"
_YOU = "#8ab4ff"
_JARVIS = "#8fd68f"
_FONT = ("Segoe UI", 10)

IDLE_STATUS = 'Say "hey Jarvis" to talk'


class Overlay:
    def __init__(self, alpha=0.88):
        self._alpha = alpha
        self._calls = queue.Queue()
        self._failed = False
        threading.Thread(target=self._run, name="companion-overlay", daemon=True).start()

    @property
    def available(self):
        return not self._failed

    # --- thread-safe API (called from the audio worker / tray threads) ---

    def wake(self):
        """Show the window: Jarvis was called and is recording."""
        self._post(lambda: self._show("Listening..."))

    def thinking(self):
        self._post(lambda: self._set_status("Thinking..."))

    def exchange(self, transcript, reply):
        def apply():
            self._append("You", transcript, "you")
            self._append("Jarvis", reply, "jarvis")
            self._set_status(IDLE_STATUS)
        self._post(apply)

    def shutdown(self):
        self._post(lambda: self._root.destroy())

    def _post(self, fn):
        if not self._failed:
            self._calls.put(fn)

    # --- everything below runs on the overlay thread only ---

    def _run(self):
        try:
            import tkinter as tk
            self._build(tk)
        except Exception:
            log.exception("Overlay unavailable; using tray notifications instead.")
            self._failed = True
            return
        self._root.mainloop()

    def _build(self, tk):
        root = tk.Tk()
        root.withdraw()
        root.overrideredirect(True)  # borderless; ✕ and drag are our own
        root.attributes("-topmost", True, "-alpha", self._alpha)
        root.configure(bg=_BG)
        width, height = 400, 320
        x = root.winfo_screenwidth() - width - 24
        y = root.winfo_screenheight() - height - 90  # clear of the taskbar
        root.geometry(f"{width}x{height}+{x}+{y}")

        header = tk.Frame(root, bg=_BG)
        header.pack(fill="x", padx=10, pady=(8, 4))
        title = tk.Label(header, text="Jarvis", bg=_BG, fg=_FG,
                         font=(_FONT[0], _FONT[1], "bold"))
        title.pack(side="left")
        self._status = tk.Label(header, text=IDLE_STATUS, bg=_BG, fg=_MUTED,
                                font=(_FONT[0], 9))
        self._status.pack(side="left", padx=8)
        close = tk.Label(header, text="✕", bg=_BG, fg=_MUTED,
                         font=_FONT, cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda event: root.withdraw())
        for widget in (header, title, self._status):
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)

        body = tk.Frame(root, bg=_BG)
        body.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._text = tk.Text(body, bg=_BG, fg=_FG, wrap="word", bd=0,
                             highlightthickness=0, font=_FONT, state="disabled")
        scrollbar = tk.Scrollbar(body, command=self._text.yview, width=10)
        self._text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self._text.pack(side="left", fill="both", expand=True)
        self._text.tag_configure("you", foreground=_YOU,
                                 font=(_FONT[0], _FONT[1], "bold"))
        self._text.tag_configure("jarvis", foreground=_JARVIS,
                                 font=(_FONT[0], _FONT[1], "bold"))

        self._root = root
        self._drain()

    def _drain(self):
        """Run queued calls from other threads; reschedules itself forever."""
        while True:
            try:
                call = self._calls.get_nowait()
            except queue.Empty:
                break
            try:
                call()
            except Exception:
                log.exception("Overlay update failed")
        self._root.after(_POLL_MS, self._drain)

    def _show(self, status):
        self._set_status(status)
        self._root.deiconify()
        self._root.lift()

    def _set_status(self, text):
        self._status.configure(text=text)

    def _append(self, name, text, tag):
        widget = self._text
        widget.configure(state="normal")
        if widget.index("end-1c") != "1.0":  # not the first entry
            widget.insert("end", "\n\n" if tag == "you" else "\n")
        widget.insert("end", f"{name}: ", tag)
        widget.insert("end", text)
        widget.configure(state="disabled")
        widget.see("end")

    def _drag_start(self, event):
        self._drag_dx = event.x_root - self._root.winfo_x()
        self._drag_dy = event.y_root - self._root.winfo_y()

    def _drag_move(self, event):
        self._root.geometry(
            f"+{event.x_root - self._drag_dx}+{event.y_root - self._drag_dy}"
        )
