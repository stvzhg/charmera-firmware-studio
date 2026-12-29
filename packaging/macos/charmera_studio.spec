# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for standalone macOS Charmera Firmware Studio.app."""
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

REPO_ROOT = Path(SPECPATH).resolve().parent.parent
ICON_PATH = REPO_ROOT / "build" / "macos" / "AppIcon.icns"

datas = [
    (str(REPO_ROOT / "web" / "dist"), "web/dist"),
    (str(REPO_ROOT / "firmware"), "firmware"),
    (str(REPO_ROOT / "studio" / "profiles" / "*.json"), "studio/profiles"),
    (str(REPO_ROOT / "studio" / "assets" / "stock_landscape_1440x1080.jpg"), "studio/assets"),
]
datas += collect_data_files("webview")

binaries = []
binaries += collect_dynamic_libs("unicorn")
binaries += collect_dynamic_libs("capstone")

hiddenimports = [
    "studio.server",
    "studio.cli",
    "studio.paths",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "multipart",
    "python_multipart",
    "unicorn",
    "capstone",
    "webview",
    "webview.platforms.cocoa",
    "objc",
    "Foundation",
    "AppKit",
    "WebKit",
]
hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("unicorn")
hiddenimports += collect_submodules("capstone")

a = Analysis(
    [str(REPO_ROOT / "studio" / "desktop_app.py")],
    pathex=[str(REPO_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tkinter", "matplotlib", "scipy", "numpy"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Charmera Firmware Studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Charmera Firmware Studio",
)

app = BUNDLE(
    coll,
    name="Charmera Firmware Studio.app",
    icon=str(ICON_PATH) if ICON_PATH.is_file() else None,
    bundle_identifier="io.github.stvzhg.charmera-firmware-studio",
    info_plist={
        "CFBundleName": "Charmera Firmware Studio",
        "CFBundleDisplayName": "Charmera Firmware Studio",
        "CFBundleIdentifier": "io.github.stvzhg.charmera-firmware-studio",
        "CFBundleShortVersionString": "0.0.1-alpha",
        "CFBundleVersion": "0.0.1",
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.photography",
    },
)
