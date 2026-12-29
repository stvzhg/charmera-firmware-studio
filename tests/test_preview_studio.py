"""Tests for Preview Studio: stock 1440x1080 landscape, resolution conversion, film look renderer, and API."""
from __future__ import annotations

import base64
import io
import time

from fastapi.testclient import TestClient
from PIL import Image

from studio.dat_format import default_film_looks, default_kodak_frames, default_pixel_palettes
from studio.frames_codec import (
    CAMERA_HEIGHT,
    CAMERA_WIDTH,
    STOCK_LANDSCAPE_PATH,
    load_stock_landscape,
    prepare_camera_image,
    render_film_look_preview,
    render_kodak_frame_preview,
    render_pixel_fx_preview,
)
from studio.server import app


def _make_jpeg_bytes(w: int, h: int, color=(64, 140, 210)) -> bytes:
    im = Image.new("RGB", (w, h), color)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_stock_landscape_exists_at_native_1440x1080():
    assert STOCK_LANDSCAPE_PATH.is_file(), f"Missing {STOCK_LANDSCAPE_PATH}"
    with Image.open(STOCK_LANDSCAPE_PATH) as im:
        assert im.size == (CAMERA_WIDTH, CAMERA_HEIGHT)
    loaded = load_stock_landscape()
    assert loaded.size == (CAMERA_WIDTH, CAMERA_HEIGHT)


def test_prepare_camera_image_cover_contain_and_native():
    native = Image.new("RGB", (CAMERA_WIDTH, CAMERA_HEIGHT), (10, 20, 30))
    out_n, info_n = prepare_camera_image(native)
    assert out_n.size == (CAMERA_WIDTH, CAMERA_HEIGHT)
    assert info_n["was_converted"] is False

    wide = Image.new("RGB", (1920, 1080), (200, 100, 50))
    out_cov, info_cov = prepare_camera_image(wide, fit="cover")
    assert out_cov.size == (CAMERA_WIDTH, CAMERA_HEIGHT)
    assert info_cov["was_converted"] is True
    assert info_cov["original_width"] == 1920
    assert info_cov["original_height"] == 1080

    tall = Image.new("RGB", (1000, 2000), (200, 100, 50))
    out_con, info_con = prepare_camera_image(tall, fit="contain")
    assert out_con.size == (CAMERA_WIDTH, CAMERA_HEIGHT)
    assert info_con["was_converted"] is True
    assert info_con["fit_mode"] == "contain"
    # Letterbox/pillarbox side should be dark pad color
    assert out_con.getpixel((5, CAMERA_HEIGHT // 2)) == (12, 12, 14)


def test_film_pixel_kodak_pipeline_at_1440x1080():
    src = load_stock_landscape()
    films = default_film_looks()
    pals = default_pixel_palettes()
    frames = default_kodak_frames()

    # Monochrome film look collapses chroma toward neutral gray
    trix = next(f for f in films if "TRI-X" in f["name"].upper())
    t0 = time.monotonic()
    bw = render_film_look_preview(src, trix, grain_override=0)
    assert bw.size == (CAMERA_WIDTH, CAMERA_HEIGHT)
    r, g, b = bw.getpixel((CAMERA_WIDTH // 2, CAMERA_HEIGHT // 2))
    assert abs(r - g) <= 4 and abs(g - b) <= 4

    # Warm color film look with grain alters pixels
    gold = next(f for f in films if "GOLD" in f["name"].upper())
    warm = render_film_look_preview(src, gold, grain_override=12, seed=42)
    assert warm.size == (CAMERA_WIDTH, CAMERA_HEIGHT)
    assert warm.tobytes() != src.tobytes()

    # Pixelizer + Kodak frame preserve native 1440x1080
    px = render_pixel_fx_preview(warm, pals[0])
    assert px.size == (CAMERA_WIDTH, CAMERA_HEIGHT)
    framed, meta = render_kodak_frame_preview(px, frames[0], seed=1987)
    elapsed = time.monotonic() - t0
    assert framed.size == (CAMERA_WIDTH, CAMERA_HEIGHT)
    assert 0 <= meta["frame_number"] <= 36
    assert elapsed < 5.0


def test_preview_api_endpoints():
    client = TestClient(app)

    r_info = client.get("/api/preview/stock-info")
    assert r_info.status_code == 200
    assert r_info.json()["width"] == CAMERA_WIDTH
    assert r_info.json()["height"] == CAMERA_HEIGHT
    assert r_info.json()["exists"] is True

    r_img = client.get("/api/preview/stock-image")
    assert r_img.status_code == 200
    with Image.open(io.BytesIO(r_img.content)) as im:
        assert im.size == (CAMERA_WIDTH, CAMERA_HEIGHT)

    # Upload a non-4:3 image (1600x900) and verify automatic conversion to 1440x1080
    up_bytes = _make_jpeg_bytes(1600, 900, (120, 180, 90))
    r_conv = client.post(
        "/api/preview/convert-upload",
        files={"file": ("wide.jpg", up_bytes, "image/jpeg")},
        data={"fit_mode": "cover"},
    )
    assert r_conv.status_code == 200
    conv = r_conv.json()
    assert conv["image_info"]["was_converted"] is True
    assert conv["image_info"]["original_width"] == 1600
    assert conv["image_info"]["camera_width"] == CAMERA_WIDTH
    assert conv["image_info"]["camera_height"] == CAMERA_HEIGHT
    with Image.open(io.BytesIO(base64.b64decode(conv["image_b64"]))) as im:
        assert im.size == (CAMERA_WIDTH, CAMERA_HEIGHT)

    # Run full pipeline preview on stock AI landscape
    r_stock = client.post("/api/preview/frame", json={
        "mode": "pipeline",
        "source": "stock",
        "film_cfg": default_film_looks()[0],
        "palette": default_pixel_palettes()[0],
        "frame_cfg": default_kodak_frames()[4],
        "seed": 1987,
        "output_format": "jpeg",
    })
    assert r_stock.status_code == 200
    d_stock = r_stock.json()
    assert d_stock["image_info"]["source"] == "stock"
    assert d_stock["image_info"]["was_converted"] is False
    assert d_stock["mime_type"] == "image/jpeg"
    assert d_stock["data_url"].startswith("data:image/jpeg;base64,")
    with Image.open(io.BytesIO(base64.b64decode(d_stock["png_b64"]))) as im:
        assert im.size == (CAMERA_WIDTH, CAMERA_HEIGHT)

    # Run pipeline preview with uploaded 1600x900 image (converted on the fly too)
    r_up = client.post("/api/preview/frame", json={
        "mode": "pipeline",
        "source": "upload",
        "image_b64": base64.b64encode(up_bytes).decode("ascii"),
        "fit_mode": "contain",
        "film_cfg": default_film_looks()[0],
        "output_format": "png",
    })
    assert r_up.status_code == 200
    d_up = r_up.json()
    assert d_up["image_info"]["was_converted"] is True
    assert d_up["image_info"]["fit_mode"] == "contain"
    assert d_up["mime_type"] == "image/png"
    with Image.open(io.BytesIO(base64.b64decode(d_up["png_b64"]))) as im:
        assert im.size == (CAMERA_WIDTH, CAMERA_HEIGHT)
