#!/bin/bash
# Builds OpenVA.app. Usage: ./build_app.sh [--no-venv]
set -euo pipefail
cd "$(dirname "$0")"
APP=OpenVA.app
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

[ -f assets/AppIcon.icns ] || { swiftc -O -parse-as-library tools/make_icon.swift app/Logo.swift -o /tmp/openva_icon && /tmp/openva_icon assets; }
swiftc -O -swift-version 5 app/*.swift -o "$APP/Contents/MacOS/OpenVA"
cp app/Info.plist "$APP/Contents/"
cp assets/AppIcon.icns assets/wordmark-text.png assets/fonts/JetBrainsMono-ExtraBold.ttf "$APP/Contents/Resources/"
cp -R openva "$APP/Contents/Resources/"
find "$APP" -name __pycache__ -prune -exec rm -rf {} +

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
