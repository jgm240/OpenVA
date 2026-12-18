# Builds a self-contained OpenVA backend for macOS, bundled inside OpenVA.app by build_app.sh.
#
# Why: `python3 -m venv` makes a venv whose `python` is a *symlink* back to whatever interpreter built it. On a
# machine with a full Xcode install, that resolves to Xcode's own bundled Python3.framework — so the symlink is
# broken (and OpenVA silently falls back to the bare system Python, with no numpy/faster-whisper) on any Mac
# without that exact Xcode install, which is most real users' Macs. PyInstaller instead copies the real
# Python3.framework and every compiled dependency into the bundle, so it needs nothing from the build machine.
#
#   pip install -r requirements.txt pyinstaller
#   pyinstaller mac/pyinstaller.spec
# Output: dist/openva-backend/openva-backend (onedir: faster startup than --onefile, and faster_whisper/
# ctranslate2 ship a lot of binary data that --onefile would just re-extract to a temp dir on every launch anyway).
from pathlib import Path

root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "tools" / "run_backend.py")],
    pathex=[str(root)],
    datas=[(str(root / "openva" / "knowledge.md"), "openva"), (str(root / "openva" / "system_prompt.txt"), "openva")],
    hiddenimports=["openva.agenda", "openva.agent", "openva.graph", "openva.media", "openva.memory", "openva.notes",
                   "openva.people", "openva.shortcuts", "openva.timers", "openva.utility", "openva.vision",
                   "openva.watch", "openva.web"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="openva-backend", console=True)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name="openva-backend")
