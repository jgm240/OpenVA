# OpenVA for Windows (and Linux) — early, unofficial first cut

This is a first pass at running OpenVA outside macOS, built and reviewed in this repo but **not run on a real Windows
machine** — there wasn't one available when it was written. Treat it as a starting point to try and fix, not a finished port.

## Run

```bash
pip install -r requirements.txt -r windows/requirements.txt
python -m windows.app
```

A window opens right away — like the Mac app, not a tray-only tool. It has a scrollback, a typed-request box, a
mic button for voice, and an **OpenVA** menu with **Settings…** (chat model, Smart/Classic, Verbose). Closing the
window tucks it back to a tray icon instead of quitting (the same idea as the Mac menu bar icon); open it again
from there, or quit from its "Quit OpenVA".

## Packaging a standalone .exe

```powershell
pip install pyinstaller
pyinstaller windows/pyinstaller.spec
```
Run this **on Windows** — PyInstaller doesn't cross-compile. Output: `dist/OpenVA/OpenVA.exe`.

## What works

Anything that doesn't shell out to a macOS-only tool: math, unit/currency conversion, timers (in-process), weather,
web search, charts ("graph …", "plot …"), definitions, jokes, and the AI router/chat path in general — these are
the same `openva/*.py` the Mac app uses. One-shot voice input (press the mic, say one thing) uses the same
`faster-whisper`/`sounddevice` Listener as the Mac app and was import/logic-tested here, but never against a real
microphone on Windows.

## What doesn't (yet)

- **Continuous "Hey OpenVA" wake-word listening:** only the one-shot mic button exists here; nothing listens in
  the background yet.
- **Anything that calls `osascript`, `say`, `afplay`, `networksetup` or `pmset`:** Reminders, Notes, Calendar, Mail,
  Messages, FaceTime, mute/volume, Wi-Fi, brightness, dark mode, and the Garmin Instinct watch skills. These answer
  with "that needs a macOS-only tool" instead of crashing (`openva/skills.py`'s `_invoke`), but don't do anything.
- **Spotify/Apple Music control:** untested; `media.py` opens URLs/AppleScript that may not reach a Windows Spotify
  install the same way.
- **No global hotkey, no Services-menu integration, no notch/menu-bar polish:** this is a plain Tkinter window and
  a `pystray` icon, not the SwiftUI app's design.

## Extending it

The natural next pieces, roughly in order of value: a background wake-word loop (the Mac app's `voice_mode()` in
`openva/__main__.py` is the model to follow, simplified), Windows equivalents for mute/Wi-Fi/brightness (`pycaw`,
Windows APIs), and a native UI (WinUI/WPF) that talks to the same Python backend over the stdin/stdout JSON
protocol `openva/__main__.py --events` already defines for the Mac app, instead of embedding the backend in-process
like `app.py` does.
