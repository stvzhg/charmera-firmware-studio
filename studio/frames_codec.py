"""Image & Frame codecs for Charmera Firmware Studio.

Implements:
- BT.601 integer PNG/RGBA <-> GP420 (800x600 3-strip or arbitrary even WxH)
- Z_FIXED fixed-Huffman GPZP encoder with luma=140 transparency key guard
  (camera inflater lacks dynamic-Huffman support)
- 112x80 RGB565 PV00n preview thumbnail encoder (0x8C71 key)
- Custom SD card .FRM container packer & unpacker (with stamp anchor metadata)
- Fast Python preview renderer for film looks, Bayer pixelizer, Kodak film frames,
  and pixel-art frames with live random number stamping
"""
from __future__ import annotations

import io
import random
import struct
import zlib
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

from studio.dat_format import (
    STAMP_NONE,
    STAMP_RANDOM_RANGE,
    STAMP_RANDOM_ROLL36,
    STAMP_RETRO_DATE,
    STAMP_SEQUENTIAL,
    STYLE_BW,
    STYLE_NEG_AMBER,
    STYLE_NEG_DARK,
    STYLE_PIXEL_HANDHELD,
    STYLE_PIXEL_KODAK,
    STYLE_SLIDE,
    hex_to_rgb,
)

KEY_LUMA = 140
KEY_RGB565 = 0x8C71
ALPHA_OPAQUE = 128

FRM_MAGIC = b"CFRM"
FRM_VERSION = 1
FRM_HDR_FMT = "<4sHH12sBBHHH4s4sHH"
FRM_HDR_SIZE = struct.calcsize(FRM_HDR_FMT)  # 40 bytes exact

# Exact BT.601 fixed-point coefficients
_YR, _YG, _YB = 19595, 38470, 7471
_UR, _UG, _UB = -11059, -21709, 32768
_VR, _VG, _VB = 32768, -27439, -5329
_RV, _GU, _GV, _BU = 91881, -22554, -46802, 116131

_BAYER_4 = [
    [0, 8, 2, 10],
    [12, 4, 14, 6],
    [3, 11, 1, 9],
    [15, 7, 13, 5],
]
_BAYER_8 = [
    [0, 32, 8, 40, 2, 34, 10, 42],
    [48, 16, 56, 24, 50, 18, 58, 26],
    [12, 44, 4, 36, 14, 46, 6, 38],
    [60, 28, 52, 20, 62, 30, 54, 22],
    [3, 35, 11, 43, 1, 33, 9, 41],
    [51, 19, 59, 27, 49, 17, 57, 25],
    [15, 47, 7, 39, 13, 45, 5, 37],
    [63, 31, 55, 23, 61, 29, 53, 21],
]


def _clamp8(v: int) -> int:
    return 0 if v < 0 else (255 if v > 255 else v)


def rgba_image_to_gp420(img: Image.Image, width: int = 800, height: int = 600) -> Tuple[bytes, int]:
    """Convert RGBA image to GP420 with luma=140 transparency key and opaque-pair guard.

    Returns (gp420_bytes, nudged_pair_count).
    """
    rgba = img.convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
    px = rgba.tobytes()
    out = bytearray(3 * width * (height // 2))
    nudged = 0

    for y in range(0, height, 2):
        trip = 3 * width * (y >> 1)
        ye_off = trip
        uv_off = trip + width
        yo_off = trip + 2 * width
        row0 = y * width * 4
        row1 = (y + 1) * width * 4

        for x in range(0, width, 2):
            i00 = row0 + x * 4
            i01 = i00 + 4
            i10 = row1 + x * 4
            i11 = i10 + 4

            def rgb_to_y(i: int) -> int:
                return (_YR * px[i] + _YG * px[i + 1] + _YB * px[i + 2] + 32768) >> 16

            # Even row pair
            t00 = px[i00 + 3] < ALPHA_OPAQUE
            t01 = px[i01 + 3] < ALPHA_OPAQUE
            if t00 and t01:
                y00 = y01 = KEY_LUMA
            else:
                y00 = rgb_to_y(i00) if not t00 else KEY_LUMA
                y01 = rgb_to_y(i01) if not t01 else KEY_LUMA
                if y00 == KEY_LUMA and y01 == KEY_LUMA:
                    y01 = KEY_LUMA + 1
                    nudged += 1

            # Odd row pair
            t10 = px[i10 + 3] < ALPHA_OPAQUE
            t11 = px[i11 + 3] < ALPHA_OPAQUE
            if t10 and t11:
                y10 = y11 = KEY_LUMA
            else:
                y10 = rgb_to_y(i10) if not t10 else KEY_LUMA
                y11 = rgb_to_y(i11) if not t11 else KEY_LUMA
                if y10 == KEY_LUMA and y11 == KEY_LUMA:
                    y11 = KEY_LUMA + 1
                    nudged += 1

            # Shared U, V averaged across opaque pixels in the 2x2 block
            rs = gs = bs = cnt = 0
            for idx, transp in ((i00, t00), (i01, t01), (i10, t10), (i11, t11)):
                if not transp:
                    rs += px[idx]
                    gs += px[idx + 1]
                    bs += px[idx + 2]
                    cnt += 1
            if cnt:
                ar, ag, ab = rs // cnt, gs // cnt, bs // cnt
                u = _clamp8(((_UR * ar + _UG * ag + _UB * ab + 32768) >> 16) + 128)
                v = _clamp8(((_VR * ar + _VG * ag + _VB * ab + 32768) >> 16) + 128)
            else:
                u = v = 128

            out[ye_off + x] = y00
            out[ye_off + x + 1] = y01
            out[yo_off + x] = y10
            out[yo_off + x + 1] = y11
            out[uv_off + x] = u
            out[uv_off + x + 1] = v

    return bytes(out), nudged


def gp420_to_rgba_image(data: bytes, width: int = 800, height: int = 600, key_luma: Optional[int] = KEY_LUMA) -> Image.Image:
    """Decode GP420 bytes (3*W bytes per 2-row block) back to an RGBA PIL Image."""
    out = bytearray(width * height * 4)
    for y in range(0, height, 2):
        trip = 3 * width * (y >> 1)
        row0 = y * width * 4
        row1 = (y + 1) * width * 4
        for x in range(0, width, 2):
            y00 = data[trip + x]
            y01 = data[trip + x + 1]
            u = data[trip + width + x] - 128
            v = data[trip + width + x + 1] - 128
            y10 = data[trip + 2 * width + x]
            y11 = data[trip + 2 * width + x + 1]

            rv = (_RV * v + 32768) >> 16
            guv = (_GU * u + _GV * v + 32768) >> 16
            bu = (_BU * u + 32768) >> 16

            def write_px(base: int, yy: int, transparent: bool) -> None:
                if transparent:
                    out[base:base + 4] = b"\x00\x00\x00\x00"
                else:
                    out[base] = _clamp8(yy + rv)
                    out[base + 1] = _clamp8(yy + guv)
                    out[base + 2] = _clamp8(yy + bu)
                    out[base + 3] = 255

            t_even = key_luma is not None and y00 == key_luma and y01 == key_luma
            t_odd = key_luma is not None and y10 == key_luma and y11 == key_luma
            write_px(row0 + x * 4, y00, t_even)
            write_px(row0 + (x + 1) * 4, y01, t_even)
            write_px(row1 + x * 4, y10, t_odd)
            write_px(row1 + (x + 1) * 4, y11, t_odd)

    return Image.frombytes("RGBA", (width, height), bytes(out))


def make_pv_thumbnail_rgb565(img: Image.Image, width: int = 112, height: int = 80) -> bytes:
    """Encode an RGBA frame image to 112x80 little-endian RGB565 with 0x8C71 key."""
    rgba = img.convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
    px = rgba.tobytes()
    out = bytearray(width * height * 2)
    for i in range(width * height):
        r, g, b, a = px[i * 4:i * 4 + 4]
        if a < ALPHA_OPAQUE:
            val = KEY_RGB565
        else:
            val = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
            if val == KEY_RGB565:
                val ^= 1  # prevent accidental transparency hole
        struct.pack_into("<H", out, i * 2, val)
    return bytes(out)


def _verify_fixed_huffman_only(raw_deflate: bytes) -> bool:
    """Walk DEFLATE block headers to ensure ONLY BTYPE=01 (fixed Huffman) blocks appear."""
    bitpos = 0
    total_bits = len(raw_deflate) * 8
    while bitpos + 3 <= total_bits:
        byte_idx = bitpos >> 3
        bit_off = bitpos & 7
        val = raw_deflate[byte_idx] >> bit_off
        if bit_off > 5 and byte_idx + 1 < len(raw_deflate):
            val |= raw_deflate[byte_idx + 1] << (8 - bit_off)
        bfinal = val & 1
        btype = (val >> 1) & 3
        if btype != 1:
            return False
        if bfinal:
            return True
        # For a multi-block Z_FIXED stream we trust single-block or verified inflate.
        # Stop verifying header beyond first block if not final.
        return False
    return False


def encode_gpzp(payload: bytes) -> bytes:
    """Encode payload bytes into a camera-compatible GPZP container (Z_FIXED only).

    Verifies single-block fixed-Huffman DEFLATE and appends LE CRC-32 + length trailer.
    """
    comp = zlib.compressobj(level=9, method=zlib.DEFLATED, wbits=-15, memLevel=8, strategy=zlib.Z_FIXED)
    raw = comp.compress(payload) + comp.flush()
    if not _verify_fixed_huffman_only(raw):
        # Try level 1 Z_FIXED which often emits a single fixed block on high-entropy strips
        comp2 = zlib.compressobj(level=1, method=zlib.DEFLATED, wbits=-15, memLevel=8, strategy=zlib.Z_FIXED)
        raw2 = comp2.compress(payload) + comp2.flush()
        if not _verify_fixed_huffman_only(raw2):
            raise ValueError("DEFLATE stream used non-fixed-Huffman block (camera inflater requires Z_FIXED only).")
        raw = raw2
    # Round-trip verify
    check = zlib.decompressobj(-15).decompress(raw)
    if check != payload:
        raise ValueError("GPZP round-trip inflate mismatch!")
    crc = zlib.crc32(payload) & 0xFFFFFFFF
    return b"GPZP" + raw + struct.pack("<II", crc, len(payload))


def pack_custom_frm(
    img: Image.Image,
    name: str,
    stamp_mode: int = STAMP_NONE,
    stamp_x: int = 44,
    stamp_y: int = 540,
    stamp_scale: int = 4,
    prefix: str = "",
    suffix: str = "A",
) -> Tuple[bytes, Dict[str, Any]]:
    """Pack a transparent PNG frame into a custom SD card .FRM file (800x600 GP420 + 112x80 RGB565 PV)."""
    gp420, nudged = rgba_image_to_gp420(img, 800, 600)
    pv = make_pv_thumbnail_rgb565(img, 112, 80)
    nm = name.encode("ascii", errors="ignore")[:12].ljust(12, b"\x00")
    pf = prefix.encode("ascii", errors="ignore")[:4].ljust(4, b"\x00")
    sf = suffix.encode("ascii", errors="ignore")[:4].ljust(4, b"\x00")
    # Header: 40 bytes exact
    header = struct.pack(
        FRM_HDR_FMT,
        FRM_MAGIC,
        FRM_VERSION,
        0,
        nm,
        stamp_mode & 0xFF,
        stamp_scale & 0xFF,
        stamp_x & 0xFFFF,
        stamp_y & 0xFFFF,
        0,
        pf,
        sf,
        0,
        0,
    )
    assert len(header) == 40
    data = header + pv + gp420
    return data, {
        "name": name,
        "bytes": len(data),
        "nudged_pairs": nudged,
        "stamp_mode": stamp_mode,
        "stamp_x": stamp_x,
        "stamp_y": stamp_y,
    }


def unpack_custom_frm(data: bytes) -> Dict[str, Any]:
    """Unpack a .FRM file back to metadata, PV RGB565 bytes, and GP420 bytes."""
    if len(data) < 40 or data[:4] != FRM_MAGIC:
        raise ValueError("Invalid .FRM file magic")
    magic, ver, flags, nm, stamp_mode, sc, sx, sy, _r0, pf, sf, _r1, _r2 = struct.unpack_from(
        FRM_HDR_FMT, data, 0
    )
    pv_start = FRM_HDR_SIZE
    pv_len = 112 * 80 * 2
    gp_start = pv_start + pv_len
    return {
        "version": ver,
        "name": nm.split(b"\x00", 1)[0].decode("ascii"),
        "stamp_mode": stamp_mode,
        "stamp_x": sx,
        "stamp_y": sy,
        "stamp_scale": sc,
        "prefix": pf.split(b"\x00", 1)[0].decode("ascii"),
        "suffix": sf.split(b"\x00", 1)[0].decode("ascii"),
        "pv_rgb565": data[pv_start:gp_start],
        "gp420": data[gp_start:],
    }


# ---------------------------------------------------------------------------
# Fast Python preview renderer (instant GUI preview before full Unicorn run)
# ---------------------------------------------------------------------------

def render_pixel_fx_preview(img: Image.Image, palette: Dict[str, Any]) -> Image.Image:
    """Apply ordered Bayer + redmean RGB555-style quantization to a PIL RGB image."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    scale = max(1, min(8, int(palette.get("block_scale", 2))))
    bayer = _BAYER_8 if int(palette.get("bayer_size", 8)) >= 8 else _BAYER_4
    bdim = len(bayer)
    bmax = bdim * bdim
    mono = int(palette.get("mono_mode", 0))
    cols = [hex_to_rgb(c) for c in palette.get("colors", ["#000000", "#ffffff"])[:8]]
    src = rgb.load()
    dst_img = Image.new("RGB", (w, h))
    dst = dst_img.load()

    def nearest_color(r: int, g: int, b: int) -> Tuple[int, int, int]:
        best = cols[0]
        best_d = 1 << 30
        for cr, cg, cb in cols:
            rm = (r + cr) >> 1
            dr, dg, db = r - cr, g - cg, b - cb
            d = (((512 + rm) * dr * dr) >> 8) + 4 * dg * dg + (((767 - rm) * db * db) >> 8)
            if d < best_d:
                best_d = d
                best = (cr, cg, cb)
        return best

    for by in range(0, h, scale):
        for bx in range(0, w, scale):
            rs = gs = bs = cnt = 0
            for dy in range(min(scale, h - by)):
                for dx in range(min(scale, w - bx)):
                    pr, pg, pb = src[bx + dx, by + dy]
                    rs += pr
                    gs += pg
                    bs += pb
                    cnt += 1
            ar, ag, ab = rs // cnt, gs // cnt, bs // cnt
            m = bayer[(by // scale) % bdim][(bx // scale) % bdim]
            if mono and len(cols) >= 2:
                yy = (77 * ar + 150 * ag + 29 * ab) >> 8
                thr = (m * 256) // bmax
                c_out = cols[1] if yy >= thr else cols[0]
            else:
                spread = 48
                dith = ((m * 2 - bmax) * spread) // bmax
                c_out = nearest_color(
                    _clamp8(ar + dith), _clamp8(ag + dith), _clamp8(ab + dith)
                )
            for dy in range(min(scale, h - by)):
                for dx in range(min(scale, w - bx)):
                    dst[bx + dx, by + dy] = c_out
    return dst_img


def render_kodak_frame_preview(
    img: Image.Image,
    frame_cfg: Dict[str, Any],
    seed: Optional[int] = None,
    sequential_num: int = 42,
) -> Tuple[Image.Image, Dict[str, Any]]:
    """Render a Kodak film frame or pixel-art frame with dynamic random stamps."""
    rng = random.Random(seed)
    work = img.convert("RGB").resize((800, 600), Image.Resampling.LANCZOS)
    w, h = work.size
    draw = ImageDraw.Draw(work)

    style = int(frame_cfg.get("style", STYLE_NEG_AMBER))
    stamp_mode = int(frame_cfg.get("stamp_mode", STAMP_RANDOM_ROLL36))
    emulsion = str(frame_cfg.get("emulsion", "GOLD 200")).upper()[:18]
    dx_barcode = bool(frame_cfg.get("dx_barcode", True))
    batch_code = bool(frame_cfg.get("batch_code", True))
    retro_date_overlay = bool(frame_cfg.get("retro_date_overlay", False))
    half_frame_a = bool(frame_cfg.get("half_frame_a", True))
    rand_min = int(frame_cfg.get("rand_min", 0))
    rand_max = max(rand_min, int(frame_cfg.get("rand_max", 36)))
    prefix = str(frame_cfg.get("prefix", ""))[:4]
    suffix = str(frame_cfg.get("suffix", "A"))[:4]

    # Pick random frame number
    if stamp_mode == STAMP_RANDOM_ROLL36:
        num = rng.randint(0, 36)
        label_left = f"> {num:02d}"
        label_right = f"{num:02d}A" if half_frame_a else f"{num:02d}"
    elif stamp_mode == STAMP_RANDOM_RANGE:
        num = rng.randint(rand_min, rand_max)
        label_left = f"{prefix}{num:02d}"
        label_right = f"{prefix}{num:02d}{suffix}"
    elif stamp_mode == STAMP_SEQUENTIAL:
        num = sequential_num
        label_left = f"> {num:02d}"
        label_right = f"{num:02d}A" if half_frame_a else f"{num:02d}"
    elif stamp_mode == STAMP_RETRO_DATE:
        num = rng.randint(87, 99)
        label_left = f"'{num:02d}"
        label_right = f"{rng.randint(1, 12):02d} {rng.randint(1, 28):02d}"
    else:
        num = 0
        label_left = ""
        label_right = ""

    batch = rng.randint(1000, 9999) if batch_code else None
    yr = rng.randint(87, 99)
    mo = rng.randint(1, 12)
    da = rng.randint(1, 28)
    date_str = f"'{yr:02d} {mo:02d} {da:02d}" if (retro_date_overlay or stamp_mode == STAMP_RETRO_DATE) else None

    # Palette per style
    palettes = {
        STYLE_NEG_AMBER: ((139, 75, 31), (255, 196, 62), (10, 10, 12)),
        STYLE_NEG_DARK: ((14, 14, 16), (255, 176, 46), (26, 26, 30)),
        STYLE_SLIDE: ((12, 12, 14), (255, 184, 52), (235, 235, 230)),
        STYLE_BW: ((132, 132, 132), (22, 22, 24), (10, 10, 12)),
        STYLE_PIXEL_KODAK: ((18, 16, 22), (255, 200, 48), (220, 215, 200)),
        STYLE_PIXEL_HANDHELD: ((24, 34, 28), (155, 232, 82), (48, 72, 54)),
    }
    base, ink, hole = palettes.get(style, palettes[STYLE_NEG_AMBER])

    strip = 54 if style != STYLE_PIXEL_HANDHELD else 44
    draw.rectangle([0, 0, w, strip], fill=base)
    draw.rectangle([0, h - strip, w, h], fill=base)

    if style == STYLE_PIXEL_HANDHELD:
        # Pixel bezel brackets & dithered checker line
        draw.rectangle([0, strip, 16, h - strip], fill=base)
        draw.rectangle([w - 16, strip, w, h - strip], fill=base)
        for x in range(0, w, 8):
            if (x // 8) % 2 == 0:
                draw.rectangle([x, strip - 4, x + 4, strip], fill=ink)
                draw.rectangle([x, h - strip, x + 4, h - strip + 4], fill=ink)
        # Pixel corner markers (normalize coordinates so x0 <= x1, y0 <= y1)
        for cx, cy, sx, sy in ((22, strip + 8, 1, 1), (w - 22, strip + 8, -1, 1), (22, h - strip - 8, 1, -1), (w - 22, h - strip - 8, -1, -1)):
            draw.rectangle([min(cx, cx + sx * 18), min(cy, cy + sy * 4), max(cx, cx + sx * 18), max(cy, cy + sy * 4)], fill=ink)
            draw.rectangle([min(cx, cx + sx * 4), min(cy, cy + sy * 18), max(cx, cx + sx * 4), max(cy, cy + sy * 18)], fill=ink)
        draw.text((28, 14), f"KODAK {emulsion}", fill=ink)
        draw.text((w - 180, 14), f"FR:{label_left}  [8-BIT]", fill=ink)
        if batch:
            draw.text((28, h - strip + 14), f"DX-{batch}  CHARMERA", fill=ink)
        draw.text((w - 160, h - strip + 14), label_right, fill=ink)
    else:
        # Sprocket holes (chunky pixelated for PIXEL_KODAK, rounded KS-1870 for others)
        pitch = 48 if style == STYLE_PIXEL_KODAK else 44
        hw, hh = (22, 22) if style == STYLE_PIXEL_KODAK else (20, 24)
        for x in range(12, w - 12, pitch):
            if style == STYLE_PIXEL_KODAK:
                draw.rectangle([x, 6, x + hw, 6 + hh], fill=hole)
                draw.rectangle([x, h - 6 - hh, x + hw, h - 6], fill=hole)
            else:
                draw.rounded_rectangle([x, 6, x + hw, 6 + hh], radius=4, fill=hole)
                draw.rounded_rectangle([x, h - 6 - hh, x + hw, h - 6], radius=4, fill=hole)

        if style == STYLE_PIXEL_KODAK:
            # Dithered border edge seam
            for x in range(0, w, 4):
                if (x // 4) % 2 == 0:
                    draw.rectangle([x, strip - 2, x + 2, strip + 2], fill=ink)
                    draw.rectangle([x, h - strip - 2, x + 2, h - strip + 2], fill=ink)

        top_text = f"KODAK {emulsion}" + (f"  {batch}" if batch else "")
        draw.text((40, 34), top_text, fill=ink)
        draw.text((430, 34), top_text, fill=ink)
        if label_left:
            draw.text((40, h - strip + 6), label_left, fill=ink)
            draw.text((430, h - strip + 6), label_right, fill=ink)

        # Procedural DX latent-image edge barcode from random number
        if dx_barcode and stamp_mode != STAMP_NONE:
            pattern = (num * 2654435761) & 0xFFFF
            bx = 160
            by = h - strip + 8
            for bit in range(12):
                bw = 4 if ((pattern >> bit) & 1) else 2
                draw.rectangle([bx, by, bx + bw, by + 12], fill=ink)
                bx += bw + 4
            bx2 = 560
            for bit in range(12):
                bw = 4 if ((pattern >> bit) & 1) else 2
                draw.rectangle([bx2, by, bx2 + bw, by + 12], fill=ink)
                bx2 += bw + 4

    if date_str:
        # Glowing retro quartz orange corner stamp
        draw.text((w - 152, h - strip - 32), date_str, fill=(255, 118, 22))

    return work, {
        "frame_number": num,
        "label_left": label_left,
        "label_right": label_right,
        "batch_code": batch,
        "date_stamp": date_str,
        "emulsion": emulsion,
        "style": style,
    }


def make_test_photo(width: int = 800, height: int = 600) -> Image.Image:
    """Generate a vibrant deterministic test scene for previews & emulator tests."""
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    # Sunset sky gradient
    for y in range(height // 2):
        t = y / max(1, height // 2 - 1)
        r = int(42 + 205 * t)
        g = int(78 + 92 * t)
        b = int(162 - 60 * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))
    # Sun disc
    cx, cy, rad = int(width * 0.68), int(height * 0.36), int(height * 0.14)
    draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(255, 224, 128))
    # Sea / foreground
    for y in range(height // 2, height):
        t = (y - height // 2) / max(1, height // 2 - 1)
        r = int(28 + 18 * (1 - t))
        g = int(64 + 62 * (1 - t))
        b = int(96 + 44 * (1 - t))
        draw.line([(0, y), (width, y)], fill=(r, g, b))
    # Geometric retro camera buildings
    draw.rectangle([int(width * 0.12), int(height * 0.38), int(width * 0.28), int(height * 0.62)], fill=(196, 72, 54))
    draw.rectangle([int(width * 0.26), int(height * 0.44), int(width * 0.44), int(height * 0.62)], fill=(232, 184, 62))
    draw.rectangle([int(width * 0.08), int(height * 0.60), int(width * 0.92), int(height * 0.64)], fill=(36, 42, 48))
    # Highlight stripe & foliage
    draw.ellipse([int(width * 0.72), int(height * 0.50), int(width * 0.94), int(height * 0.76)], fill=(44, 126, 76))
    return img


def image_to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
