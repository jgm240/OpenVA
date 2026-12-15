"""OpenVA for Windows (and Linux) — a normal window, like the Mac app, not a tray-only tool.

Run (from the repo root):
    pip install -r requirements.txt -r windows/requirements.txt
    python -m windows.app

A window opens right away, the same way the Mac app opens its chat window. Closing it tucks the app back to a tray
icon (same idea as the Mac menu bar icon) instead of quitting; open it again from there. This reuses the same
Python backend macOS uses (openva.assistant.Assistant) in-process — no separate process, no IPC.

See windows/README.md for what works, what's macOS-only and answers with a plain message instead of crashing, and
what's untested on real Windows (this was written and reviewed on a Mac; nobody has run it on Windows yet).
"""
from __future__ import annotations

import sys
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

sys.path.insert(0, __file__.rsplit("windows", 1)[0].rstrip("/\\") or ".")   # run from anywhere in the repo

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:
    print("Needs pystray and pillow: pip install -r windows/requirements.txt")
    raise SystemExit(1)

from openva import config
from openva.assistant import Assistant


def _icon_image() -> "Image.Image":
    """The same two-semicircle mark as the Mac menu bar icon, drawn flat (no font/vector dependency here)."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = (32, 32)
    for r, start, color in ((27, 0, (255, 107, 199, 255)), (16, 90, (79, 227, 255, 255))):
        box = [c[0] - r, c[1] - r, c[0] + r, c[1] + r]
        d.arc(box, start, start + 180, fill=color, width=6)
    return img


class SettingsWindow:
    """A small settings dialog: chat model, Smart/Classic, Verbose. Opened from the main window's menu."""

    def __init__(self, parent: tk.Tk):
        from openva import llm as llm_mod
        self.llm_mod = llm_mod
        cfg = config.load()
        self.win = tk.Toplevel(parent)
        self.win.title("OpenVA Settings")
        self.win.geometry("360x220")
        self.win.resizable(False, False)

        frm = ttk.Frame(self.win, padding=14)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Chat model (Ollama)").grid(row=0, column=0, sticky="w", pady=(0, 2))
        try:
            models = llm_mod.ensure_ollama()
        except Exception:
            models = []
        self.model_var = tk.StringVar(value=cfg.get("ollama_model") or (models[0] if models else ""))
        model_box = ttk.Combobox(frm, textvariable=self.model_var, values=models, state="readonly", width=34)
        model_box.grid(row=1, column=0, columnspan=2, sticky="we", pady=(0, 10))
        if not models:
            ttk.Label(frm, text="No pulled models found — is Ollama running?", foreground="#a33").grid(row=2, column=0, columnspan=2, sticky="w")

        self.smart_var = tk.BooleanVar(value=config.answer_mode() == "ai")
        ttk.Checkbutton(frm, text="Smart mode (the AI decides what to do)", variable=self.smart_var).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 2))

        self.verbose_var = tk.BooleanVar(value=bool(cfg.get("verbose")))
        ttk.Checkbutton(frm, text="Verbose (show the steps taken)", variable=self.verbose_var).grid(
            row=4, column=0, columnspan=2, sticky="w")

        btns = ttk.Frame(frm)
        btns.grid(row=5, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(btns, text="Cancel", command=self.win.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Save", command=self._save).pack(side="right")
        frm.columnconfigure(0, weight=1)

    def _save(self):
        config.save({
            "ollama_model": self.model_var.get() or None,
            "answer_mode": "ai" if self.smart_var.get() else "classic",
            "verbose": self.verbose_var.get() or None,
        })
        self.win.destroy()


class MainWindow:
    """The normal window: a scrollback, a typed-request entry, and a mic button for one-shot voice input."""

    def __init__(self, assistant: Assistant):
        self.assistant = assistant
        self.listening = False
        self.root = tk.Tk()
        self.root.title("OpenVA")
        self.root.geometry("560x480")
        self.root.protocol("WM_DELETE_WINDOW", self.hide)     # closing tucks it away, like the Mac app

        menubar = tk.Menu(self.root)
        app_menu = tk.Menu(menubar, tearoff=False)
        app_menu.add_command(label="Settings…", command=self.open_settings)
        app_menu.add_separator()
        app_menu.add_command(label="Hide to tray", command=self.hide)
        app_menu.add_command(label="Quit OpenVA", command=self.quit)
        menubar.add_cascade(label="OpenVA", menu=app_menu)
        self.root.config(menu=menubar)

        header = ttk.Frame(self.root, padding=(10, 8))
        header.pack(fill="x")
        ttk.Label(header, text="OpenVA", font=("Segoe UI", 13, "bold")).pack(side="left")
        self.status = ttk.Label(header, text="", foreground="#888")
        self.status.pack(side="right")

        self.log = scrolledtext.ScrolledText(self.root, state="disabled", wrap="word", font=("Segoe UI", 10))
        self.log.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        self.log.tag_config("you", foreground="#5468ff")
        self.log.tag_config("openva", foreground="#1a1a1a")

        row = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        row.pack(fill="x")
        self.entry = ttk.Entry(row, font=("Segoe UI", 11))
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", self._submit)
        self.mic_btn = ttk.Button(row, text="\U0001F3A4", width=3, command=self._toggle_listen)
        self.mic_btn.pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Send", command=self._submit).pack(side="left", padx=(6, 0))

        self._listener = None    # created lazily: building the speech models takes a moment

    # --- chat ---
    def _append(self, who: str, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", f"{who}: ", "you" if who == "You" else "openva")
        self.log.insert("end", f"{text}\n\n")
        self.log.configure(state="disabled")
        self.log.see("end")

    def _submit(self, _event=None) -> None:
        q = self.entry.get().strip()
        if not q:
            return
        self.entry.delete(0, "end")
        self._append("You", q)
        self.status.configure(text="Thinking…")
        threading.Thread(target=self._respond, args=(q,), daemon=True).start()

    def _respond(self, q: str) -> None:
        reply = self.assistant.respond(q)
        self.root.after(0, lambda: (self._append("OpenVA", reply), self.status.configure(text="")))

    # --- voice (one-shot: press the mic, say one thing, it transcribes and answers) ---
    def _toggle_listen(self) -> None:
        if self.listening:
            return
        self.listening = True
        self.mic_btn.state(["disabled"])
        self.status.configure(text="Listening…")
        threading.Thread(target=self._listen_once, daemon=True).start()

    def _listen_once(self) -> None:
        try:
            if self._listener is None:
                from openva.audio import Listener
                cfg = config.load()
                self._listener = Listener(cfg.get("whisper_model", "base.en"), cfg.get("mic_threshold", 0.015))
            audio = self._listener.record()
            text = self._listener.transcribe(audio).strip()
        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("OpenVA", f"Couldn't listen: {e}"))
            text = ""
        finally:
            self.root.after(0, self._listen_done)
        if text:
            self.root.after(0, lambda: (self.entry.insert(0, text), self._submit()))

    def _listen_done(self) -> None:
        self.listening = False
        self.mic_btn.state(["!disabled"])
        self.status.configure(text="")

    # --- window lifecycle ---
    def open_settings(self) -> None:
        SettingsWindow(self.root)

    def hide(self) -> None:
        self.root.withdraw()

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.entry.focus_set()

    def quit(self) -> None:
        self.root.quit()


def main() -> None:
    assistant = Assistant(lambda text: None)       # speech output (if any) is handled per openva/audio.py
    window = MainWindow(assistant)

    def on_open(_icon=None, _item=None):
        window.root.after(0, window.show)

    def on_quit(icon, _item=None):
        icon.stop()
        window.root.after(0, window.quit)

    icon = pystray.Icon("OpenVA", _icon_image(), "OpenVA", menu=pystray.Menu(
        pystray.MenuItem("Open OpenVA", on_open, default=True),
        pystray.MenuItem("Quit OpenVA", on_quit),
    ))
    threading.Thread(target=icon.run, daemon=True).start()
    window.show()                                  # a window opens right away, like the Mac app
    window.root.mainloop()


if __name__ == "__main__":
    main()
