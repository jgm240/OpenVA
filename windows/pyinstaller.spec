# Builds a standalone OpenVA.exe on Windows (run ON Windows: PyInstaller doesn't cross-compile from macOS/Linux).
#   pip install -r requirements.txt -r windows/requirements.txt pyinstaller
#   pyinstaller windows/pyinstaller.spec
# Output: dist/OpenVA/OpenVA.exe (onedir build: faster startup than --onefile, and faster_whisper/ctranslate2 ship
# a lot of binary data that --onefile would just re-extract to a temp dir on every launch anyway).
import sys
from pathlib import Path

block_cipher = None
root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "windows" / "app.py")],
    pathex=[str(root)],
    datas=[(str(root / "openva" / "knowledge.md"), "openva"), (str(root / "openva" / "system_prompt.txt"), "openva")],
    hiddenimports=["openva.agenda", "openva.agent", "openva.graph", "openva.media", "openva.memory", "openva.notes",
                   "openva.people", "openva.shortcuts", "openva.timers", "openva.utility", "openva.vision",
                   "openva.watch", "openva.web"],   # skill modules are imported by name, not seen by static analysis
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="OpenVA", console=False, cipher=block_cipher)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name="OpenVA")
