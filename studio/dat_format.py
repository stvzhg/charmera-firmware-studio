"""Shared binary schema for STUDIO.DAT and default built-in presets.

Must stay 100% byte-compatible with firmware/mods/studio_dat.h.
"""
from __future__ import annotations

import struct
import zlib
from typing import Any, Dict, List, Optional

STUDIO_DAT_MAGIC = b"STDT"
STUDIO_DAT_VERSION = 1

MAX_FILMS = 48
MAX_PALETTES = 16
MAX_KODAK_FRAMES = 16
MAX_CUSTOM_FRAMES = 16

# Kodak / Pixel procedural frame styles (match firmware/mods/kodak_frame.c)
STYLE_NEG_AMBER = 0
STYLE_NEG_DARK = 1
STYLE_SLIDE = 2
STYLE_BW = 3
STYLE_PIXEL_KODAK = 4
STYLE_PIXEL_HANDHELD = 5

FRAME_STYLE_NAMES = {
    STYLE_NEG_AMBER: "NEG_AMBER",
    STYLE_NEG_DARK: "NEG_DARK",
    STYLE_SLIDE: "SLIDE",
    STYLE_BW: "BW",
    STYLE_PIXEL_KODAK: "PIXEL_KODAK",
    STYLE_PIXEL_HANDHELD: "PIXEL_HANDHELD",
}

# Random number stamp modes (match firmware/mods/kodak_frame.c)
STAMP_NONE = 0
STAMP_RANDOM_ROLL36 = 1
STAMP_RANDOM_RANGE = 2
STAMP_SEQUENTIAL = 3
STAMP_RETRO_DATE = 4

STAMP_MODE_NAMES = {
    STAMP_NONE: "NONE",
    STAMP_RANDOM_ROLL36: "RANDOM_ROLL36",
    STAMP_RANDOM_RANGE: "RANDOM_RANGE",
    STAMP_SEQUENTIAL: "SEQUENTIAL",
    STAMP_RETRO_DATE: "RETRO_DATE",
}

# Bit flags for StudioKodakFrame.flags
FLAG_DX_BARCODE = 1 << 0
FLAG_BATCH_CODE = 1 << 1
FLAG_RETRO_DATE_OVERLAY = 1 << 2
FLAG_HALF_FRAME_A = 1 << 3

# Struct pack strings (little-endian, zero pointers)
HDR_FMT = "<4sHHBBBBBBBBIIHHHH"  # 32 bytes -> verify below
# Actually explicit exact 32 bytes:
# 4s magic, H version, H flags, B film_n, B pal_n, B kf_n, B cf_n,
# B theme_en, B def_stamp, B r0, B r1, I crc32, H bg, H accent, H text, H panel, I r2
HDR_FMT = "<4sHHBBBBBBBBIHHHHI"
HDR_SIZE = struct.calcsize(HDR_FMT)  # 32
assert HDR_SIZE == 32

FILM_FMT = "<12sbbBBbBBBbBBBBBBB"
FILM_SIZE = struct.calcsize(FILM_FMT)  # 28
assert FILM_SIZE == 28

PAL_FMT = "<12sBBBB24s4B"
PAL_SIZE = struct.calcsize(PAL_FMT)  # 44
assert PAL_SIZE == 44

KFRAME_FMT = "<12s20sBBBBHH4s4s"
KFRAME_SIZE = struct.calcsize(KFRAME_FMT)  # 48
assert KFRAME_SIZE == 48

CFRAME_FMT = "<12s12sBBH"
CFRAME_SIZE = struct.calcsize(CFRAME_FMT)  # 28
assert CFRAME_SIZE == 28


def _zpad(text: str, length: int) -> bytes:
    return text.encode("ascii", errors="ignore")[:length].ljust(length, b"\x00")


def default_film_looks() -> List[Dict[str, Any]]:
    """16 built-in Kodak & creative film looks (gain written for base 32)."""
    return [
        {"name": "GOLD 200", "u_off": -10, "v_off": 8, "u_gain": 38, "v_gain": 40, "contrast": 22, "fade": 4, "ev_step": 6, "wb": 1, "sharpness": 2, "grain": 8, "border_type": 1, "border_idx": 0},
        {"name": "PORTRA 400", "u_off": -6, "v_off": 5, "u_gain": 30, "v_gain": 32, "contrast": 10, "fade": 10, "ev_step": 7, "wb": 1, "sharpness": 0, "grain": 6, "border_type": 1, "border_idx": 1},
        {"name": "PORTRA 160", "u_off": -4, "v_off": 3, "u_gain": 28, "v_gain": 29, "contrast": 5, "fade": 12, "ev_step": 7, "wb": 1, "sharpness": 0, "grain": 4, "border_type": 1, "border_idx": 1},
        {"name": "PORTRA 800", "u_off": -8, "v_off": 7, "u_gain": 36, "v_gain": 36, "contrast": 18, "fade": 8, "ev_step": 6, "wb": 0, "sharpness": 2, "grain": 14, "border_type": 1, "border_idx": 0},
        {"name": "EKTAR 100", "u_off": -4, "v_off": 8, "u_gain": 44, "v_gain": 46, "contrast": 35, "fade": 0, "ev_step": 5, "wb": 1, "sharpness": 6, "grain": 4, "border_type": 1, "border_idx": 0},
        {"name": "ULTRAMAX400", "u_off": -6, "v_off": 10, "u_gain": 42, "v_gain": 44, "contrast": 30, "fade": 2, "ev_step": 6, "wb": 2, "sharpness": 4, "grain": 12, "border_type": 1, "border_idx": 0},
        {"name": "COLORPLUS", "u_off": -12, "v_off": 6, "u_gain": 34, "v_gain": 36, "contrast": 14, "fade": 8, "ev_step": 6, "wb": 1, "sharpness": 0, "grain": 10, "border_type": 1, "border_idx": 0},
        {"name": "EKTACHROME", "u_off": 6, "v_off": -2, "u_gain": 40, "v_gain": 38, "contrast": 32, "fade": 0, "ev_step": 5, "wb": 2, "sharpness": 6, "grain": 4, "border_type": 1, "border_idx": 2},
        {"name": "KODACHROME", "u_off": -6, "v_off": 10, "u_gain": 36, "v_gain": 42, "contrast": 40, "fade": 0, "ev_step": 5, "wb": 1, "sharpness": 6, "grain": 4, "border_type": 1, "border_idx": 2},
        {"name": "VISION3 500", "u_off": 8, "v_off": -6, "u_gain": 32, "v_gain": 30, "contrast": 24, "fade": 10, "ev_step": 6, "wb": 3, "sharpness": 2, "grain": 14, "border_type": 1, "border_idx": 1},
        {"name": "TRI-X 400", "u_off": 0, "v_off": 0, "u_gain": 0, "v_gain": 0, "contrast": 45, "fade": 4, "ev_step": 6, "wb": 0, "sharpness": 6, "grain": 16, "border_type": 1, "border_idx": 3},
        {"name": "BW400CN", "u_off": -2, "v_off": 2, "u_gain": 4, "v_gain": 4, "contrast": 18, "fade": 12, "ev_step": 6, "wb": 0, "sharpness": 2, "grain": 8, "border_type": 1, "border_idx": 3},
        {"name": "CORAL 87", "u_off": -12, "v_off": 14, "u_gain": 36, "v_gain": 42, "contrast": 16, "fade": 12, "ev_step": 7, "wb": 2, "sharpness": 0, "grain": 6, "border_type": 1, "border_idx": 4},
        {"name": "HONEY 200", "u_off": -16, "v_off": 10, "u_gain": 34, "v_gain": 38, "contrast": 12, "fade": 10, "ev_step": 7, "wb": 2, "sharpness": -2, "grain": 6, "border_type": 1, "border_idx": 4},
        {"name": "TEAL NOCT", "u_off": 12, "v_off": -10, "u_gain": 38, "v_gain": 32, "contrast": 28, "fade": 6, "ev_step": 6, "wb": 3, "sharpness": 2, "grain": 10, "border_type": 1, "border_idx": 5},
        {"name": "VIOLET DUSK", "u_off": 14, "v_off": 10, "u_gain": 36, "v_gain": 36, "contrast": 20, "fade": 8, "ev_step": 6, "wb": 4, "sharpness": 0, "grain": 8, "border_type": 1, "border_idx": 5},
    ]


def default_pixel_palettes() -> List[Dict[str, Any]]:
    """Clean-room MIT ordered Bayer pixel palettes (2..8 colors, 2x2 Detailed & 4x4 Soft)."""
    return [
        {
            "name": "H1 TEAL-ORG",
            "block_scale": 2,
            "bayer_size": 8,
            "mono_mode": 0,
            "colors": ["#141021", "#0c5c66", "#3d9ca3", "#9ec4c7", "#fdfbe8", "#f4d0c6", "#d88a3a", "#c13d32"],
            "levels": [64, 128, 192, 255],
        },
        {
            "name": "H2 MOSS-PLM",
            "block_scale": 2,
            "bayer_size": 8,
            "mono_mode": 0,
            "colors": ["#361a2a", "#303a4c", "#4b6460", "#8aa488", "#d6d4a0", "#ca9a48", "#b25a2b", "#822030"],
            "levels": [64, 128, 192, 255],
        },
        {
            "name": "H3 PHOSPHOR",
            "block_scale": 2,
            "bayer_size": 8,
            "mono_mode": 1,
            "colors": ["#0d1b06", "#e8fac4"],
            "levels": [128, 255, 255, 255],
        },
        {
            "name": "L1 TEAL-SFT",
            "block_scale": 4,
            "bayer_size": 8,
            "mono_mode": 0,
            "colors": ["#141021", "#0c5c66", "#3d9ca3", "#9ec4c7", "#fdfbe8", "#f4d0c6", "#d88a3a", "#c13d32"],
            "levels": [64, 128, 192, 255],
        },
        {
            "name": "L2 MOSS-SFT",
            "block_scale": 4,
            "bayer_size": 8,
            "mono_mode": 0,
            "colors": ["#361a2a", "#303a4c", "#4b6460", "#8aa488", "#d6d4a0", "#ca9a48", "#b25a2b", "#822030"],
            "levels": [64, 128, 192, 255],
        },
        {
            "name": "L3 PHOS-SFT",
            "block_scale": 4,
            "bayer_size": 8,
            "mono_mode": 1,
            "colors": ["#0d1b06", "#e8fac4"],
            "levels": [128, 255, 255, 255],
        },
        {
            "name": "GB 4-GREEN",
            "block_scale": 4,
            "bayer_size": 4,
            "mono_mode": 0,
            "colors": ["#0f380f", "#306230", "#8bac0f", "#9bbc0f"],
            "levels": [64, 128, 192, 255],
        },
        {
            "name": "AMBER CRT",
            "block_scale": 2,
            "bayer_size": 4,
            "mono_mode": 1,
            "colors": ["#261204", "#ffb020"],
            "levels": [120, 255, 255, 255],
        },
        {
            "name": "RED DARKRM",
            "block_scale": 2,
            "bayer_size": 4,
            "mono_mode": 1,
            "colors": ["#120406", "#e02a32"],
            "levels": [116, 255, 255, 255],
        },
        {
            "name": "1BIT PRINT",
            "block_scale": 2,
            "bayer_size": 8,
            "mono_mode": 1,
            "colors": ["#0a0a0a", "#f5f2ea"],
            "levels": [128, 255, 255, 255],
        },
    ]


def default_kodak_frames() -> List[Dict[str, Any]]:
    """Built-in procedural Kodak film rebates + pixel-art frames with random number stamps."""
    return [
        {
            "name": "KODAK NEG",
            "emulsion": "GOLD 200",
            "style": STYLE_NEG_AMBER,
            "stamp_mode": STAMP_RANDOM_ROLL36,
            "dx_barcode": True,
            "batch_code": True,
            "retro_date_overlay": True,
            "half_frame_a": True,
            "rand_min": 0,
            "rand_max": 36,
            "prefix": "",
            "suffix": "A",
        },
        {
            "name": "LAB SCAN",
            "emulsion": "PORTRA 400",
            "style": STYLE_NEG_DARK,
            "stamp_mode": STAMP_RANDOM_ROLL36,
            "dx_barcode": True,
            "batch_code": True,
            "retro_date_overlay": False,
            "half_frame_a": True,
            "rand_min": 1,
            "rand_max": 36,
            "prefix": "",
            "suffix": "A",
        },
        {
            "name": "SLIDE 100",
            "emulsion": "EKTACHROME 100",
            "style": STYLE_SLIDE,
            "stamp_mode": STAMP_RANDOM_ROLL36,
            "dx_barcode": True,
            "batch_code": False,
            "retro_date_overlay": True,
            "half_frame_a": False,
            "rand_min": 1,
            "rand_max": 36,
            "prefix": "",
            "suffix": "",
        },
        {
            "name": "TRI-X BW",
            "emulsion": "TRI-X 400",
            "style": STYLE_BW,
            "stamp_mode": STAMP_RANDOM_RANGE,
            "dx_barcode": True,
            "batch_code": True,
            "retro_date_overlay": False,
            "half_frame_a": True,
            "rand_min": 0,
            "rand_max": 99,
            "prefix": "TX",
            "suffix": "",
        },
        {
            "name": "PIXEL FILM",
            "emulsion": "CHARMERA 87",
            "style": STYLE_PIXEL_KODAK,
            "stamp_mode": STAMP_RANDOM_ROLL36,
            "dx_barcode": True,
            "batch_code": True,
            "retro_date_overlay": True,
            "half_frame_a": True,
            "rand_min": 0,
            "rand_max": 36,
            "prefix": "",
            "suffix": "A",
        },
        {
            "name": "PIXEL LCD",
            "emulsion": "KODAK 8-BIT",
            "style": STYLE_PIXEL_HANDHELD,
            "stamp_mode": STAMP_RANDOM_RANGE,
            "dx_barcode": False,
            "batch_code": True,
            "retro_date_overlay": True,
            "half_frame_a": False,
            "rand_min": 1,
            "rand_max": 99,
            "prefix": "#",
            "suffix": "",
        },
    ]


def default_stock_frames() -> List[Dict[str, Any]]:
    """The 4 built-in Kodak Charmera GP+ stock frames (border_type=2, border_idx=0..3)."""
    return [
        {"index": 0, "name": "GP STRIP", "stock_name": "STRIP"},
        {"index": 1, "name": "GP DESKTOP", "stock_name": "DESKTOP"},
        {"index": 2, "name": "GP STICKERS", "stock_name": "STICKERS"},
        {"index": 3, "name": "GP 1987", "stock_name": "1987"},
    ]


def hex_to_rgb(hx: str) -> tuple[int, int, int]:
    h = hx.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_565(r: int, g: int, b: int) -> int:
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def pack_studio_dat(
    films: Optional[List[Dict[str, Any]]] = None,
    palettes: Optional[List[Dict[str, Any]]] = None,
    kodak_frames: Optional[List[Dict[str, Any]]] = None,
    custom_frames: Optional[List[Dict[str, Any]]] = None,
    custom_theme: Optional[Dict[str, str]] = None,
    default_stamp_mode: int = STAMP_RANDOM_ROLL36,
) -> bytes:
    """Pack runtime configuration into STUDIO.DAT binary blob."""
    films = (films if films is not None else default_film_looks())[:MAX_FILMS]
    palettes = (palettes if palettes is not None else default_pixel_palettes())[:MAX_PALETTES]
    kodak_frames = (kodak_frames if kodak_frames is not None else default_kodak_frames())[:MAX_KODAK_FRAMES]
    custom_frames = (custom_frames or [])[:MAX_CUSTOM_FRAMES]

    body = bytearray()
    for f in films:
        body += struct.pack(
            FILM_FMT,
            _zpad(str(f.get("name", "FILM")), 12),
            max(-127, min(127, int(f.get("u_off", 0)))),
            max(-127, min(127, int(f.get("v_off", 0)))),
            max(0, min(255, int(f.get("u_gain", 32)))),
            max(0, min(255, int(f.get("v_gain", 32)))),
            max(-100, min(100, int(f.get("contrast", 0)))),
            max(0, min(64, int(f.get("fade", 0)))),
            max(0, min(12, int(f.get("ev_step", 6)))),
            max(0, min(4, int(f.get("wb", 0)))),
            max(-32, min(32, int(f.get("sharpness", 0)))),
            max(0, min(64, int(f.get("grain", 0)))),
            max(0, min(3, int(f.get("border_type", 0)))),
            max(0, min(15, int(f.get("border_idx", 0)))),
            int(f.get("flags", 0)) & 0xFF,
            max(0, min(MAX_PALETTES, int(f.get("pixel_idx", 0)))),
            0, 0,
        )

    for p in palettes:
        cols = p.get("colors", ["#000000", "#ffffff"])[:8]
        rgb_bytes = bytearray(24)
        for idx, c in enumerate(cols):
            r, g, b = hex_to_rgb(c)
            rgb_bytes[idx * 3:idx * 3 + 3] = bytes((r, g, b))
        lv = (p.get("levels") or [64, 128, 192, 255])[:4]
        lv = list(lv) + [255] * (4 - len(lv))
        body += struct.pack(
            PAL_FMT,
            _zpad(str(p.get("name", "PIXEL")), 12),
            max(2, min(8, len(cols))),
            max(1, min(4, int(p.get("block_scale", 2)))),
            8 if int(p.get("bayer_size", 8)) >= 8 else 4,
            1 if int(p.get("mono_mode", 0)) else 0,
            bytes(rgb_bytes),
            *[max(0, min(255, int(x))) for x in lv],
        )

    for kf in kodak_frames:
        flags = 0
        if kf.get("dx_barcode", True):
            flags |= FLAG_DX_BARCODE
        if kf.get("batch_code", True):
            flags |= FLAG_BATCH_CODE
        if kf.get("retro_date_overlay", False):
            flags |= FLAG_RETRO_DATE_OVERLAY
        if kf.get("half_frame_a", True):
            flags |= FLAG_HALF_FRAME_A
        body += struct.pack(
            KFRAME_FMT,
            _zpad(str(kf.get("name", "KODAK")), 12),
            _zpad(str(kf.get("emulsion", "GOLD 200")), 20),
            max(0, min(5, int(kf.get("style", STYLE_NEG_AMBER)))),
            max(0, min(4, int(kf.get("stamp_mode", STAMP_RANDOM_ROLL36)))),
            flags,
            0,
            max(0, min(65535, int(kf.get("rand_min", 0)))),
            max(0, min(65535, int(kf.get("rand_max", 36)))),
            _zpad(str(kf.get("prefix", "")), 4),
            _zpad(str(kf.get("suffix", "")), 4),
        )

    for cf in custom_frames:
        body += struct.pack(
            CFRAME_FMT,
            _zpad(str(cf.get("name", "CUSTOM")), 12),
            _zpad(str(cf.get("filename", "CF00.FRM")), 12),
            max(0, min(4, int(cf.get("stamp_mode", STAMP_NONE)))),
            int(cf.get("flags", 0)) & 0xFF,
            0,
        )

    theme_en = 1 if custom_theme else 0
    bg = rgb_to_565(*hex_to_rgb(custom_theme.get("bg", "#1a1a1f"))) if custom_theme else 0
    accent = rgb_to_565(*hex_to_rgb(custom_theme.get("accent", "#f5b027"))) if custom_theme else 0
    text = rgb_to_565(*hex_to_rgb(custom_theme.get("text", "#f5f5f5"))) if custom_theme else 0
    panel = rgb_to_565(*hex_to_rgb(custom_theme.get("panel", "#2a2a33"))) if custom_theme else 0

    tail = struct.pack("<HHHHI", bg, accent, text, panel, 0) + bytes(body)
    crc = zlib.crc32(tail) & 0xFFFFFFFF
    header = struct.pack(
        HDR_FMT,
        STUDIO_DAT_MAGIC,
        STUDIO_DAT_VERSION,
        0,
        len(films),
        len(palettes),
        len(kodak_frames),
        len(custom_frames),
        theme_en,
        default_stamp_mode,
        0,
        0,
        crc,
        bg,
        accent,
        text,
        panel,
        0,
    )
    return header + bytes(body)
