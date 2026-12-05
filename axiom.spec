# PyInstaller spec for AXIOM (one-folder build: fast start, no extraction at each launch).
# Build: pyinstaller axiom.spec --noconfirm   (or scripts\build.ps1)
from pathlib import Path

ROOT = Path(SPECPATH)

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "assets"), "assets"),
           (str(ROOT / "axiom" / "games" / "clash_royale" / "vision"), "axiom/games/clash_royale/vision"),
           (str(ROOT / "axiom" / "games" / "afk_arena" / "vision"), "axiom/games/afk_arena/vision"),
           (str(ROOT / "axiom" / "games" / "mhw" / "knowledge"), "axiom/games/mhw/knowledge")],
    hiddenimports=["windows_capture", "pynvml"],
    excludes=["tkinter", "matplotlib", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtPdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="AXIOM",
    icon=str(ROOT / "assets" / "logos" / "axiom.ico"),
    console=False,
    version=str(ROOT / "installer" / "version_info.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="AXIOM")
