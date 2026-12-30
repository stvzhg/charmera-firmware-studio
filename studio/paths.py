"""Runtime path resolver supporting both development checkouts and frozen macOS .app bundles."""
from __future__ import annotations

import os
import platform
import sys
from pathlib import Path
from typing import List, Optional


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller frozen bundle."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def bundle_root() -> Path:
    """Root directory containing read-only bundled assets/sources (sys._MEIPASS when frozen)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def data_root() -> Path:
    """Writable directory for builds, uploaded ROMs, extracted assets, and custom profiles."""
    override = os.environ.get("CHARMERA_DATA_DIR", "").strip()
    if override:
        p = Path(override).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return p
    if is_frozen():
        if platform.system() == "Darwin":
            p = Path.home() / "Library" / "Application Support" / "Charmera Firmware Studio"
        else:
            p = Path.home() / ".charmera-firmware-studio"
        p.mkdir(parents=True, exist_ok=True)
        return p
    p = bundle_root() / "build"
    p.mkdir(parents=True, exist_ok=True)
    return p


def web_dist_dir() -> Path:
    return bundle_root() / "web" / "dist"


def firmware_src_dir() -> Path:
    return bundle_root() / "firmware"


def assets_dir() -> Path:
    return bundle_root() / "studio" / "assets"


def profiles_builtin_dir() -> Path:
    return bundle_root() / "studio" / "profiles"


def profiles_custom_dir() -> Path:
    if is_frozen():
        return data_root() / "profiles"
    return bundle_root() / "studio" / "profiles" / "custom"


def stock_paths_file() -> Path:
    """Persistent JSON map of {profile_id: /path/to/verified_stock_rom.bin}."""
    return data_root() / "stock_paths.json"


def builds_index_file() -> Path:
    """Persistent JSON map of {build_id: /path/to/build_dir} for custom output paths."""
    return data_root() / "builds_index.json"


def app_location_dir() -> Path:
    """Directory where the standalone app bundle/binary is located (or build/studio_builds in dev)."""
    if is_frozen():
        exe = Path(sys.executable).resolve()
        # macOS .app bundle: <parent>/<App>.app/Contents/MacOS/<binary>
        if platform.system() == "Darwin":
            for parent in exe.parents:
                if parent.name.endswith(".app"):
                    return parent.parent
        return exe.parent
    return data_root() / "studio_builds"


def default_firmware_output_dir() -> Path:
    """Default folder prompted when compiling firmware (standalone app location)."""
    return app_location_dir()


def stock_firmware_dirs() -> List[Path]:
    """Candidate directories for user-supplied stock firmware dumps (evaluated dynamically)."""
    dirs: List[Path] = []
    env_dir = os.environ.get("CHARMERA_STOCK_DIR", "").strip()
    if env_dir:
        dirs.append(Path(env_dir).expanduser())
    dirs.append(data_root() / "stock-firmware")
    dirs.append(bundle_root() / "stock-firmware")
    dirs.append(Path("/Volumes/agent-space/01_Projects/Hardware/2026-12-CharmeraFirmware/firmware/stock"))
    return dirs


def bundled_toolchain_bin() -> Optional[Path]:
    """Optional bundled arm-none-eabi toolchain bin directory inside a packaged app."""
    cand = bundle_root() / "toolchain" / "bin"
    return cand if cand.is_dir() else None
