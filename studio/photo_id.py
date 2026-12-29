"""Camera photo header sensor/firmware detector & offline EXIF date repair helper."""
from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, Dict, Optional


def identify_photo_bytes(data: bytes) -> Dict[str, Any]:
    """Inspect a PICT*.JPG taken on original camera firmware to hint at sensor & profile."""
    if len(data) < 32 or data[:2] != b"\xff\xd8":
        return {
            "valid_jpeg": False,
            "error": "Not a valid JPEG file (missing SOI FF D8 marker).",
            "recommended_profiles": [],
        }

    # Walk segments to find SOS (start of scan) header length
    pos = 2
    sos_offset: Optional[int] = None
    has_app1_exif = False
    has_gp_exif = False
    has_gp_encoder = False
    has_kodak_make = False
    width = height = None

    while pos + 4 <= len(data) and pos < 16384:
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
            pos += 2
            continue
        seg_len = struct.unpack_from(">H", data, pos + 2)[0]
        seg = data[pos + 4:pos + 2 + seg_len]
        if marker == 0xE1 and seg.startswith(b"Exif\x00\x00"):
            has_app1_exif = True
            if b"Generalplus" in seg or b"CBB3" in seg:
                has_gp_exif = True
            if b"Kodak" in seg or b"Charmera" in seg:
                has_kodak_make = True
        elif marker == 0xFE and b"GPEncoder" in seg:
            has_gp_encoder = True
        elif marker == 0xC0 and len(seg) >= 5:
            height, width = struct.unpack_from(">HH", seg, 1)
        elif marker == 0xDA:
            sos_offset = pos + 2 + seg_len
            break
        pos += 2 + seg_len

    head = data[:2048]
    if b"GPEncoder" in head:
        has_gp_encoder = True
    if b"Generalplus" in head:
        has_gp_exif = True

    if has_app1_exif and has_gp_exif:
        sensor = "SP140A"
        family = "1987 Old (SP140A — v006 or v008_test)"
        recommended = ["v006_sp140a", "v008_sp140a"]
        confidence = "high"
        note = (
            "1,424-byte-style EXIF header with Generalplus/CBB3 detected. "
            "Matches SP140A wave (v006 / v008_test). Note: cannot distinguish v006 from v008_test by JPEG alone."
        )
    elif has_kodak_make:
        sensor = "OV9732 (likely modded v012)"
        family = "1987 New / Modified v012"
        recommended = ["v012_ov9732"]
        confidence = "medium"
        note = "Modified Kodak/Charmera EXIF header detected (likely already flashed with a v012 EXIF mod)."
    elif not has_app1_exif and (has_gp_encoder or (sos_offset is not None and sos_offset <= 700)):
        sensor = "OV9732 (likely)"
        family = "1987 New or Millennium II (v012)"
        recommended = ["v012_ov9732"]
        confidence = "medium"
        note = (
            "Bare 624-byte-style JPEG header without EXIF detected. "
            "Usually indicates OmniVision OV9732 (v012), including Millennium II. "
            "At least one SP140A unit shipped without EXIF too — if live view freezes, switch to v006/v008."
        )
    else:
        sensor = "UNKNOWN"
        family = "Unrecognized JPEG header"
        recommended = ["v012_ov9732", "v008_sp140a", "v006_sp140a"]
        confidence = "low"
        note = "Could not confidently identify camera firmware from this JPEG. Use an original unedited photo from the camera."

    return {
        "valid_jpeg": True,
        "header_bytes": sos_offset,
        "width": width,
        "height": height,
        "has_app1_exif": has_app1_exif,
        "has_gp_exif": has_gp_exif,
        "has_gp_encoder": has_gp_encoder,
        "sensor": sensor,
        "camera_family": family,
        "recommended_profiles": recommended,
        "confidence": confidence,
        "note": note,
    }


def identify_photo_file(path: Path) -> Dict[str, Any]:
    return identify_photo_bytes(path.read_bytes())
