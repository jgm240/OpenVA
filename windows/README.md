# OpenVA for Windows (and Linux) — early, unofficial first cut

This is a first pass at running OpenVA outside macOS, built and reviewed in this repo but **not run on a real Windows
machine** — there wasn't one available when it was written. Treat it as a starting point to try and fix, not a finished port.

## Run

```bash
pip install -r requirements.txt -r windows/requirements.txt
python -m windows.tray
```

A tray icon appears; click it (or its menu) for **Type to OpenVA…**, a plain window to type requests into.

## What works

Anything that doesn't shell out to a macOS-only tool: math, unit/currency conversion, timers (in-process), weather,
web search, charts ("graph …", "plot …"), definitions, jokes, and the AI router/chat path in general — these are
the same `openva/*.py` the Mac app uses.

## What doesn't (yet)

- **Voice in:** no wake word or "listen" button here yet. `faster-whisper` and `sounddevice` are meant to work on
  Windows, but this first cut doesn't start the listener — `openva.audio.Listener` is untouched and untested here.
- **Voice out:** falls back to `pyttsx3` (Windows SAPI5 / Linux espeak) if it's installed; otherwise text-only.
- **Anything that calls `osascript`, `say`, `afplay`, `networksetup` or `pmset`:** Reminders, Notes, Calendar, Mail,
  Messages, FaceTime, mute/volume, Wi-Fi, brightness, dark mode, and the Garmin Instinct watch skills. These answer
  with "that needs a macOS-only tool" instead of crashing (`openva/skills.py`'s `_invoke`), but don't do anything.
- **Spotify/Apple Music control:** untested; `media.py` opens URLs/AppleScript that may not reach a Windows Spotify
  install the same way.
- **No native tray polish:** this is a plain `pystray` icon and a `tkinter` window, not the SwiftUI app's design.

## Extending it

The natural next pieces, roughly in order of value: wire up `openva.audio.Listener` for voice input, add Windows
equivalents for mute/Wi-Fi/brightness (`pycaw`, Windows APIs), and a native system-tray UI (WinUI/WPF) that talks to
the same Python backend over the stdin/stdout JSON protocol `openva/__main__.py --events` already defines for the
Mac app, instead of embedding the backend in-process like `tray.py` does.
