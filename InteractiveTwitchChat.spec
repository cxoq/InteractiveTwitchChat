# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Windows folder build.

    .venv\\Scripts\\pyinstaller.exe --noconfirm InteractiveTwitchChat.spec
    -> dist/InteractiveTwitchChat/InteractiveTwitchChat.exe

The build is deliberately *onedir* (a folder), not *onefile*.  A onefile build
unpacks itself into a temporary folder on every launch, and on locked-down
Windows machines that extraction can fail with "cannot create temp files".
The folder build starts directly from its own directory and needs no temp
space.  Ship the whole folder, not only the .exe.
"""

from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [
    ("studio_ui", "studio_ui"),
    ("overlay_assets", "overlay_assets"),
    ("docs", "docs"),
    ("media/README.md", "media"),
    ("assets", "assets"),
    ("README.md", "."),
    ("DOCUMENTATION.md", "."),
]
binaries = []
hiddenimports = collect_submodules("itc")

# Optional runtime extras: bundle everything they need when they are installed.
# webview/clr/pythonnet have hooks in pyinstaller-hooks-contrib; obsws-python
# does not, so collect it wholesale.
for package in ("webview", "obsws_python"):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    except Exception:  # noqa: BLE001 - package is optional for the build
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    ["studio.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="InteractiveTwitchChat",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon="assets/icon.ico",
    version="assets/version_info.txt",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="InteractiveTwitchChat",
)
