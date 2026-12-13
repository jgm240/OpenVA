#!/bin/bash
# Builds OpenVA.app. Usage: ./build_app.sh [--no-venv] [--no-ollama]
#   --no-venv    skip creating the Python virtualenv (reuse an existing one)
#   --no-ollama  skip bundling Ollama (OpenVA will look for an Ollama you've installed yourself instead)
set -euo pipefail
cd "$(dirname "$0")"
APP=OpenVA.app
OLLAMA_VERSION=v0.40.22   # bump this to pick up a newer bundled Ollama; MIT-licensed, see its LICENSE once bundled
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

[ -f assets/AppIcon.icns ] || { swiftc -O -parse-as-library tools/make_icon.swift app/Logo.swift -o /tmp/openva_icon && /tmp/openva_icon assets; }
swiftc -O -swift-version 5 app/*.swift -o "$APP/Contents/MacOS/OpenVA"
cp app/Info.plist "$APP/Contents/"
cp assets/AppIcon.icns assets/wordmark-text.png assets/fonts/JetBrainsMono-ExtraBold.ttf "$APP/Contents/Resources/"
cp -R openva "$APP/Contents/Resources/"
find "$APP" -name __pycache__ -prune -exec rm -rf {} +

if [[ "$*" != *"--no-ollama"* ]]; then
  CACHE="$HOME/.cache/openva/ollama-darwin-$OLLAMA_VERSION.tgz"
  mkdir -p "$(dirname "$CACHE")"
  if [ ! -s "$CACHE" ]; then
    echo "Downloading Ollama $OLLAMA_VERSION to bundle (~190 MB, from github.com/ollama/ollama, MIT licensed)…"
    curl -fL -o "$CACHE" "https://github.com/ollama/ollama/releases/download/$OLLAMA_VERSION/ollama-darwin.tgz"
  fi
  mkdir -p "$APP/Contents/Resources/ollama"
  tar -xzf "$CACHE" -C "$APP/Contents/Resources/ollama"
  curl -fsL -o "$APP/Contents/Resources/ollama/LICENSE" "https://raw.githubusercontent.com/ollama/ollama/$OLLAMA_VERSION/LICENSE" || true
  # make sure the binary ends up at the path openva/llm.py and Settings.ollamaBinaryPath() look for, whatever the
  # archive's own internal layout is
  BIN="$APP/Contents/Resources/ollama/bin/ollama"
  if [ ! -x "$BIN" ]; then
    FOUND="$(find "$APP/Contents/Resources/ollama" -type f -name ollama -perm -u+x | head -1)"
    if [ -n "$FOUND" ]; then mkdir -p "$(dirname "$BIN")"; [ "$FOUND" = "$BIN" ] || ln -f "$FOUND" "$BIN"; fi
  fi
  if [ -x "$BIN" ]; then echo "Bundled Ollama $OLLAMA_VERSION ($(du -sh "$APP/Contents/Resources/ollama" | cut -f1))."
  else echo "Warning: couldn't find the ollama binary inside the download; OpenVA will fall back to a system install."; fi
fi

if [ "${1:-}" != "--no-venv" ]; then
  echo "Creating Python environment (downloads ~200 MB)…"
  python3 -m venv "$APP/Contents/Resources/venv"
  "$APP/Contents/Resources/venv/bin/pip" install -q --upgrade pip
  "$APP/Contents/Resources/venv/bin/pip" install -q -r requirements.txt
fi
codesign --force --deep --sign - "$APP"
# make the right-click Services ("Ask OpenVA") show up
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" >/dev/null 2>&1 || true
/System/Library/CoreServices/pbs -update >/dev/null 2>&1 || true
echo "Built $APP — drag it to /Applications, or: open $APP"
