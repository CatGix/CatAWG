# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir specification optimized for Windows 11 Inno Setup installer (instant startup)."""

from pathlib import Path

ROOT = Path(SPECPATH).parent
BIN_DIR = ROOT / "assets" / "bin"
GEO_DIR = ROOT / "assets" / "geodata"
ICON_PATH = ROOT / "assets" / "icons" / "catawg.ico"

datas = []
binaries = []

for bin_name in ("mihomo.exe", "wintun.dll"):
    candidate = BIN_DIR / bin_name
    if candidate.is_file():
        binaries.append((str(candidate), "assets/bin"))

for geo_name in ("geoip.dat", "geosite.dat"):
    candidate = GEO_DIR / geo_name
    if candidate.is_file():
        datas.append((str(candidate), "assets/geodata"))

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        "yaml",
        "websocket",
        "psutil",
        "requests",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "numpy",
        "scipy",
        "PIL",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CatAWG",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch="x86_64",
    icon=str(ICON_PATH) if ICON_PATH.is_file() else None,
    version=str(ROOT / "build" / "version_info.txt"),
    manifest=str(ROOT / "build" / "app.manifest"),
    uac_admin=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CatAWG",
)
