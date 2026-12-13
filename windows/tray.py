"""OpenVA for Windows (and Linux) — an early, smaller first cut: a system tray app around the same Python backend
macOS uses (openva.assistant.Assistant). No native UI, no wake word yet: a tray icon with a typed-chat window.

Run:   python -m windows.tray          (from the repo root; needs windows/requirements.txt too)

What works: typed chat, the AI router and its skills that don't need a macOS-only tool (math, timers, weather,
web search, charts, reminders kept in a local file, etc.) — every skill that shells out to osascript/say/afplay/
networksetup/pmset (Reminders, Notes, Calendar, Mail, Messages, FaceTime, mute, Wi-Fi, brightness, dark mode, the
Garmin Instinct watch skills, Spotify/Apple Music control) answers with a plain "that needs a macOS-only tool"
instead of crashing (see openva/skills.py's _invoke).
Speech output: pyttsx3 if installed (`pip install pyttsx3`), else text-only. Speech input (wake word, voice
commands) isn't wired up here yet — faster-whisper/sounddevice should work on Windows, but this first cut doesn't
start the listener, and nobody has run it on a real Windows machine yet. Treat this as a starting point to test
and extend, not a finished port.
"""
from __future__ import annotations

import sys
import threading
import tkinter as tk
from tkinter import scrolledtext

sys.path.insert(0, __file__.rsplit("windows", 1)[0].rstrip("/\\") or ".")   # run from anywhere in the repo

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:
    print("Needs pystray and pillow: pip install -r windows/requirements.txt")
    raise SystemExit(1)

from openva.assistant import Assistant


def _icon_image() -> "Image.Image":
    """The same two-semicircle mark as the Mac menu bar icon, drawn flat (no Pillow font/vector dependency)."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = (32, 32)
    for r, start, color in ((27, 0, (255, 107, 199, 255)), (16, 90, (79, 227, 255, 255))):
        box = [c[0] - r, c[1] - r, c[0] + r, c[1] + r]
        d.arc(box, start, start + 180, fill=color, width=6)
    return img


class ChatWindow:
    """One plain Tkinter window: a scrollback and an entry box. Opened from the tray menu; closing just hides it."""

    def __init__(self, assistant: Assistant):
        self.assistant = assistant
        self.root = tk.Tk()
        self.root.title("Type to OpenVA")
        self.root.geometry("520x420")
        self.root.protocol("WM_DELETE_WINDOW", self.root.withdraw)
        self.log = scrolledtext.ScrolledText(self.root, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        self.entry = tk.Entry(self.root, font=("Segoe UI", 11))
        self.entry.pack(fill="x", padx=8, pady=(0, 8))
        self.entry.bind("<Return>", self._submit)
        self.root.withdraw()                        # starts hidden; the tray menu shows it

    def _append(self, who: str, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", f"{who}: {text}\n\n")
        self.log.configure(state="disabled")
        self.log.see("end")

    def _submit(self, _event=None) -> None:
        q = self.entry.get().strip()
        if not q:
            return
        self.entry.delete(0, "end")
        self._append("You", q)
        threading.Thread(target=self._respond, args=(q,), daemon=True).start()

    def _respond(self, q: str) -> None:
        reply = self.assistant.respond(q)
        self.root.after(0, lambda: self._append("OpenVA", reply))

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.entry.focus_set()


def main() -> None:
    assistant = Assistant(lambda text: None)       # speech output is handled per the config; see audio.py
    window = ChatWindow(assistant)

    def on_open(_icon=None, _item=None):
        window.root.after(0, window.show)

    def on_quit(icon, _item=None):
        icon.stop()
        window.root.after(0, window.root.quit)

    icon = pystray.Icon("OpenVA", _icon_image(), "OpenVA", menu=pystray.Menu(
        pystray.MenuItem("Type to OpenVA…", on_open, default=True),
        pystray.MenuItem("Quit OpenVA", on_quit),
    ))
    threading.Thread(target=icon.run, daemon=True).start()
    window.root.mainloop()


if __name__ == "__main__":
    main()
