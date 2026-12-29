"""Hardware profile loader, ROM auto-discovery, and C header generator."""
from __future__ import annotations

import hashlib
import json
import os
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional

from studio.paths import (
    bundle_root,
    profiles_builtin_dir,
    profiles_custom_dir,
    stock_firmware_dirs,
    stock_paths_file,
)

PROFILES_DIR = profiles_builtin_dir()
CUSTOM_PROFILES_DIR = profiles_custom_dir()
REPO_ROOT = bundle_root()

KNOWN_STOCK_FILENAMES = {
    "v006_sp140a": [
        "v006-SP140A/charmera-v006-2025-10-14-clean.bin",
        "charmera-v006-2025-10-14-clean.bin",
    ],
    "v008_sp140a": [
        "v008_test-SP140A/charmera-v008_test-2025-11-19.bin",
        "charmera-v008_test-2025-11-19.bin",
    ],
    "v012_ov9732": [
        "v012-OV9732/charmera-v012-2026-01-12-clean.bin",
        "charmera-v012-2026-01-12-clean.bin",
    ],
}


def load_profiles(include_templates: bool = True) -> Dict[str, Dict[str, Any]]:
    """Load all built-in and custom JSON hardware profiles."""
    profiles: Dict[str, Dict[str, Any]] = {}
    for folder in (profiles_builtin_dir(), profiles_custom_dir()):
        if not folder.exists():
            continue
        for p in sorted(folder.glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            if not include_templates and data.get("status") == "awaiting_dump":
                continue
            profiles[data["id"]] = data
    return profiles


def get_profile(profile_id: str) -> Dict[str, Any]:
    profiles = load_profiles(include_templates=True)
    if profile_id not in profiles:
        raise KeyError(f"Unknown hardware profile: {profile_id!r}")
    return profiles[profile_id]


def save_custom_profile(profile: Dict[str, Any]) -> Path:
    """Persist a user-imported profile (e.g., Millennium II) under writable custom profiles dir."""
    custom_dir = profiles_custom_dir()
    custom_dir.mkdir(parents=True, exist_ok=True)
    safe_id = "".join(c for c in profile["id"] if c.isalnum() or c in ("_", "-"))
    if not safe_id:
        raise ValueError("Invalid profile id")
    profile["id"] = safe_id
    out = custom_dir / f"{safe_id}.json"
    out.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    return out


def load_saved_stock_paths() -> Dict[str, str]:
    """Load persisted per-profile stock ROM paths from stock_paths.json."""
    pf = stock_paths_file()
    if not pf.is_file():
        return {}
    try:
        data = json.loads(pf.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if isinstance(v, str)}
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def register_stock_rom(profile_id: str, rom_path: Path) -> Path:
    """Persist a verified stock ROM path for a profile so it is asked for only once."""
    resolved = rom_path.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"ROM file not found: {resolved}")
    saved = load_saved_stock_paths()
    saved[profile_id] = str(resolved)
    pf = stock_paths_file()
    pf.parent.mkdir(parents=True, exist_ok=True)
    pf.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    return resolved


def find_stock_rom(profile_id: str) -> Optional[Path]:
    """Locate a local stock ROM file for the given profile ID (without distributing firmware)."""
    # 1. Check user-provided path persisted via stock_paths.json first
    saved = load_saved_stock_paths().get(profile_id)
    if saved:
        sp = Path(saved)
        if sp.is_file():
            return sp

    # 2. Fall back to standard stock-firmware search directories
    candidates = KNOWN_STOCK_FILENAMES.get(profile_id, [])
    for rp in stock_firmware_dirs():
        if not rp.exists():
            continue
        for rel in candidates:
            cand = rp / rel
            if cand.is_file():
                return cand
        # Also match custom profiles stored by id
        custom_cand = rp / f"{profile_id}.bin"
        if custom_cand.is_file():
            return custom_cand
    return None


def identify_profile_by_id_word(image: bytes, offset: int = 0x200) -> Optional[Dict[str, Any]]:
    """Identify a flash (offset=0x200) or RAM (offset=0) image by runtime ID word."""
    for prof in load_profiles(include_templates=False).values():
        at = int(prof.get("id_addr", 0))
        word = int(prof.get("id_word", 0))
        if at and len(image) >= at + offset + 4:
            if struct.unpack_from("<I", image, at + offset)[0] == word:
                return prof
    return None


def identify_profile_by_factory_sha1(image: bytes) -> Optional[Dict[str, Any]]:
    """Identify an unmodified factory firmware image by SHA-1 of bytes [0x000000:0x169000]."""
    if len(image) < 0x169000:
        return None
    sha1 = hashlib.sha1(image[:0x169000]).hexdigest()
    for prof in load_profiles(include_templates=False).values():
        if prof.get("sha1_fw") == sha1:
            return prof
    return None


def emit_fw_addrs_header(profile: Dict[str, Any]) -> str:
    """Generate C header fw_addrs.h for compiling firmware/ for one hardware profile."""
    pid = profile["id"]
    lines = [
        f"/* Auto-generated by studio/profiles/registry.py for {pid}. Do not edit manually. */",
        "#ifndef FW_ADDRS_H",
        "#define FW_ADDRS_H",
        f'#define FW_BUILD_NAME "{pid}"',
        f'#define FW_SENSOR_NAME "{profile.get("sensor", "UNKNOWN")}"',
        f"#define FW_ID_ADDR 0x{int(profile['id_addr']):X}u",
        f"#define FW_ID_WORD 0x{int(profile['id_word']):08X}u",
        f"#define FW_GAIN_NORMAL {int(profile['gain_normal'])}",
    ]
    for k, v in sorted(profile["addr"].items()):
        lines.append(f"#define FW_{k} 0x{int(v):X}u")
    for k, v in sorted(profile.get("words", {}).items()):
        lines.append(f"#define FW_WORD_{k} 0x{int(v):08X}u")
    lines.append("#endif")
    return "\n".join(lines) + "\n"
