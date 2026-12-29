"""Generate a crisp 1024x1024 Kodak-Charmera-inspired macOS AppIcon.icns."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def draw_icon(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Outer rounded square (macOS squircle-ish pad)
    pad = int(size * 0.08)
    rad = int(size * 0.21)
    d.rounded_rectangle([pad, pad, size - pad, size - pad], radius=rad, fill=(22, 25, 32, 255), outline=(245, 176, 39, 255), width=20)

    # Subtle top/bottom film sprocket notches
    sw, sh = 46, 34
    for x in range(pad + 96, size - pad - 96, 86):
        d.rounded_rectangle([x, pad + 32, x + sw, pad + 32 + sh], radius=8, fill=(43, 49, 64, 255))
        d.rounded_rectangle([x, size - pad - 32 - sh, x + sw, size - pad - 32], radius=8, fill=(43, 49, 64, 255))

    # Amber camera body band
    band_top = int(size * 0.30)
    band_bot = int(size * 0.70)
    d.rectangle([pad + 20, band_top, size - pad - 20, band_bot], fill=(32, 37, 48, 255))
    d.rectangle([pad + 20, band_top, size - pad - 20, band_top + 10], fill=(245, 176, 39, 255))
    d.rectangle([pad + 20, band_bot - 10, size - pad - 20, band_bot], fill=(245, 176, 39, 255))

    # Shutter button on top-left shoulder
    d.rounded_rectangle([pad + 120, pad + 108, pad + 260, pad + 168], radius=18, fill=(245, 176, 39, 255))
    # Viewfinder window on top-right
    d.rounded_rectangle([size - pad - 245, pad + 102, size - pad - 105, pad + 178], radius=16, fill=(14, 16, 20, 255), outline=(154, 163, 178, 255), width=8)

    # Center lens rings
    cx, cy = size // 2, size // 2
    for r, fill, outline, w in (
        (220, (14, 16, 20, 255), (245, 176, 39, 255), 18),
        (165, (28, 34, 46, 255), (90, 100, 120, 255), 6),
        (124, (10, 12, 16, 255), (245, 176, 39, 255), 8),
    ):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=outline, width=w)

    # Lens glass highlight & "CF" badge
    d.ellipse([cx - 64, cy - 82, cx - 18, cy - 36], fill=(93, 169, 255, 120))
    font = ImageFont.load_default(size=108)
    bbox = d.textbbox((0, 0), "CF", font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text((cx - tw // 2, cy - th // 2 - 14), "CF", fill=(245, 176, 39, 255), font=font)

    return img


def main() -> None:
    out_icns = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("build/macos/AppIcon.icns")
    iconset = out_icns.parent / "AppIcon.iconset"
    if iconset.exists():
        shutil.rmtree(iconset)
    iconset.mkdir(parents=True, exist_ok=True)

    master = draw_icon(1024)
    sizes = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]
    for name, sz in sizes:
        master.resize((sz, sz), Image.Resampling.LANCZOS).save(iconset / name, format="PNG")

    out_icns.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out_icns)], check=True)
    shutil.rmtree(iconset)
    print(f"Generated {out_icns} ({out_icns.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
