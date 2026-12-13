# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for CatAWG standalone Windows 11 executable with UAC manifest."""

from pathlib import Path

ROOT = Path(SPECPATH).parent
BIN_DIR = ROOT / "assets" / "bin"
GEO_DIR = ROOT / "assets" / "geodata"

datas = []
binaries = []

# Automatically bundle mihomo.exe, wintun.dll, geoip.dat, geosite.dat if placed in assets/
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
    a.binaries,
    a.datas,
    [],
    name="CatAWG",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # Keep UPX disabled to reduce Windows Defender false positives
    console=False,
    disable_windowed_traceback=False,
    target_arch="x86_64",
    manifest=str(ROOT / "build" / "app.manifest"),
    uac_admin=True,
)
