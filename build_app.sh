#!/bin/bash
# Builds OpenVA.app. Usage: ./build_app.sh [--no-venv] [--no-ollama]
#   --no-venv    skip (re)installing the backend's Python build environment (reuse the cached one as-is)
#   --no-ollama  skip bundling Ollama (OpenVA will look for an Ollama you've installed yourself instead)
set -euo pipefail
cd "$(dirname "$0")"
APP=OpenVA.app
OLLAMA_VERSION=v0.40.22   # bump this to pick up a newer bundled Ollama; MIT-licensed, see its LICENSE once bundled
BUILD_VENV="$HOME/.cache/openva/build-venv"   # build-time only: runs PyInstaller, never shipped
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

[ -f assets/AppIcon.icns ] || { swiftc -O -parse-as-library tools/make_icon.swift app/Logo.swift app/FoxMark.swift -o /tmp/openva_icon && /tmp/openva_icon assets; }
swiftc -O -swift-version 5 -target arm64-apple-macosx14.0 app/*.swift -o "$APP/Contents/MacOS/OpenVA"
cp app/Info.plist "$APP/Contents/"
cp assets/AppIcon.icns assets/wordmark-text.png assets/fonts/JetBrainsMono-ExtraBold.ttf "$APP/Contents/Resources/"
mkdir -p "$APP/Contents/Resources/openva"
cp openva/system_prompt.txt openva/knowledge.md "$APP/Contents/Resources/openva/"   # read directly by the Swift UI (Settings)

if [[ "$*" != *"--no-ollama"* ]]; then
  CACHE="$HOME/.cache/openva/ollama-darwin-$OLLAMA_VERSION.tgz"
  mkdir -p "$(dirname "$CACHE")"
  if [ ! -s "$CACHE" ]; then
    echo "Downloading Ollama $OLLAMA_VERSION to bundle (~190 MB, from github.com/ollama/ollama, MIT licensed)…"
    curl -fL -o "$CACHE" "https://github.com/ollama/ollama/releases/download/$OLLAMA_VERSION/ollama-darwin.tgz"
  fi
  mkdir -p "$APP/Contents/Resources/ollama"
  tar -xzf "$CACHE" -C "$APP/Contents/Resources/ollama"   # flat: ollama sits next to its own .dylib/.so files — don't move it alone
  curl -fsL -o "$APP/Contents/Resources/ollama/LICENSE" "https://raw.githubusercontent.com/ollama/ollama/$OLLAMA_VERSION/LICENSE" || true
  chmod +x "$APP/Contents/Resources/ollama/ollama" 2>/dev/null || true
  BIN="$APP/Contents/Resources/ollama/ollama"
  if [ -x "$BIN" ]; then echo "Bundled Ollama $OLLAMA_VERSION ($(du -sh "$APP/Contents/Resources/ollama" | cut -f1))."
  else echo "Warning: couldn't find the ollama binary inside the download; OpenVA will fall back to a system install."; fi
fi

# The backend: frozen with PyInstaller into Contents/Resources/backend, a self-contained executable with its own
# copy of Python and every package (numpy, faster-whisper, …) — not a venv, whose `python` is just a symlink back
# to whatever Python built it (Xcode's bundled one, on a machine with Xcode installed) and breaks on any other Mac.
if [ "${1:-}" != "--no-venv" ]; then
  echo "Preparing the backend build environment (downloads ~200 MB the first time)…"
  python3 -m venv "$BUILD_VENV"
  "$BUILD_VENV/bin/pip" install -q --upgrade pip
  "$BUILD_VENV/bin/pip" install -q -r requirements.txt pyinstaller
fi
rm -rf build/openva-backend dist/openva-backend
"$BUILD_VENV/bin/pyinstaller" --noconfirm --distpath dist --workpath build mac/pyinstaller.spec
rm -rf "$APP/Contents/Resources/backend"
cp -R dist/openva-backend "$APP/Contents/Resources/backend"
find "$APP" -name __pycache__ -prune -exec rm -rf {} +

codesign --force --deep --sign - "$APP"
# make the right-click Services ("Ask OpenVA") show up
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" >/dev/null 2>&1 || true
/System/Library/CoreServices/pbs -update >/dev/null 2>&1 || true
echo "Built $APP — drag it to /Applications, or: open $APP"
