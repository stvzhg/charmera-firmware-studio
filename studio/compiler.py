"""ARM7TDMI Firmware Compiler & Safe SD Update Bundler for Charmera Firmware Studio.

Safety invariants enforced here (see AGENTS.md):
- Update images (JH_5408<stamp>_<SUM32>.bin) are ALWAYS exactly 0x169000 bytes
  (never 2 MiB, which wraps the final 64 KiB erase around to 0x010000).
- ARM vector table (0x200..0x240) and sensor init tables are NEVER modified.
- HACK.BIN + .bss MUST fit within 0x10000 (65,536 bytes), padded to exact 65,536 bytes
  with valid crt0 (image_size, rotl1_sum) seal.
- Optional UVC webcam patch verifies original word 0x1A000003 before patching to NOP.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from studio import __version__
from studio.dat_format import (
    MAX_FILMS,
    MAX_KODAK_FRAMES,
    MAX_PALETTES,
    STAMP_RANDOM_ROLL36,
    default_film_looks,
    default_kodak_frames,
    default_pixel_palettes,
    default_stock_frames,
    pack_studio_dat,
)
from studio.fingerprint import fingerprint_firmware_bytes
from studio.paths import bundled_toolchain_bin, data_root, firmware_src_dir
from studio.profiles.registry import (
    REPO_ROOT,
    emit_fw_addrs_header,
    find_stock_rom,
    get_profile,
    identify_profile_by_factory_sha1,
)

FIRMWARE_DIR = firmware_src_dir()
SDK_DIR = FIRMWARE_DIR / "sdk"
MODS_DIR = FIRMWARE_DIR / "mods"

FLASH_SIZE = 0x200000
FIRMWARE_END = 0x169000
HDR = 0x200
MAX_PAYLOAD_SIZE = 0x10000

LOADER_ORIG_PROLOGUE = bytes.fromhex("10402de930d04de2")
UVC_ORIG_BYTES = b"\x03\x00\x00\x1a"
UVC_PATCH_BYTES = b"\x00\x00\xa0\xe1"

JPEG_QUALITY_PRESETS = {
    "stock": (85, 75, 80),
    "high": (92, 85, 90),
    "ultra": (95, 88, 92),
}


@dataclass
class BuildConfig:
    profile_id: str
    stock_rom_path: Optional[str] = None
    out_dir: Optional[str] = None
    version_stamp: Optional[str] = None
    jpeg_quality: str = "high"  # stock | high | ultra
    uvc_webcam: bool = False
    features: Dict[str, bool] = field(default_factory=lambda: {
        "film_looks": True,
        "pixel_fx": True,
        "kodak_frames": True,
        "custom_frames": True,
        "menu_osd": True,
        "themes": True,
        "ux_tweaks": True,
        "restore": True,
    })
    ini_settings: Dict[str, Any] = field(default_factory=lambda: {
        "boot_mode": 1,         # 0=menu, 1=photo, 2=video
        "mute_click": 1,
        "mute_shutter": 0,
        "mute_power": 0,
        "flash": 0,             # 0=auto, 1=on, 2=off
        "burst": 0,
        "pixel": 0,
        "grain": 8,
        "lottery": 0,
        "kodak_frame": 0,
        "stamp_mode": STAMP_RANDOM_ROLL36,
        "theme": 0,
        "border_mode": -1,      # -1=per-film
        "border_idx": 0,
    })
    films: Optional[List[Dict[str, Any]]] = None
    palettes: Optional[List[Dict[str, Any]]] = None
    kodak_frames: Optional[List[Dict[str, Any]]] = None
    standalone_frames: Optional[List[Dict[str, Any]]] = None
    stock_frames: Optional[List[int]] = None
    custom_frames: Optional[List[Dict[str, Any]]] = None
    custom_frame_blobs: Dict[str, bytes] = field(default_factory=dict)  # filename -> .FRM bytes
    custom_theme: Optional[Dict[str, str]] = None


def find_arm_tool(name: str) -> str:
    """Locate arm-none-eabi-<name> in bundled toolchain, PATH, or common Homebrew paths."""
    full = f"arm-none-eabi-{name}"
    bundled = bundled_toolchain_bin()
    if bundled:
        cand = bundled / full
        if cand.is_file():
            return str(cand)
    hit = shutil.which(full)
    if hit:
        return hit
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin"):
        cand = Path(prefix) / full
        if cand.is_file():
            return str(cand)
    raise FileNotFoundError(
        f"Could not find {full}. Install Arm GNU Toolchain (macOS: brew install arm-none-eabi-gcc)."
    )


def sum32(data: bytes) -> int:
    return sum(data) & 0xFFFFFFFF


def make_sd_update_bytes(full_or_fw_image: bytes, stamp: str, stamp_file_off: int) -> tuple[str, bytes]:
    """Produce a safe 0x169000-byte JH_5408<stamp>_<SUM32>.bin package."""
    if len(stamp) != 12 or not stamp.isdigit():
        raise ValueError(f"Version stamp must be 12 decimal digits, got {stamp!r}")
    if len(full_or_fw_image) < FIRMWARE_END:
        raise ValueError(f"Image too short: {len(full_or_fw_image)} < {FIRMWARE_END}")
    fw = bytearray(full_or_fw_image[:FIRMWARE_END])
    # Embed version stamp so the camera updater will not repeat infinitely after reboot
    fw[stamp_file_off:stamp_file_off + 12] = stamp.encode("ascii")
    checksum = sum32(fw)
    filename = f"JH_5408{stamp}_{checksum:08X}.bin"
    return filename, bytes(fw)


def _seal_payload(path: Path) -> tuple[int, int]:
    """Fill crt0 header words 1 (image_size) and 2 (rotl1_sum)."""
    data = bytearray(path.read_bytes())
    if len(data) % 4 != 0:
        data += b"\x00" * (4 - (len(data) % 4))
    if data[4:12] != bytes(8) or (struct.unpack_from("<I", data, 0)[0] >> 24) != 0xEA:
        raise RuntimeError("Compiled payload does not start with crt0 branch + zero seal header")
    total = 0
    for (w,) in struct.iter_unpack("<I", data):
        total = (((total << 1) | (total >> 31)) + w) & 0xFFFFFFFF
    struct.pack_into("<II", data, 4, len(data), total)
    path.write_bytes(data)
    return len(data), total


def _build_ini_text(cfg: BuildConfig, profile: Dict[str, Any]) -> str:
    s = cfg.ini_settings
    lines = [
        f"# Charmera Firmware Studio v{__version__} configuration",
        f"# Target: {profile['id']} ({profile.get('display_name', '')})",
        f"boot_mode = {int(s.get('boot_mode', 1))}     # 0=menu 1=photo 2=video",
        f"mute_click = {int(s.get('mute_click', 1))}",
        f"mute_shutter = {int(s.get('mute_shutter', 0))}",
        f"mute_power = {int(s.get('mute_power', 0))}",
        f"flash = {int(s.get('flash', 0))}          # 0=auto 1=on 2=off",
        f"burst = {int(s.get('burst', 0))}",
        f"pixel = {int(s.get('pixel', 0))}          # 0=off 1..N=palette",
        f"grain = {int(s.get('grain', 8))}          # 0..64",
        f"lottery = {int(s.get('lottery', 0))}        # 0..3",
        f"kodak_frame = {int(s.get('kodak_frame', 0))}",
        f"stamp_mode = {int(s.get('stamp_mode', STAMP_RANDOM_ROLL36))}     # 0=none 1=roll36 2=range 3=seq 4=retro_date",
        f"theme = {int(s.get('theme', 0))}          # 0..12 built-in, 13=custom STUDIO.DAT theme",
        f"border_mode = {int(s.get('border_mode', -1))}    # -1=per-film 0=off 1=kodak 2=stock 3=sd_frm",
        f"border_idx = {int(s.get('border_idx', 0))}",
    ]
    if "stamp_seed" in s and s["stamp_seed"]:
        lines.append(f"stamp_seed = {int(s['stamp_seed'])}")
    return "\n".join(lines) + "\n"


def _resolve_pipeline(cfg: BuildConfig) -> Dict[str, Any]:
    """Pipeline resolver:
    Stage 1: Core firmware features (excluding filter/frame addons).
    Stage 2: Append all selected filter entries (with or without frame) and standalone
             frame entries (without filter) into STUDIO.DAT without combinatorial expansion.
    """
    raw_feats = dict(cfg.features or {})
    core_features = {
        "menu_osd": bool(raw_feats.get("menu_osd", True)),
        "themes": bool(raw_feats.get("themes", True)),
        "ux_tweaks": bool(raw_feats.get("ux_tweaks", True)),
        "pixel_fx": bool(raw_feats.get("pixel_fx", True)),
        "custom_frames": bool(raw_feats.get("custom_frames", True)),
        "restore": bool(raw_feats.get("restore", True)),
    }

    film_flag = bool(raw_feats.get("film_looks", True))
    kodak_flag = bool(raw_feats.get("kodak_frames", True))

    # Source catalogs for Stage 2 addons
    if cfg.films is not None:
        selected_films = [dict(f) for f in cfg.films]
    else:
        selected_films = default_film_looks() if film_flag else []

    source_kframes = [dict(k) for k in (cfg.kodak_frames if cfg.kodak_frames is not None else default_kodak_frames())]
    selected_standalone = [dict(k) for k in cfg.standalone_frames] if cfg.standalone_frames is not None else []

    # Build packed Kodak/Pixel frame table:
    # Include frames referenced by selected filters + all selected standalone frames (plus catalog if kodak_flag & no explicit subset)
    packed_kframes: List[Dict[str, Any]] = []
    kframe_key_to_idx: Dict[tuple[str, int, str], int] = {}

    def _register_kframe(kf: Dict[str, Any]) -> int:
        key = (str(kf.get("name", ""))[:11], int(kf.get("style", 0)), str(kf.get("emulsion", ""))[:19])
        if key in kframe_key_to_idx:
            return kframe_key_to_idx[key]
        if len(packed_kframes) >= MAX_KODAK_FRAMES:
            raise ValueError(f"Selected Kodak/Pixel frames exceed STUDIO.DAT limit ({MAX_KODAK_FRAMES})")
        idx = len(packed_kframes)
        packed_kframes.append(dict(kf))
        kframe_key_to_idx[key] = idx
        return idx

    # Preserve full source_kframes when caller didn't specify standalone_frames and kodak_flag is True
    if cfg.standalone_frames is None and kodak_flag:
        for kf in source_kframes[:MAX_KODAK_FRAMES]:
            _register_kframe(kf)

    # Stage 2A: Append selected filter entries (each configured with or without frame)
    compiled_films: List[Dict[str, Any]] = []
    compiled_entries_meta: List[Dict[str, Any]] = []

    for f in selected_films:
        entry = dict(f)
        btype = int(entry.get("border_type", 0))
        bidx = int(entry.get("border_idx", 0))
        frame_name = ""
        if btype == 1:
            if 0 <= bidx < len(source_kframes):
                mapped = _register_kframe(source_kframes[bidx])
                entry["border_idx"] = mapped
                frame_name = str(packed_kframes[mapped].get("name", ""))[:11]
            elif len(packed_kframes) > 0:
                entry["border_idx"] = bidx % len(packed_kframes)
                frame_name = str(packed_kframes[entry["border_idx"]].get("name", ""))[:11]
            else:
                entry["border_type"] = 0
                entry["border_idx"] = 0
                btype = 0
        compiled_films.append(entry)
        compiled_entries_meta.append({
            "index": len(compiled_films) - 1,
            "name": str(entry.get("name", "CUSTOM"))[:11],
            "kind": "filter",
            "u_off": int(entry.get("u_off", 0)),
            "v_off": int(entry.get("v_off", 0)),
            "u_gain": int(entry.get("u_gain", 32)),
            "v_gain": int(entry.get("v_gain", 32)),
            "border_type": btype,
            "border_idx": int(entry.get("border_idx", 0)),
            "pixel_idx": int(entry.get("pixel_idx", 0)),
            "frame_name": frame_name,
        })

    # Stage 2B: Append selected standalone Kodak/Pixel frame entries (frame without color filter)
    for kf in selected_standalone:
        mapped = _register_kframe(kf)
        fname = str(kf.get("name", "FRAME"))[:11]
        frame_entry = {
            "name": fname,
            "u_off": 0,
            "v_off": 0,
            "u_gain": 32,
            "v_gain": 32,
            "contrast": 0,
            "fade": 0,
            "ev_step": 6,
            "wb": 0,
            "sharpness": 0,
            "grain": 0,
            "border_type": 1,
            "border_idx": mapped,
            "flags": 0,
            "pixel_idx": 0,
        }
        compiled_films.append(frame_entry)
        compiled_entries_meta.append({
            "index": len(compiled_films) - 1,
            "name": fname,
            "kind": "frame",
            "u_off": 0,
            "v_off": 0,
            "u_gain": 32,
            "v_gain": 32,
            "border_type": 1,
            "border_idx": mapped,
            "pixel_idx": 0,
            "frame_name": fname,
        })

    # Stage 2C: Append selected built-in GP+ stock frames (STRIP, DESKTOP, STICKERS, 1987)
    stock_catalog = {s["index"]: s for s in default_stock_frames()}
    selected_stock = [int(i) for i in (cfg.stock_frames or []) if int(i) in stock_catalog]
    for sf_idx in dict.fromkeys(selected_stock):
        sf_info = stock_catalog[sf_idx]
        sf_name = str(sf_info["name"])[:11]
        sf_entry = {
            "name": sf_name,
            "u_off": 0,
            "v_off": 0,
            "u_gain": 32,
            "v_gain": 32,
            "contrast": 0,
            "fade": 0,
            "ev_step": 6,
            "wb": 0,
            "sharpness": 0,
            "grain": 0,
            "border_type": 2,
            "border_idx": sf_idx,
            "flags": 0,
            "pixel_idx": 0,
        }
        compiled_films.append(sf_entry)
        compiled_entries_meta.append({
            "index": len(compiled_films) - 1,
            "name": sf_name,
            "kind": "stock_frame",
            "u_off": 0,
            "v_off": 0,
            "u_gain": 32,
            "v_gain": 32,
            "border_type": 2,
            "border_idx": sf_idx,
            "pixel_idx": 0,
            "frame_name": sf_info["stock_name"],
        })

    # Stage 2D: Pixel palettes — register each selected palette as a selectable camera mode (UP/DOWN)
    if core_features["pixel_fx"]:
        packed_palettes = [dict(p) for p in (cfg.palettes if cfg.palettes is not None else default_pixel_palettes())][:MAX_PALETTES]
    else:
        packed_palettes = []

    for p_idx, pal in enumerate(packed_palettes):
        pname = str(pal.get("name", f"PIXEL {p_idx + 1}"))[:11]
        pal_entry = {
            "name": pname,
            "u_off": 0,
            "v_off": 0,
            "u_gain": 32,
            "v_gain": 32,
            "contrast": 0,
            "fade": 0,
            "ev_step": 6,
            "wb": 0,
            "sharpness": 0,
            "grain": 0,
            "border_type": 0,
            "border_idx": 0,
            "flags": 0,
            "pixel_idx": p_idx + 1,
        }
        compiled_films.append(pal_entry)
        compiled_entries_meta.append({
            "index": len(compiled_films) - 1,
            "name": pname,
            "kind": "palette",
            "u_off": 0,
            "v_off": 0,
            "u_gain": 32,
            "v_gain": 32,
            "border_type": 0,
            "border_idx": 0,
            "pixel_idx": p_idx + 1,
            "frame_name": "",
        })

    if len(compiled_films) > MAX_FILMS:
        raise ValueError(
            f"Total selected filter + frame + palette modes ({len(compiled_films)}) "
            f"exceeds STUDIO.DAT limit ({MAX_FILMS})."
        )

    effective_features = {
        **core_features,
        "custom_frames": core_features["custom_frames"] or len(selected_stock) > 0,
        "film_looks": film_flag or len(compiled_films) > 0,
        "kodak_frames": (kodak_flag and len(packed_kframes) > 0) or len(selected_standalone) > 0 or any(e["border_type"] == 1 for e in compiled_entries_meta),
    }

    return {
        "core_features": core_features,
        "effective_features": effective_features,
        "compiled_films": compiled_films,
        "packed_kframes": packed_kframes,
        "packed_palettes": packed_palettes,
        "compiled_entries_meta": compiled_entries_meta,
        "compiled_kframes_meta": [
            {
                "index": i,
                "name": str(k.get("name", ""))[:11],
                "style": int(k.get("style", 0)),
                "stamp_mode": int(k.get("stamp_mode", STAMP_RANDOM_ROLL36)),
            }
            for i, k in enumerate(packed_kframes)
        ],
        "compiled_palettes_meta": [
            {
                "index": i,
                "name": str(p.get("name", ""))[:11],
                "block_scale": int(p.get("block_scale", 2)),
                "bayer_size": int(p.get("bayer_size", 8)),
            }
            for i, p in enumerate(packed_palettes)
        ],
    }


def compile_build(cfg: BuildConfig) -> Dict[str, Any]:
    """Compile loader firmware, HACK.BIN payload, STUDIO.DAT, and SD card bundle."""
    profile = get_profile(cfg.profile_id)
    if profile.get("status") == "awaiting_dump":
        raise ValueError(
            f"Profile {cfg.profile_id!r} is a template awaiting a camera SPI dump. "
            "Import a dump in the Millennium Profiler first."
        )

    # Resolve stock ROM
    stock_path = Path(cfg.stock_rom_path) if cfg.stock_rom_path else find_stock_rom(cfg.profile_id)
    if not stock_path or not stock_path.is_file():
        raise FileNotFoundError(
            f"Stock ROM for {cfg.profile_id!r} not found. Supply stock_rom_path or set CHARMERA_STOCK_DIR."
        )
    stock_raw = stock_path.read_bytes()
    if len(stock_raw) == FIRMWARE_END:
        stock_full = bytearray(stock_raw + b"\xff" * (FLASH_SIZE - FIRMWARE_END))
    elif len(stock_raw) == FLASH_SIZE:
        stock_full = bytearray(stock_raw)
    else:
        raise ValueError(f"Expected 2 MiB dump or 0x169000 firmware image, got {len(stock_raw)} bytes")

    # Verify unmodified factory identity and cryptographic fingerprint against target profile
    base_fp = fingerprint_firmware_bytes(
        stock_raw,
        filename=stock_path.name,
        target_profile_id=cfg.profile_id,
    )
    matched = identify_profile_by_factory_sha1(bytes(stock_full))
    if not base_fp["safe_as_build_base"]:
        raise ValueError(
            f"Base firmware rejected ({base_fp['status']}): {base_fp['verdict_title']}. "
            "Supply a clean, unmodified stock firmware image."
        )
    if profile.get("sha1_fw") and hashlib.sha1(stock_full[:FIRMWARE_END]).hexdigest() != profile["sha1_fw"]:
        raise ValueError(
            f"Stock ROM SHA-1 mismatch for profile {cfg.profile_id!r} "
            f"(matched={matched['id'] if matched else 'unknown'}). Refusing to patch wrong firmware!"
        )

    loader_ram = int(profile["loader_ram"])
    loader_end = int(profile["loader_end_ram"])
    stamp_off = int(profile["stamp_file_off"])
    loader_file_off = loader_ram + HDR
    loader_room = loader_end - loader_ram

    if bytes(stock_full[loader_file_off:loader_file_off + len(LOADER_ORIG_PROLOGUE)]) != LOADER_ORIG_PROLOGUE:
        raise ValueError(
            f"Unexpected prologue at LOADER 0x{loader_ram:X} (file 0x{loader_file_off:X}) for {cfg.profile_id!r}"
        )

    # Prepare output directory
    stamp = cfg.version_stamp or datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
    if stamp == "202505201029":
        raise ValueError("Install version stamp must differ from factory stamp 202505201029!")
    out_dir = Path(cfg.out_dir) if cfg.out_dir else (data_root() / f"{cfg.profile_id}_{stamp}")
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_out = out_dir / "FRAMES"

    # Resolve 2-stage pipeline: Stage 1 (core features) -> Stage 2 (append filter & frame addons)
    pipe = _resolve_pipeline(cfg)
    eff_feats = pipe["effective_features"]

    # Build loader-patched firmware image (leaving stock_raw pristine for restore file)
    patched_full = bytearray(stock_full)

    # 1. JPEG quality patch
    q_preset = JPEG_QUALITY_PRESETS.get(cfg.jpeg_quality, JPEG_QUALITY_PRESETS["high"])
    q_offs = profile.get("quality_file_offs", [])
    if len(q_offs) == 3:
        for off, stock_v, new_v in zip(q_offs, (85, 75, 80), q_preset):
            if patched_full[off] == stock_v:
                patched_full[off] = new_v

    # 2. Optional UVC webcam patch (1 instruction: BNE -> NOP)
    uvc_applied = False
    if cfg.uvc_webcam:
        uvc_off = int(profile.get("uvc_patch_file_off", 0))
        if uvc_off and bytes(patched_full[uvc_off:uvc_off + 4]) == UVC_ORIG_BYTES:
            patched_full[uvc_off:uvc_off + 4] = UVC_PATCH_BYTES
            uvc_applied = True
        else:
            raise ValueError(f"UVC patch site mismatch at 0x{uvc_off:X} for {cfg.profile_id!r}")

    # 3. Assemble loader.S into exact LOADER..LOADER_END slot
    addr = profile["addr"]
    loader_syms = {
        "fw_open": int(addr["OPEN"]),
        "fw_read": int(addr["READ"]),
        "fw_close": int(addr["CLOSE"]),
        "fw_malloc": int(addr["MALLOC"]),
        "fw_free": int(addr["FREE"]),
    }

    with tempfile.TemporaryDirectory() as tmp:
        tmp_p = Path(tmp)
        l_obj = tmp_p / "loader.o"
        l_elf = tmp_p / "loader.elf"
        l_bin = tmp_p / "loader.bin"
        subprocess.run([find_arm_tool("as"), "-mcpu=arm7tdmi", "-o", str(l_obj), str(FIRMWARE_DIR / "loader.S")], check=True)
        defs = [f"--defsym={k}=0x{v:x}" for k, v in loader_syms.items()]
        subprocess.run([find_arm_tool("ld"), "-e", "loader", f"-Ttext=0x{loader_ram:x}", "--no-warn-mismatch", *defs, "-o", str(l_elf), str(l_obj)], check=True)
        subprocess.run([find_arm_tool("objcopy"), "-O", "binary", "-j", ".text", str(l_elf), str(l_bin)], check=True)
        loader_bytes = l_bin.read_bytes()

        if len(loader_bytes) > loader_room:
            raise RuntimeError(f"loader.S compiled to {len(loader_bytes)} B, exceeds slot ({loader_room} B)")
        patched_full[loader_file_off:loader_file_off + loader_room] = loader_bytes + b"\x00" * (loader_room - len(loader_bytes))

        # 4. Compile HACK.BIN payload with feature flags (Stage 1 core + Stage 2 addon engines)
        (tmp_p / "fw_addrs.h").write_text(emit_fw_addrs_header(profile), encoding="utf-8")
        feat_flags = [
            f"-DFEAT_FILM_LOOKS={1 if eff_feats['film_looks'] else 0}",
            f"-DFEAT_PIXEL_FX={1 if eff_feats['pixel_fx'] else 0}",
            f"-DFEAT_KODAK_FRAMES={1 if eff_feats['kodak_frames'] else 0}",
            f"-DFEAT_CUSTOM_FRAMES={1 if eff_feats['custom_frames'] else 0}",
            f"-DFEAT_MENU_OSD={1 if eff_feats['menu_osd'] else 0}",
            f"-DFEAT_THEMES={1 if eff_feats['themes'] else 0}",
            f"-DFEAT_UX_TWEAKS={1 if eff_feats['ux_tweaks'] else 0}",
            f"-DFEAT_RESTORE={1 if eff_feats['restore'] else 0}",
            f'-DSTUDIO_VERSION="{__version__}"',
        ]
        cflags = [
            "-mcpu=arm7tdmi", "-marm", "-Os", "-fPIE", "-ffreestanding", "-fno-builtin",
            "-fno-tree-loop-distribute-patterns", "-ffunction-sections", "-fdata-sections",
            "-Wall", "-Wextra", "-Wno-unused-function", "-Wno-unused-const-variable", "-Wno-unused-variable",
            "-I", str(SDK_DIR), "-I", str(MODS_DIR), "-I", str(tmp_p),
            *feat_flags,
        ]
        mod_sources = sorted(str(p) for p in MODS_DIR.glob("*.c"))
        export_syms: List[str] = []
        if eff_feats["film_looks"]:
            export_syms.extend(["film_count", "film_name_at", "film_select_mode", "film_current_mode", "film_current_name"])
        if eff_feats["menu_osd"]:
            export_syms.append("menu_osd_is_open")
        if eff_feats["kodak_frames"]:
            export_syms.extend([
                "kodak_frame_count", "kodak_frame_name", "kodak_frame_index", "kodak_frame_set_index",
                "kodak_stamp_set_mode", "kodak_last_number", "kodak_last_batch", "kodak_last_label", "kodak_seed_set",
            ])
        if eff_feats["pixel_fx"]:
            export_syms.extend(["pixel_count", "pixel_mode", "pixel_set_mode", "pixel_name"])
        if eff_feats["themes"]:
            export_syms.extend(["themes_get", "themes_set", "themes_name"])
        if eff_feats["ux_tweaks"]:
            export_syms.extend(["ux_keys_receive", "ux_burst_get"])
        if eff_feats["custom_frames"]:
            export_syms.extend(["stock_frame_name", "sd_frame_count"])
        undef_flags = [f"-Wl,-u,{s}" for s in export_syms]
        p_elf = tmp_p / "payload.elf"
        hack_bin = out_dir / "HACK.BIN"
        subprocess.run([
            find_arm_tool("gcc"), *cflags, "-nostdlib",
            "-Wl,--gc-sections", "-Wl,--no-warn-mismatch", *undef_flags,
            "-T", str(SDK_DIR / "payload.ld"),
            "-o", str(p_elf),
            str(SDK_DIR / "crt0.S"), str(SDK_DIR / "lib.c"), *mod_sources, "-lgcc",
        ], check=True)
        subprocess.run([find_arm_tool("objcopy"), "-O", "binary", "-R", ".bss", str(p_elf), str(hack_bin)], check=True)
        nm_out = subprocess.run([find_arm_tool("nm"), str(p_elf)], check=True, capture_output=True, text=True).stdout
        (out_dir / "HACK.map").write_text(nm_out, encoding="utf-8")

    # Parse __bss_end & seal payload
    bss_end = 0
    for line in nm_out.splitlines():
        if line.endswith(" __bss_end"):
            bss_end = int(line.split()[0], 16)
            break
    sealed_size, rotl_sum = _seal_payload(hack_bin)
    if bss_end > MAX_PAYLOAD_SIZE or sealed_size > MAX_PAYLOAD_SIZE:
        raise RuntimeError(f"Payload exceeds 64 KiB budget: image={sealed_size} B, bss_end={bss_end} B")
    # Pad HACK.BIN to exact 65,536 bytes for safe in-place card updates
    raw_hack = hack_bin.read_bytes()
    hack_bin.write_bytes(raw_hack + bytes(MAX_PAYLOAD_SIZE - len(raw_hack)))

    # 5. Write safe 0x169000-byte install & restore images (full 2 MiB loader kept internally for emulator)
    install_name, install_bytes = make_sd_update_bytes(bytes(patched_full), stamp, stamp_off)
    restore_name, restore_bytes = make_sd_update_bytes(bytes(stock_full), "202505201029", stamp_off)
    (out_dir / install_name).write_bytes(install_bytes)
    (out_dir / restore_name).write_bytes(restore_bytes)
    (out_dir / "loader_full_2mb.internal.bin").write_bytes(bytes(patched_full))

    # 6. Pack STUDIO.DAT (Stage 2 appended filters, frames & palettes), STUDIO.INI, and custom FRAMES/*.FRM
    studio_dat = pack_studio_dat(
        films=pipe["compiled_films"],
        palettes=pipe["packed_palettes"],
        kodak_frames=pipe["packed_kframes"],
        custom_frames=cfg.custom_frames,
        custom_theme=cfg.custom_theme,
        default_stamp_mode=int(cfg.ini_settings.get("stamp_mode", STAMP_RANDOM_ROLL36)),
    )
    (out_dir / "STUDIO.DAT").write_bytes(studio_dat)
    ini_text = _build_ini_text(cfg, profile)
    (out_dir / "STUDIO.INI").write_text(ini_text, encoding="utf-8")

    if cfg.custom_frame_blobs:
        frames_out.mkdir(parents=True, exist_ok=True)
        for fname, blob in cfg.custom_frame_blobs.items():
            (frames_out / fname).write_bytes(blob)

    # 7. Write SD bundle zip (excludes internal 2 MiB emulator file and restore file stays clearly named)
    bundle_zip = out_dir / f"sd_bundle_{cfg.profile_id}.zip"
    with zipfile.ZipFile(bundle_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(out_dir / install_name, arcname=install_name)
        zf.write(hack_bin, arcname="HACK.BIN")
        zf.write(out_dir / "STUDIO.DAT", arcname="STUDIO.DAT")
        zf.write(out_dir / "STUDIO.INI", arcname="STUDIO.INI")
        if frames_out.exists():
            for fp in sorted(frames_out.iterdir()):
                if fp.is_file():
                    zf.write(fp, arcname=f"FRAMES/{fp.name}")

    # 8. Checksums & Manifest
    files_meta = {}
    sha_lines = []
    for fn in (install_name, restore_name, "HACK.BIN", "STUDIO.DAT", "STUDIO.INI", bundle_zip.name):
        p = out_dir / fn
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        files_meta[fn] = {"bytes": p.stat().st_size, "sha256": h}
        sha_lines.append(f"{h}  {fn}")
    (out_dir / "SHA256SUMS").write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    manifest = {
        "studio_version": __version__,
        "profile_id": cfg.profile_id,
        "sensor": profile.get("sensor"),
        "camera_family": profile.get("camera_family"),
        "built_at": datetime.now(timezone.utc).isoformat(),
        "version_stamp": stamp,
        "output_dir": str(out_dir.resolve()),
        "install_file": install_name,
        "restore_file": restore_name,
        "bundle_zip": bundle_zip.name,
        "loader_bytes": len(loader_bytes),
        "loader_slot_bytes": loader_room,
        "payload_image_bytes": sealed_size,
        "payload_bss_end": bss_end,
        "payload_budget_bytes": MAX_PAYLOAD_SIZE,
        "payload_rotl_sum": f"0x{rotl_sum:08X}",
        "jpeg_quality": cfg.jpeg_quality,
        "uvc_webcam": uvc_applied,
        "features": eff_feats,
        "pipeline": {
            "core_features": pipe["core_features"],
            "compiled_entries": pipe["compiled_entries_meta"],
            "compiled_kodak_frames": pipe["compiled_kframes_meta"],
            "compiled_palettes": pipe["compiled_palettes_meta"],
        },
        "base_firmware_fingerprint": {
            "filename": stock_path.name,
            "status": base_fp["status"],
            "detected_profile_id": base_fp["detected_profile_id"],
            "detected_sensor": base_fp["detected_sensor"],
            "sha256_full": base_fp["hashes"]["sha256_full"],
            "sha1_fw": base_fp["hashes"]["sha1_fw"],
            "sha256_fw": base_fp["hashes"]["sha256_fw"],
            "fw_sum32": base_fp["hashes"]["fw_sum32"],
        },
        "files": files_meta,
    }
    (out_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest
