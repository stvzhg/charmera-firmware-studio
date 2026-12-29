"""Tests for GP420, GPZP (Z_FIXED), .FRM, and Kodak/Pixel frame preview codecs."""
from __future__ import annotations

import zlib

from PIL import Image, ImageDraw

from studio.dat_format import (
    STAMP_RANDOM_RANGE,
    STAMP_RANDOM_ROLL36,
    STYLE_NEG_AMBER,
    STYLE_PIXEL_HANDHELD,
    STYLE_PIXEL_KODAK,
    default_film_looks,
    default_kodak_frames,
    default_pixel_palettes,
    pack_studio_dat,
)
from studio.frames_codec import (
    KEY_LUMA,
    encode_gpzp,
    gp420_to_rgba_image,
    make_test_photo,
    pack_custom_frm,
    render_kodak_frame_preview,
    render_pixel_fx_preview,
    rgba_image_to_gp420,
    unpack_custom_frm,
)


def test_studio_dat_pack_format():
    dat = pack_studio_dat(default_film_looks(), default_pixel_palettes(), default_kodak_frames())
    assert dat[:4] == b"STDT"
    assert len(dat) < 4096  # fits firmware studio_dat_buf[4096]


def test_gp420_luma_140_transparency_nudge():
    # Opaque image filled with exact luma 140 gray (140,140,140) must be nudged to avoid holes
    img = Image.new("RGBA", (64, 64), (140, 140, 140, 255))
    gp, nudged = rgba_image_to_gp420(img, 64, 64)
    assert nudged > 0
    decoded = gp420_to_rgba_image(gp, 64, 64, key_luma=KEY_LUMA)
    # Every pixel should remain opaque (alpha=255)
    assert decoded.getpixel((10, 10))[3] == 255

    # Transparent region must decode transparent
    img_t = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    gp_t, _ = rgba_image_to_gp420(img_t, 64, 64)
    dec_t = gp420_to_rgba_image(gp_t, 64, 64, key_luma=KEY_LUMA)
    assert dec_t.getpixel((10, 10))[3] == 0


def test_gpzp_z_fixed_round_trip():
    # Create frame-like repetitive strip that compresses cleanly with fixed Huffman
    payload = (b"\x8c" * 800 + b"\x80" * 800 + b"\x8c" * 800) * 100
    gpzp = encode_gpzp(payload)
    assert gpzp[:4] == b"GPZP"
    inflated = zlib.decompressobj(-15).decompress(gpzp[4:-8])
    assert inflated == payload


def test_custom_frm_round_trip():
    img = Image.new("RGBA", (800, 600), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 800, 48], fill=(139, 75, 31, 255))
    draw.rectangle([0, 552, 800, 600], fill=(139, 75, 31, 255))
    blob, meta = pack_custom_frm(img, name="TESTFRM", stamp_mode=STAMP_RANDOM_ROLL36)
    assert meta["bytes"] == len(blob)
    unpacked = unpack_custom_frm(blob)
    assert unpacked["name"] == "TESTFRM"
    assert unpacked["stamp_mode"] == STAMP_RANDOM_ROLL36
    assert len(unpacked["pv_rgb565"]) == 112 * 80 * 2
    assert len(unpacked["gp420"]) == 800 * 600 * 3 // 2


def test_kodak_and_pixel_frame_preview_randomness():
    photo = make_test_photo(800, 600)
    nums = set()
    for seed in range(1, 12):
        out, meta = render_kodak_frame_preview(
            photo,
            {"style": STYLE_NEG_AMBER, "stamp_mode": STAMP_RANDOM_ROLL36, "emulsion": "GOLD 200", "dx_barcode": True, "batch_code": True},
            seed=seed * 7919,
        )
        assert out.size == (800, 600)
        assert 0 <= meta["frame_number"] <= 36
        nums.add(meta["frame_number"])
    assert len(nums) >= 4

    for st in (STYLE_PIXEL_KODAK, STYLE_PIXEL_HANDHELD):
        out_px, meta_px = render_kodak_frame_preview(
            photo,
            {"style": st, "stamp_mode": STAMP_RANDOM_RANGE, "rand_min": 1, "rand_max": 99, "prefix": "#"},
            seed=1234,
        )
        assert out_px.size == (800, 600)
        assert 1 <= meta_px["frame_number"] <= 99


def test_pixel_fx_preview():
    photo = make_test_photo(320, 240)
    p = default_pixel_palettes()[0]
    out = render_pixel_fx_preview(photo, p)
    assert out.size == (320, 240)
    assert out.tobytes() != photo.tobytes()
