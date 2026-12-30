"""Strict camera photo/video header sensor & firmware detector.

Clean-room MIT implementation derived from documented Generalplus SPII / Charmera
JPEG and AVI header templates. Never reads past the first 64 KiB of a media file.
"""
from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HEADER_LIMIT = 0x10000

STILL_HEADER_LEN = 0x590       # 1,424 bytes: v006 / v008_test (SP140A)
BARE_HEADER_LEN = 0x270        #   624 bytes: v012 (OV9732) & video frames
EXIF_MOD_HEADER_LEN = 0x340    #   832 bytes: v012 + EXIF mod (APP1 right after SOI)

STILL_COMMENT = b"GPEncoder      "  # 15 bytes (COM length 0x11)
BARE_COMMENT = b"GPEncoder"         #  9 bytes (COM length 0x0B)

STILL_MARKERS = (0xD8, 0xC0, 0xFE, 0xDB, 0xDB, 0xDD, 0xC4, 0xC4, 0xC4, 0xC4, 0xE1, 0xDA)
BARE_MARKERS = (0xD8, 0xC0, 0xFE, 0xDB, 0xDB, 0xDD, 0xC4, 0xC4, 0xC4, 0xC4, 0xDA)
EXIF_MOD_MARKERS = (0xD8, 0xE1) + BARE_MARKERS[1:]

MARKER_NAMES = {
    0xD8: "SOI", 0xC0: "SOF0", 0xC1: "SOF1", 0xC2: "SOF2",
    0xC4: "DHT", 0xDB: "DQT", 0xDD: "DRI", 0xDA: "SOS",
    0xFE: "COM", 0xE0: "APP0", 0xE1: "APP1", 0xE2: "APP2",
    0xED: "APP13", 0xEE: "APP14",
}

EDITOR_MARKERS = {
    0xE0: "APP0 (JFIF/other encoder — no known Charmera build writes APP0)",
    0xE2: "APP2 (ICC color profile — added by image editors)",
    0xED: "APP13 (Photoshop/IPTC metadata — re-saved by an editor)",
    0xEE: "APP14 (Adobe transform tag — re-saved by an editor)",
    0xC2: "SOF2 (Progressive JPEG — Charmera only writes baseline SOF0)",
}

XMP_MARKER = b"http://ns.adobe.com/xap/1.0/"
AVI_PACKER_SIG = b"GP$322 Generalplus AviPackerV3 20140916"
AVI_PACKER_SHORT = b"Generalplus AviPackerV3"

# Standard JPEG Annex K.1 IJG luminance quantization table (natural order)
IJG_LUMINANCE = (
    16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99,
)
ZIGZAG = (
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
)

CAMERA_ORIGINAL_KINDS = ("stock_sp140a_exif", "stock_ov9732_bare", "mod_v012_exif", "stock_gpcv2237_exif")


def _parse_exif_strings(app1_payload: bytes) -> Dict[str, str]:
    """Minimal TIFF IFD0 ASCII tag extractor for Make (0x010F), Model (0x0110), Software (0x0131)."""
    out: Dict[str, str] = {}
    if not app1_payload.startswith(b"Exif\x00\x00") or len(app1_payload) < 14:
        return out
    tiff = app1_payload[6:]
    endian_tag = tiff[:2]
    if endian_tag == b"II":
        fmt = "<"
    elif endian_tag == b"MM":
        fmt = ">"
    else:
        return out

    magic, ifd_off = struct.unpack_from(fmt + "HI", tiff, 2)
    if magic != 42 or ifd_off + 2 > len(tiff):
        return out

    count = struct.unpack_from(fmt + "H", tiff, ifd_off)[0]
    tag_map = {0x010F: "make", 0x0110: "model", 0x0131: "software"}
    for i in range(min(count, 64)):
        entry = ifd_off + 2 + i * 12
        if entry + 12 > len(tiff):
            break
        tag, typ, cnt, val_or_off = struct.unpack_from(fmt + "HHII", tiff, entry)
        if tag not in tag_map or typ != 2 or cnt == 0:
            continue
        if cnt <= 4:
            raw = tiff[entry + 8:entry + 8 + cnt]
        else:
            if val_or_off + cnt > len(tiff):
                continue
            raw = tiff[val_or_off:val_or_off + cnt]
        text = raw.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
        if text:
            out[tag_map[tag]] = text
    return out


def _estimate_ijg_quality(dqt_payload: bytes) -> Optional[int]:
    """Estimate nearest integer IJG JPEG quality (1..100) from an 8-bit luminance DQT payload."""
    if len(dqt_payload) < 65 or dqt_payload[0] != 0x00:
        return None
    nat = [0] * 64
    for k in range(64):
        nat[ZIGZAG[k]] = dqt_payload[1 + k]

    # Compare against scaled IJG luminance table for Q=1..100
    best_q = 100
    best_err = 10**12
    for q in range(1, 101):
        scale = 5000 // q if q < 50 else 200 - q * 2
        err = 0
        for i in range(64):
            val = (IJG_LUMINANCE[i] * scale + 50) // 100
            if val < 1:
                val = 1
            elif val > 255:
                val = 255
            d = nat[i] - val
            err += d * d
        if err < best_err:
            best_err = err
            best_q = q
    return best_q if best_err <= 2500 else None


def _parse_jpeg_segments(data: bytes) -> Tuple[List[int], Dict[str, Any]]:
    """Walk JPEG segments from SOI up to end of SOS header (capped at 64 KiB)."""
    buf = data[:HEADER_LIMIT]
    markers: List[int] = [0xD8]
    meta: Dict[str, Any] = {
        "sos_offset": None,
        "width": None,
        "height": None,
        "comments": [],
        "exif_tags": {},
        "has_app1_exif": False,
        "has_xmp": False,
        "editor_hits": [],
        "dqt_count": 0,
        "dht_count": 0,
        "estimated_quality": None,
        "truncated": False,
    }
    pos = 2
    while pos + 2 <= len(buf):
        if buf[pos] != 0xFF:
            meta["truncated"] = True
            break
        while pos < len(buf) and buf[pos] == 0xFF:
            pos += 1
        if pos >= len(buf):
            meta["truncated"] = True
            break
        marker = buf[pos]
        pos += 1
        if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
            markers.append(marker)
            if marker == 0xD9:
                break
            continue
        if pos + 2 > len(buf):
            meta["truncated"] = True
            break
        seg_len = struct.unpack_from(">H", buf, pos)[0]
        if seg_len < 2 or pos + seg_len > len(buf):
            meta["truncated"] = True
            break
        seg = buf[pos + 2:pos + seg_len]
        markers.append(marker)

        if marker in EDITOR_MARKERS:
            meta["editor_hits"].append(EDITOR_MARKERS[marker])
        if marker == 0xFE:
            meta["comments"].append(seg)
        elif marker == 0xE1:
            if seg.startswith(b"Exif\x00\x00"):
                meta["has_app1_exif"] = True
                tags = _parse_exif_strings(seg)
                if tags:
                    meta["exif_tags"].update(tags)
            elif seg.startswith(XMP_MARKER):
                meta["has_xmp"] = True
                meta["editor_hits"].append("XMP metadata block (added by image editors)")
        elif marker == 0xDB:
            # Handle packed multi-table DQT segments if present
            off = 0
            while off < len(seg):
                pq_tq = seg[off]
                sz = 129 if (pq_tq >> 4) else 65
                tbl = seg[off:off + sz]
                if len(tbl) == 65 and (pq_tq & 0x0F) == 0 and meta["estimated_quality"] is None:
                    meta["estimated_quality"] = _estimate_ijg_quality(tbl)
                meta["dqt_count"] += 1
                off += sz
        elif marker == 0xC4:
            meta["dht_count"] += 1
        elif marker in (0xC0, 0xC1, 0xC2) and len(seg) >= 5:
            meta["height"], meta["width"] = struct.unpack_from(">HH", seg, 1)
        elif marker == 0xDA:
            meta["sos_offset"] = pos + seg_len
            break

        pos += seg_len
    else:
        meta["truncated"] = True

    return markers, meta


def identify_photo_bytes(data: bytes) -> Dict[str, Any]:
    """Strictly inspect a PICT*.JPG header and identify camera sensor/firmware family."""
    if len(data) < 32 or data[:2] != b"\xff\xd8":
        return {
            "valid_jpeg": False,
            "kind": "invalid",
            "family": None,
            "is_camera_original": False,
            "is_stock": False,
            "error": "Not a valid JPEG file (missing SOI FF D8 marker).",
            "sensor": "UNKNOWN",
            "camera_family": "Invalid JPEG",
            "recommended_profiles": [],
            "confidence": "low",
            "note": "File is not a JPEG image.",
            "reasons": ["Missing FF D8 JPEG SOI marker."],
            "caveats": [],
        }

    markers, meta = _parse_jpeg_segments(data)
    marker_tuple = tuple(markers)
    marker_names = [MARKER_NAMES.get(m, f"0x{m:02X}") for m in markers]
    sos_offset = meta["sos_offset"]
    width = meta["width"]
    height = meta["height"]
    exif = meta["exif_tags"]
    make = exif.get("make", "")
    model = exif.get("model", "")
    software = exif.get("software")
    comments: List[bytes] = meta["comments"]
    has_gp_encoder = any(c.startswith(b"GPEncoder") for c in comments)
    has_exact_still_com = any(c == STILL_COMMENT for c in comments)
    has_exact_bare_com = any(c == BARE_COMMENT for c in comments)
    has_gp_exif = (make == "Generalplus" or model == "CBB3")
    has_kodak_exif = (make == "Kodak" or model == "Charmera")

    reasons: List[str] = list(meta["editor_hits"])
    caveats: List[str] = []
    if width and height and height > width:
        reasons.append(f"Portrait orientation ({width}×{height}) — Charmera only writes landscape originals.")

    # Determine strict classification
    kind = "unknown"
    family: Optional[str] = None
    is_camera_original = False
    is_stock = False
    sensor = "UNKNOWN"
    cam_family = "Unrecognized JPEG header"
    recommended: List[str] = ["v012_ov9732", "v008_sp140a", "v006_sp140a"]
    confidence = "low"
    note = ""

    if meta["truncated"] or sos_offset is None or meta["dqt_count"] < 2 or meta["dht_count"] < 4:
        kind = "truncated_or_no_tables"
        reasons.append("Header is truncated or missing standard DQT/DHT tables.")
        note = "JPEG header is incomplete or stripped of tables; cannot identify camera."
    elif reasons:
        kind = "resaved_or_edited"
        note = (
            "Re-saved or edited by another program — cannot reliably identify the camera from this file. "
            "Use an untouched PICT*.JPG straight from the camera's DCIM folder."
        )
    elif (
        marker_tuple == STILL_MARKERS
        and sos_offset == STILL_HEADER_LEN
        and (has_exact_still_com or has_gp_encoder)
        and make == "Generalplus"
        and model == "CBB3"
        and software == "20150615"
    ):
        kind = "stock_sp140a_exif"
        family = "SP140A"
        is_camera_original = True
        is_stock = True
        sensor = "SP140A"
        cam_family = "1987 Old (SP140A — v006 or v008_test)"
        recommended = ["v006_sp140a", "v008_sp140a"]
        confidence = "high"
        note = (
            "Exact 0x590 (1,424 B) Generalplus/CBB3/20150615 EXIF header matched. "
            "Strongly indicates SP140A hardware (v006 or v008_test)."
        )
        caveats = [
            "A JPEG header cannot distinguish v006 from v008_test (both drive SP140A).",
            "charmera-toolkit v0.21–v0.24 OV9732 ports also wrote this 0x590 header.",
        ]
    elif (
        marker_tuple == EXIF_MOD_MARKERS
        and sos_offset == EXIF_MOD_HEADER_LEN
        and has_kodak_exif
        and software
    ):
        kind = "mod_v012_exif"
        family = "OV9732"
        is_camera_original = True
        is_stock = False
        sensor = "OV9732"
        cam_family = "1987 New (OV9732 — EXIF-modded v012)"
        recommended = ["v012_ov9732"]
        confidence = "high"
        note = (
            f"Exact 0x340 (832 B) Kodak/Charmera EXIF-mod header matched (Software: {software}). "
            "Camera is already running custom v012 firmware (OV9732)."
        )
        caveats = ["Photo shows modded firmware built on v012 (OV9732), not factory stock."]
    elif (
        marker_tuple == BARE_MARKERS
        and sos_offset == BARE_HEADER_LEN
        and (has_exact_bare_com or has_gp_encoder)
        and not meta["has_app1_exif"]
    ):
        kind = "stock_ov9732_bare"
        family = "OV9732"
        is_camera_original = True
        is_stock = True
        sensor = "OV9732"
        cam_family = "1987 New or Millennium II (OV9732 — v012)"
        recommended = ["v012_ov9732"]
        confidence = "medium"
        note = (
            "Exact 0x270 (624 B) bare GPEncoder header (no EXIF) matched. "
            "Usually indicates OmniVision OV9732 (v012), including Millennium II."
        )
        caveats = [
            "At least one SP140A unit (charmera-ex#1) shipped without EXIF too.",
            "v006/v008 also use the bare 0x270 template for video frames and thumbnails.",
            "If live view freezes after flashing v012, confirm hardware via SENSOR.TXT I²C probe.",
        ]
    elif (
        marker_tuple == EXIF_MOD_MARKERS
        and has_gp_encoder
        and make == "Generalplus"
        and model.upper().startswith("GPCV")
    ):
        kind = "stock_gpcv2237_exif"
        family = "GPCV2237"
        is_camera_original = True
        is_stock = True
        sensor = f"UNKNOWN (Generalplus {model})"
        cam_family = f"1987 {model} (Future Expansion — Awaiting Dump)"
        recommended = ["gpcv2237_1987_template", "millennium_template"]
        confidence = "high"
        note = (
            f"Genuine untouched Generalplus camera original matched (Make: {make}, Model: {model}, "
            f"{width}×{height}, Q≈{meta['estimated_quality']}, GPEncoder, embedded EXIF thumbnail). "
            "This header differs from 1987 v006/v008_test (CBB3 0x590) and v012 (bare 0x270)."
        )
        caveats = [
            "None of the 1987 stock ROMs (v006, v008_test, v012) write 'GPCV2237_CardCam' EXIF.",
            "Do NOT flash 1987 firmware onto this camera without first dumping SPI flash and profiling it in Millennium Profiler.",
        ]
    elif meta["has_app1_exif"] and has_gp_encoder and (has_kodak_exif or has_gp_exif) and not software:
        kind = "exif_fix_copy"
        family = "SP140A" if sos_offset == STILL_HEADER_LEN else ("OV9732" if marker_tuple == EXIF_MOD_MARKERS else None)
        is_camera_original = False
        sensor = family or "UNKNOWN"
        cam_family = "exif-fix rewritten copy"
        recommended = (
            ["v006_sp140a", "v008_sp140a"] if family == "SP140A"
            else (["v012_ov9732"] if family == "OV9732" else recommended)
        )
        confidence = "low"
        note = (
            "Header contains GPEncoder + Kodak/Generalplus EXIF without a Software tag — "
            "looks like a copy rewritten by an EXIF fixer rather than straight from the camera."
        )
        reasons.append("Missing EXIF Software tag expected on original camera/mod captures.")
    elif has_gp_encoder and meta["has_app1_exif"] and has_gp_exif:
        kind = "sp140a_variant_exif"
        family = "SP140A"
        is_camera_original = False
        sensor = "SP140A"
        cam_family = "Probable SP140A (non-exact EXIF header)"
        recommended = ["v006_sp140a", "v008_sp140a"]
        confidence = "medium"
        note = (
            f"Generalplus/CBB3 EXIF found, but header length is 0x{sos_offset:X} (expected 0x590). "
            "May be modified firmware or a slightly different SP140A build."
        )
        caveats.append("Header did not match exact 0x590 stock SP140A template.")
    elif has_gp_encoder and has_kodak_exif:
        kind = "mod_v012_exif_variant"
        family = "OV9732"
        is_camera_original = False
        sensor = "OV9732"
        cam_family = "Probable modded v012 (Kodak/Charmera EXIF)"
        recommended = ["v012_ov9732"]
        confidence = "medium"
        note = (
            f"Kodak/Charmera EXIF found with non-standard header length 0x{sos_offset:X}. "
            "Likely produced by a custom firmware or EXIF-fixing tool."
        )
    else:
        kind = "unknown"
        note = (
            f"Header (0x{sos_offset:X} B, markers {'/'.join(marker_names)}) does not match any known "
            "Charmera template. Use an untouched original PICT*.JPG from the camera."
        )

    return {
        "valid_jpeg": True,
        "kind": kind,
        "family": family,
        "is_camera_original": is_camera_original,
        "is_stock": is_stock,
        "header_bytes": sos_offset,
        "header_hex": f"0x{sos_offset:X}" if sos_offset is not None else None,
        "width": width,
        "height": height,
        "has_app1_exif": meta["has_app1_exif"],
        "has_gp_exif": has_gp_exif,
        "has_gp_encoder": has_gp_encoder,
        "make": make or None,
        "model": model or None,
        "software": software,
        "estimated_quality": meta["estimated_quality"],
        "marker_sequence": marker_names,
        "sensor": sensor,
        "camera_family": cam_family,
        "recommended_profiles": recommended,
        "confidence": confidence,
        "note": note,
        "reasons": reasons,
        "caveats": caveats,
    }


def identify_avi_bytes(data: bytes) -> Dict[str, Any]:
    """Inspect the first 64 KiB of an AVI file for the Generalplus AviPackerV3 signature."""
    buf = data[:HEADER_LIMIT]
    is_riff_avi = len(buf) >= 12 and buf[:4] == b"RIFF" and buf[8:12] == b"AVI "
    if not is_riff_avi:
        return {
            "valid_avi": False,
            "is_generalplus": False,
            "packer": None,
            "note": "Not a valid RIFF/AVI file.",
        }
    has_exact = AVI_PACKER_SIG in buf
    has_short = AVI_PACKER_SHORT in buf
    if has_exact or has_short:
        return {
            "valid_avi": True,
            "is_generalplus": True,
            "packer": AVI_PACKER_SIG.decode("ascii") if has_exact else AVI_PACKER_SHORT.decode("ascii"),
            "sensor": "UNKNOWN (Generalplus confirmed)",
            "camera_family": "Genuine Generalplus Charmera (AVI cannot tell SP140A vs OV9732)",
            "confidence": "medium",
            "note": (
                "Confirmed genuine Generalplus AviPackerV3 video signature (rules out Buildwin clones). "
                "AVI headers are identical across v006/v008_test/v012 — supply a PICT*.JPG or SENSOR.TXT to identify sensor."
            ),
        }
    return {
        "valid_avi": True,
        "is_generalplus": False,
        "packer": None,
        "sensor": "UNKNOWN",
        "camera_family": "Non-Generalplus AVI",
        "confidence": "low",
        "note": "AVI file does not contain the Generalplus AviPackerV3 signature.",
    }


def identify_photo_file(path: Path) -> Dict[str, Any]:
    with path.open("rb") as fh:
        return identify_photo_bytes(fh.read(HEADER_LIMIT))


def identify_avi_file(path: Path) -> Dict[str, Any]:
    with path.open("rb") as fh:
        return identify_avi_bytes(fh.read(HEADER_LIMIT))
