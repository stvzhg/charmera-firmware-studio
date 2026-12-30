"""Multi-source camera hardware & firmware version detector (read-only).

Combines all four community-verified Kodak Charmera identification methods:
1. SENSOR.TXT I²C sensor-ID probe decoder (0xA7 0x01, 0xA6 0x01, 0xA5 0x01, legacy 2-byte)
2. Strict JPEG / AVI header template analysis (single file or multi-photo batch)
3. Full SD card / DCIM folder scanner (handles mixed pre/post-flash photos + HACKLOG.TXT/INI)
4. Connected USB camera & local removable volume detector (flags Buildwin OR1K clones)
"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from studio.photo_id import HEADER_LIMIT, identify_avi_bytes, identify_photo_bytes

# Known sensor chip IDs
OV_PARTS = {
    0x2680: "OV2680",
    0x2685: "OV2685",
    0x2640: "OV2640",
    0x5640: "OV5640",
    0x5647: "OV5647",
    0x5648: "OV5648",
    0x7670: "OV7670",
    0x8865: "OV8865",
    0x9712: "OV9712",
    0x9732: "OV9732",
    0x9734: "OV9734",
}

BUILDWIN_CLONE_VID_PIDS = {
    "0219:3280": "Buildwin OR1K clone (0219:3280) — NOT Generalplus GPCV2247F!",
    "05e3:f12b": "Buildwin / alternate USB mass-storage clone (05e3:f12b) — verify before flashing!",
}

GENERALPLUS_KEYWORDS = ("genplus", "generalplus", "usb-msdc", "charmera", "jh5408", "gpcv")
GENERALPLUS_VIDS = {"1b3f", "04fc"}

SP140A_ADDR_7BIT = 0x3C   # bus write 0x78
OV9732_ADDR_7BIT = 0x36   # bus write 0x6C
REC_LEN = 49              # 1 address byte + 48 register bytes in 0xA6/0xA7 layouts


def _hex_addr(addr7: int) -> str:
    return f"0x{addr7:02X} (bus 0x{(addr7 << 1) & 0xFF:02X})"


def _maybe_decode_ascii_hex(data: bytes) -> bytes:
    """If the user pasted ASCII hex text (e.g. 'A7 01 01 36 ...'), convert it to raw bytes."""
    try:
        text = data.decode("ascii").strip()
    except UnicodeDecodeError:
        return data
    if not text:
        return data
    cleaned = re.sub(r"0x", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"[\s,:-]+", "", cleaned)
    if len(cleaned) >= 4 and len(cleaned) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", cleaned):
        return bytes.fromhex(cleaned)
    return data


def decode_sensor_txt(data: bytes) -> Dict[str, Any]:
    """Decode SENSOR.TXT written by Charmera I²C sensor-ID probe payloads."""
    raw = _maybe_decode_ascii_hex(data)
    preview = " ".join(f"{b:02X}" for b in raw[:64]) + (" ..." if len(raw) > 64 else "")
    if not raw:
        return {
            "valid": False,
            "format_detected": "empty",
            "sensor": "UNKNOWN",
            "family": None,
            "recommended_profiles": [],
            "confidence": "low",
            "i2c_address": None,
            "chip_id_hex": None,
            "responders": [],
            "raw_length": 0,
            "raw_hex_preview": "",
            "explanation": "SENSOR.TXT is empty. Run the sensor-ID probe on the camera in Photo mode.",
        }

    # Layout 0xA7 0x01: 16-bit register probe (OV9732 / OmniVision / SmartSens)
    if len(raw) >= 3 and raw[0] == 0xA7 and raw[1] == 0x01:
        count = raw[2]
        responders = []
        detected_sensor = "UNKNOWN"
        detected_family: Optional[str] = None
        detected_addr: Optional[str] = None
        chip_hex: Optional[str] = None
        rec_profiles: List[str] = []
        conf = "low"
        explanation = ""

        for i in range(count):
            off = 3 + i * REC_LEN
            if off + REC_LEN > len(raw):
                break
            addr = raw[off]
            w1 = raw[off + 1:off + 33]      # 0x3000..0x301F
            w2 = raw[off + 33:off + 49]     # 0x3100..0x310F
            r300a, r300b, r300c = w1[0x0A], w1[0x0B], w1[0x0C]
            r3107, r3108 = w2[0x07], w2[0x08]
            part = None
            id_bytes = None
            if r300a not in (0x00, 0xFF):
                cid = (r300a << 8) | r300b
                part = OV_PARTS.get(cid, f"OV{cid:04X}")
                id_bytes = f"{r300a:02X} {r300b:02X}"
            elif r300a == 0x00 and r300b not in (0x00, 0xFF):
                cid = (r300b << 8) | r300c
                part = OV_PARTS.get(cid, f"OV{cid:04X}")
                id_bytes = f"{r300b:02X} {r300c:02X}"
            elif r3107 not in (0x00, 0xFF):
                cid = (r3107 << 8) | r3108
                part = f"SC{cid:04X}"
                id_bytes = f"{r3107:02X} {r3108:02X}"

            responders.append({
                "addr_7bit": f"0x{addr:02X}",
                "addr_label": _hex_addr(addr),
                "part": part,
                "chip_id_hex": id_bytes,
                "regs_300a_b_c": f"{r300a:02X} {r300b:02X} {r300c:02X}",
                "regs_3107_8": f"{r3107:02X} {r3108:02X}",
                "all_ff": all(v == 0xFF for v in w1 + w2),
            })

            if part == "OV9732":
                detected_sensor = "OV9732"
                detected_family = "OV9732"
                detected_addr = _hex_addr(addr)
                chip_hex = id_bytes
                rec_profiles = ["v012_ov9732"]
                conf = "definitive"
                explanation = (
                    f"Definitive hardware match: OmniVision OV9732 (0x300A/B = {id_bytes}) "
                    f"answered at {_hex_addr(addr)}. Use profile v012_ov9732."
                )
            elif part and detected_sensor == "UNKNOWN":
                detected_sensor = f"OTHER ({part})"
                detected_addr = _hex_addr(addr)
                chip_hex = id_bytes
                conf = "high"
                explanation = (
                    f"Sensor {part} (ID {id_bytes}) answered at {_hex_addr(addr)}. "
                    "Not a known 1987 SP140A/OV9732 ID — keep SENSOR.TXT for datasheet profiling."
                )

        if not responders:
            explanation = (
                "No sensor answered the 16-bit I²C bus scan (0 responders). "
                "Check the sensor flex ribbon or power rail."
            )
        elif detected_sensor == "UNKNOWN":
            if any(r["addr_7bit"] == "0x3C" for r in responders):
                explanation = (
                    "A sensor ACKed at 0x3C (bus 0x78) with no 16-bit ID (likely an 8-bit sensor such as SP140A). "
                    "Run the 8-bit 0xA6 probe to confirm SP140A (14 0A)."
                )
                detected_sensor = "SP140A (likely)"
                detected_family = "SP140A"
                detected_addr = _hex_addr(SP140A_ADDR_7BIT)
                rec_profiles = ["v006_sp140a", "v008_sp140a"]
                conf = "medium"
            else:
                explanation = "Responders found on 16-bit probe, but chip ID registers did not match known parts."

        return {
            "valid": True,
            "format_detected": "A7 (16-bit I²C ID probe)",
            "sensor": detected_sensor,
            "family": detected_family,
            "recommended_profiles": rec_profiles,
            "confidence": conf,
            "i2c_address": detected_addr,
            "chip_id_hex": chip_hex,
            "responders": responders,
            "raw_length": len(raw),
            "raw_hex_preview": preview,
            "explanation": explanation,
        }

    # Layout 0xA6 0x01: 8-bit register fingerprint (SP140A)
    if len(raw) >= 3 and raw[0] == 0xA6 and raw[1] == 0x01:
        count = raw[2]
        responders = []
        detected_sensor = "UNKNOWN"
        detected_family = None
        detected_addr = None
        chip_hex = None
        rec_profiles = []
        conf = "low"
        explanation = ""
        for i in range(count):
            off = 3 + i * REC_LEN
            if off + REC_LEN > len(raw):
                break
            addr = raw[off]
            r2, r3 = raw[off + 1 + 0x02], raw[off + 1 + 0x03]
            id_hex = f"{r2:02X} {r3:02X}"
            is_sp140a = (addr == SP140A_ADDR_7BIT and (r2, r3) == (0x14, 0x0A))
            responders.append({
                "addr_7bit": f"0x{addr:02X}",
                "addr_label": _hex_addr(addr),
                "part": "SP140A" if is_sp140a else None,
                "chip_id_hex": id_hex,
                "regs_02_03": id_hex,
            })
            if is_sp140a:
                detected_sensor = "SP140A"
                detected_family = "SP140A"
                detected_addr = _hex_addr(addr)
                chip_hex = id_hex
                rec_profiles = ["v006_sp140a", "v008_sp140a"]
                conf = "definitive"
                explanation = (
                    f"Definitive hardware match: SuperPix SP140A (regs 0x02/0x03 = {id_hex}) "
                    f"answered at {_hex_addr(addr)}. Use profile v006_sp140a or v008_sp140a."
                )
            elif addr == OV9732_ADDR_7BIT and detected_sensor == "UNKNOWN":
                detected_sensor = "OV9732 (likely)"
                detected_family = "OV9732"
                detected_addr = _hex_addr(addr)
                chip_hex = id_hex
                rec_profiles = ["v012_ov9732"]
                conf = "high"
                explanation = (
                    f"A sensor answered at {_hex_addr(addr)} (OV9732 address). "
                    "Use the 16-bit 0xA7 probe to verify chip ID 97 32."
                )

        if not responders:
            explanation = "No sensor answered the 8-bit I²C bus scan (0 responders)."
        elif detected_sensor == "UNKNOWN":
            explanation = f"Responders found ({', '.join(r['addr_label'] for r in responders)}), but ID did not match SP140A (14 0A)."

        return {
            "valid": True,
            "format_detected": "A6 (8-bit I²C fingerprint)",
            "sensor": detected_sensor,
            "family": detected_family,
            "recommended_profiles": rec_profiles,
            "confidence": conf,
            "i2c_address": detected_addr,
            "chip_id_hex": chip_hex,
            "responders": responders,
            "raw_length": len(raw),
            "raw_hex_preview": preview,
            "explanation": explanation,
        }

    # Layout 0xA5 0x01: 16-byte bitmap bus scan + first responder + regs 0x02/0x03
    if len(raw) >= 21 and raw[0] == 0xA5 and raw[1] == 0x01:
        hits = [a for a in range(128) if raw[2 + (a >> 3)] & (1 << (a & 7))]
        first_addr = raw[18]
        r2, r3 = raw[19], raw[20]
        chip_hex = f"{r2:02X} {r3:02X}"
        responders = [{"addr_7bit": f"0x{a:02X}", "addr_label": _hex_addr(a)} for a in hits]
        if SP140A_ADDR_7BIT in hits and first_addr == SP140A_ADDR_7BIT and (r2, r3) == (0x14, 0x0A):
            return {
                "valid": True,
                "format_detected": "A5 (I²C bus scan)",
                "sensor": "SP140A",
                "family": "SP140A",
                "recommended_profiles": ["v006_sp140a", "v008_sp140a"],
                "confidence": "definitive",
                "i2c_address": _hex_addr(SP140A_ADDR_7BIT),
                "chip_id_hex": chip_hex,
                "responders": responders,
                "raw_length": len(raw),
                "raw_hex_preview": preview,
                "explanation": "Bus scan ACK at 0x3C (bus 0x78) and regs 0x02/0x03 = 14 0A confirm SP140A.",
            }
        if OV9732_ADDR_7BIT in hits:
            return {
                "valid": True,
                "format_detected": "A5 (I²C bus scan)",
                "sensor": "OV9732 (likely)",
                "family": "OV9732",
                "recommended_profiles": ["v012_ov9732"],
                "confidence": "high",
                "i2c_address": _hex_addr(OV9732_ADDR_7BIT),
                "chip_id_hex": chip_hex,
                "responders": responders,
                "raw_length": len(raw),
                "raw_hex_preview": preview,
                "explanation": "Bus scan ACK at 0x36 (bus 0x6C) strongly indicates OV9732 (v012).",
            }
        if SP140A_ADDR_7BIT in hits:
            return {
                "valid": True,
                "format_detected": "A5 (I²C bus scan)",
                "sensor": "SP140A (likely)",
                "family": "SP140A",
                "recommended_profiles": ["v006_sp140a", "v008_sp140a"],
                "confidence": "high",
                "i2c_address": _hex_addr(SP140A_ADDR_7BIT),
                "chip_id_hex": chip_hex,
                "responders": responders,
                "raw_length": len(raw),
                "raw_hex_preview": preview,
                "explanation": f"Bus scan ACK at 0x3C (bus 0x78), regs 0x02/0x03 = {chip_hex}. Likely SP140A.",
            }
        return {
            "valid": True,
            "format_detected": "A5 (I²C bus scan)",
            "sensor": "UNKNOWN",
            "family": None,
            "recommended_profiles": [],
            "confidence": "low",
            "i2c_address": _hex_addr(hits[0]) if hits else None,
            "chip_id_hex": chip_hex,
            "responders": responders,
            "raw_length": len(raw),
            "raw_hex_preview": preview,
            "explanation": (
                "No sensor ACKed on the I²C bus." if not hits
                else f"Unexpected I²C address(es) responded: {', '.join(_hex_addr(a) for a in hits)}."
            ),
        }

    # Legacy 2-byte read (regs 0x02/0x03)
    if len(raw) == 2:
        pair = (raw[0], raw[1])
        chip_hex = f"{raw[0]:02X} {raw[1]:02X}"
        if pair == (0x14, 0x0A):
            return {
                "valid": True,
                "format_detected": "legacy_2byte (SP140A regs 0x02/0x03)",
                "sensor": "SP140A",
                "family": "SP140A",
                "recommended_profiles": ["v006_sp140a", "v008_sp140a"],
                "confidence": "definitive",
                "i2c_address": _hex_addr(SP140A_ADDR_7BIT),
                "chip_id_hex": chip_hex,
                "responders": [{"addr_7bit": "0x3C", "part": "SP140A", "chip_id_hex": chip_hex}],
                "raw_length": 2,
                "raw_hex_preview": chip_hex,
                "explanation": "Legacy 2-byte probe returned 14 0A — exact match for SP140A.",
            }
        if pair == (0x97, 0x32):
            return {
                "valid": True,
                "format_detected": "legacy_2byte (16-bit chip ID)",
                "sensor": "OV9732",
                "family": "OV9732",
                "recommended_profiles": ["v012_ov9732"],
                "confidence": "definitive",
                "i2c_address": _hex_addr(OV9732_ADDR_7BIT),
                "chip_id_hex": chip_hex,
                "responders": [{"addr_7bit": "0x36", "part": "OV9732", "chip_id_hex": chip_hex}],
                "raw_length": 2,
                "raw_hex_preview": chip_hex,
                "explanation": "Legacy 2-byte probe returned 97 32 — exact match for OV9732.",
            }
        if pair in ((0x00, 0x00), (0xFF, 0xFF)):
            return {
                "valid": True,
                "format_detected": "legacy_2byte (no response)",
                "sensor": "UNKNOWN",
                "family": None,
                "recommended_profiles": [],
                "confidence": "low",
                "i2c_address": None,
                "chip_id_hex": chip_hex,
                "responders": [],
                "raw_length": 2,
                "raw_hex_preview": chip_hex,
                "explanation": (
                    f"Legacy 2-byte probe returned {chip_hex} (NACK / bus idle at 0x3C). "
                    "Likely an OV9732 camera or disconnected sensor — run the 0xA7 16-bit scan."
                ),
            }
        return {
            "valid": True,
            "format_detected": "legacy_2byte (unknown ID)",
            "sensor": f"OTHER (0x{raw[0]:02X}{raw[1]:02X})",
            "family": None,
            "recommended_profiles": [],
            "confidence": "low",
            "i2c_address": None,
            "chip_id_hex": chip_hex,
            "responders": [],
            "raw_length": 2,
            "raw_hex_preview": chip_hex,
            "explanation": f"Unrecognized 2-byte sensor ID: {chip_hex}.",
        }

    return {
        "valid": False,
        "format_detected": "unrecognized",
        "sensor": "UNKNOWN",
        "family": None,
        "recommended_profiles": [],
        "confidence": "low",
        "i2c_address": None,
        "chip_id_hex": None,
        "responders": [],
        "raw_length": len(raw),
        "raw_hex_preview": preview,
        "explanation": (
            f"Unrecognized SENSOR.TXT format ({len(raw)} bytes, starts with "
            f"{' '.join(f'{b:02X}' for b in raw[:4])}). Expected A7 01, A6 01, A5 01, or 2 raw bytes."
        ),
    }


def analyze_media_batch(items: List[Tuple[str, bytes, Optional[float]]]) -> Dict[str, Any]:
    """Analyze a batch of (filename, bytes, optional_mtime) from uploads or an SD card."""
    files_report: List[Dict[str, Any]] = []
    sensor_result: Optional[Dict[str, Any]] = None
    mod_hints: List[str] = []
    counts = {
        "photos_total": 0,
        "stock_sp140a_exif": 0,
        "stock_ov9732_bare": 0,
        "stock_gpcv2237_exif": 0,
        "mod_v012_exif": 0,
        "resaved_or_edited": 0,
        "exif_fix_copy": 0,
        "avi_generalplus": 0,
        "other": 0,
    }
    dated_originals: List[Tuple[float, str, str]] = []  # (mtime, filename, family)
    families_seen = set()

    for name, raw, mtime in items:
        lower = name.lower()
        base = os.path.basename(lower)

        if base == "sensor.txt":
            sensor_result = decode_sensor_txt(raw)
            files_report.append({
                "filename": name,
                "type": "sensor_txt",
                "sensor": sensor_result["sensor"],
                "confidence": sensor_result["confidence"],
                "note": sensor_result["explanation"],
            })
        elif base in ("hacklog.txt", "studio.ini", "hack.ini"):
            txt = raw[:4096].decode("utf-8", errors="ignore")
            label = "STUDIO.INI" if base == "studio.ini" else ("HACK.INI" if base == "hack.ini" else "HACKLOG.TXT")
            if "Charmera Firmware Studio" in txt or base == "studio.ini":
                mod_hints.append(f"{label}: Charmera Firmware Studio config detected")
            elif base == "hack.ini":
                mod_hints.append("HACK.INI: custom firmware config detected (charmera-film-mods / charmera-ex)")
            elif "loaded" in txt.lower() or "hack" in txt.lower() or "target" in txt.lower():
                mod_hints.append(f"{label}: custom loader activity log found")
            files_report.append({
                "filename": name,
                "type": "config_or_log",
                "preview": txt[:240],
                "note": f"Found {label} on card (indicates custom firmware may have run).",
            })
        elif lower.endswith((".jpg", ".jpeg")):
            counts["photos_total"] += 1
            res = identify_photo_bytes(raw)
            kind = res.get("kind", "unknown")
            if kind in counts:
                counts[kind] += 1
            else:
                counts["other"] += 1
            fam = res.get("family")
            if res.get("is_camera_original") and fam:
                families_seen.add(fam)
                if mtime and mtime > 0:
                    dated_originals.append((mtime, name, fam))
            files_report.append({
                "filename": name,
                "type": "jpeg",
                "mtime": mtime,
                "kind": kind,
                "family": fam,
                "sensor": res.get("sensor"),
                "header_hex": res.get("header_hex"),
                "width": res.get("width"),
                "height": res.get("height"),
                "estimated_quality": res.get("estimated_quality"),
                "software": res.get("software"),
                "is_camera_original": res.get("is_camera_original"),
                "is_stock": res.get("is_stock"),
                "confidence": res.get("confidence"),
                "note": res.get("note"),
                "reasons": res.get("reasons", []),
            })
        elif lower.endswith(".avi"):
            res = identify_avi_bytes(raw)
            if res.get("is_generalplus"):
                counts["avi_generalplus"] += 1
            else:
                counts["other"] += 1
            files_report.append({
                "filename": name,
                "type": "avi",
                "is_generalplus": res.get("is_generalplus"),
                "packer": res.get("packer"),
                "confidence": res.get("confidence"),
                "note": res.get("note"),
            })

    # Synthesize unified verdict
    mixed_families = len(families_seen) > 1
    sensor = "UNKNOWN"
    family: Optional[str] = None
    recommended: List[str] = []
    confidence = "low"
    is_stock: Optional[bool] = None
    caveats: List[str] = []
    verdict = ""
    source = "none"

    if sensor_result and sensor_result.get("confidence") == "definitive":
        source = "sensor_txt"
        sensor = sensor_result["sensor"]
        family = sensor_result["family"]
        recommended = sensor_result["recommended_profiles"]
        confidence = "definitive"
        is_stock = (counts["mod_v012_exif"] == 0 and len(mod_hints) == 0)
        verdict = sensor_result["explanation"]
        if mixed_families:
            caveats.append("Mixed JPEG header families found on card, but SENSOR.TXT provides definitive hardware truth.")
    elif sensor_result and sensor_result.get("family") and sensor_result.get("confidence") == "high":
        source = "sensor_txt"
        sensor = sensor_result["sensor"]
        family = sensor_result["family"]
        recommended = sensor_result["recommended_profiles"]
        confidence = "high"
        is_stock = (counts["mod_v012_exif"] == 0 and len(mod_hints) == 0)
        verdict = sensor_result["explanation"]
    elif mixed_families:
        source = "photos_mixed"
        is_stock = False
        confidence = "low"
        if dated_originals:
            dated_originals.sort(key=lambda t: (t[0], t[1]))
            oldest_fam = dated_originals[0][2]
            family = oldest_fam
            sensor = oldest_fam
            recommended = ["v006_sp140a", "v008_sp140a"] if oldest_fam == "SP140A" else ["v012_ov9732"]
            verdict = (
                f"Mixed camera-original JPEG families detected (SP140A and OV9732 on the same card). "
                f"The oldest dated photo ({dated_originals[0][1]}) belongs to {oldest_fam} — "
                "usually the stock firmware before a flash."
            )
        else:
            verdict = (
                "Mixed camera-original JPEG families detected (SP140A and OV9732 on the same card). "
                "Could be from two cameras or a flash in between. Confirm with SENSOR.TXT."
            )
        caveats.append("Run an I²C SENSOR.TXT probe to be 100% certain before flashing.")
    elif "SP140A" in families_seen:
        source = "photos"
        sensor = "SP140A"
        family = "SP140A"
        recommended = ["v006_sp140a", "v008_sp140a"]
        n_ok = counts["stock_sp140a_exif"]
        confidence = "high" if n_ok >= 2 else "medium"
        is_stock = len(mod_hints) == 0
        verdict = (
            f"{n_ok} photo(s) match the exact 0x590 Generalplus/CBB3 EXIF header — "
            "SP140A camera (v006 or v008_test)."
        )
        caveats = [
            "A photo cannot tell v006 from v008_test (both drive SP140A).",
            "charmera-toolkit v0.21–v0.24 OV9732 ports also wrote this header.",
        ]
    elif "OV9732" in families_seen:
        source = "photos"
        sensor = "OV9732"
        family = "OV9732"
        recommended = ["v012_ov9732"]
        if counts["mod_v012_exif"] > 0:
            confidence = "high"
            is_stock = False
            verdict = (
                f"Detected {counts['mod_v012_exif']} EXIF-mod photo(s) (0x340 Kodak/Charmera) — "
                "camera is running modded v012 firmware (OV9732)."
            )
            caveats = ["Camera does not appear stock (custom EXIF mod header present)."]
        else:
            n_ok = counts["stock_ov9732_bare"]
            confidence = "medium"
            is_stock = len(mod_hints) == 0
            verdict = (
                f"{n_ok} photo(s) match the exact 0x270 bare GPEncoder header (no EXIF) — "
                "likely OmniVision OV9732 (v012, incl. Millennium II)."
            )
            caveats = [
                "At least one SP140A unit (charmera-ex#1) shipped without EXIF too.",
                "If live view freezes after flashing v012, use SENSOR.TXT to confirm the sensor.",
            ]
    elif "GPCV2237" in families_seen:
        source = "photos"
        sensor = "UNKNOWN (Generalplus GPCV2237_CardCam)"
        family = "GPCV2237"
        recommended = ["gpcv2237_1987_template", "millennium_template"]
        n_ok = counts["stock_gpcv2237_exif"]
        confidence = "high"
        is_stock = len(mod_hints) == 0
        verdict = (
            f"{n_ok} genuine camera-original photo(s) matched Generalplus GPCV2237_CardCam "
            "(1440×1080, GPEncoder, embedded EXIF thumbnail). This is a newer/alternate Generalplus "
            "revision distinct from 1987 v006/v008_test (CBB3) and v012 (bare 0x270)."
        )
        caveats = [
            "Do NOT flash 1987 v006/v008_test/v012 firmware onto a GPCV2237_CardCam camera without verifying hardware.",
            "Dump the camera's SPI flash and import it in the Millennium Profiler tab to safely map addresses.",
        ]
    elif counts["avi_generalplus"] > 0:
        source = "avi"
        sensor = "UNKNOWN (Generalplus confirmed)"
        confidence = "low"
        verdict = (
            f"Confirmed genuine Generalplus Charmera hardware via {counts['avi_generalplus']} AVI file(s), "
            "but AVI headers cannot tell SP140A vs OV9732. Upload a PICT*.JPG or SENSOR.TXT."
        )
    elif counts["resaved_or_edited"] > 0 or counts["exif_fix_copy"] > 0:
        source = "photos_invalid"
        confidence = "low"
        verdict = (
            "All uploaded JPEG files appear re-saved, edited, or EXIF-fixed. "
            "Please supply untouched PICT*.JPG originals directly from the camera's DCIM folder."
        )
    else:
        verdict = "No identifiable Charmera photos, AVIs, or SENSOR.TXT provided."

    if mod_hints:
        is_stock = False
        caveats.extend(mod_hints)

    return {
        "source": source,
        "sensor": sensor,
        "family": family,
        "recommended_profiles": recommended,
        "confidence": confidence,
        "is_stock": is_stock,
        "mixed_families": mixed_families,
        "verdict": verdict,
        "caveats": caveats,
        "counts": counts,
        "mod_hints": mod_hints,
        "sensor_txt": sensor_result,
        "files": files_report,
    }


def scan_camera_folder(path: Path | str, max_photos: int = 200) -> Dict[str, Any]:
    """Read-only scan of an SD card root or DCIM/photo folder (reads max 64 KiB per media file)."""
    path = Path(path)
    if not path.is_dir():
        raise FileNotFoundError(f"Directory not found: {path}")

    items: List[Tuple[str, bytes, Optional[float]]] = []
    # Check root diagnostic/config files (case-insensitive)
    try:
        for child in sorted(path.iterdir()):
            if child.is_file() and child.name.lower() in ("sensor.txt", "hacklog.txt", "studio.ini", "hack.ini"):
                try:
                    raw = child.read_bytes()[:65536]
                    items.append((child.name, raw, child.stat().st_mtime))
                except OSError:
                    pass
    except OSError:
        pass

    # If DCIM exists at card root, scan only DCIM/
    dcim = None
    try:
        for child in path.iterdir():
            if child.is_dir() and child.name.lower() == "dcim":
                dcim = child
                break
    except OSError:
        pass
    media_root = dcim or path

    candidates: List[Tuple[float, Path]] = []
    for root, dirs, files in os.walk(media_root):
        dirs.sort()
        for fn in sorted(files):
            if fn.startswith("."):
                continue
            low = fn.lower()
            if low.endswith((".jpg", ".jpeg", ".avi")):
                p = Path(root) / fn
                try:
                    candidates.append((p.stat().st_mtime, p))
                except OSError:
                    continue

    # Always preserve oldest and newest dated files if capped
    candidates.sort(key=lambda t: (t[0], str(t[1])))
    capped = False
    if len(candidates) > max_photos:
        capped = True
        half = max_photos // 2
        candidates = candidates[:half] + candidates[-(max_photos - half):]

    for mtime, p in candidates:
        try:
            with p.open("rb") as fh:
                raw = fh.read(HEADER_LIMIT)
            rel = str(p.relative_to(path))
            items.append((rel, raw, mtime))
        except OSError:
            continue

    report = analyze_media_batch(items)
    report["scanned_path"] = str(path)
    report["used_dcim"] = dcim is not None
    report["capped"] = capped
    return report


def _walk_usb_tree(nodes: List[Dict[str, Any]], out: List[Dict[str, Any]]) -> None:
    for node in nodes:
        name = str(node.get("_name") or "")
        vendor = str(node.get("manufacturer") or "")
        vid_raw = str(node.get("vendor_id") or "").lower()
        pid_raw = str(node.get("product_id") or "").lower()
        vid_m = re.search(r"0x([0-9a-f]{4})", vid_raw)
        pid_m = re.search(r"0x([0-9a-f]{4})", pid_raw)
        vid = vid_m.group(1) if vid_m else ""
        pid = pid_m.group(1) if pid_m else ""
        vid_pid = f"{vid}:{pid}" if (vid and pid) else ""
        blob = f"{name} {vendor}".lower()

        if vid_pid in BUILDWIN_CLONE_VID_PIDS:
            out.append({
                "name": name or "Unknown USB Device",
                "vendor": vendor or None,
                "vid_pid": vid_pid,
                "status": "incompatible_clone",
                "warning": BUILDWIN_CLONE_VID_PIDS[vid_pid],
            })
        elif vid in GENERALPLUS_VIDS or any(k in blob for k in GENERALPLUS_KEYWORDS):
            out.append({
                "name": name or "Generalplus USB Camera",
                "vendor": vendor or None,
                "vid_pid": vid_pid or None,
                "status": "generalplus_camera",
                "warning": None,
            })

        children = node.get("_items")
        if isinstance(children, list):
            _walk_usb_tree(children, out)


def _list_local_mount_points() -> List[Path]:
    """Return local (non-network) mounted volumes on macOS/Linux without touching stale SMB shares."""
    mounts: List[Path] = []
    if platform.system() == "Darwin":
        try:
            proc = subprocess.run(["mount"], capture_output=True, text=True, timeout=3)
            for line in proc.stdout.splitlines():
                m = re.match(r"^\S+ on (/Volumes/.+?) \(([^)]+)\)$", line)
                if not m:
                    continue
                mp, opts = m.group(1), m.group(2).lower()
                if any(fs in opts for fs in ("smbfs", "nfs", "afpfs", "webdav")):
                    continue
                p = Path(mp)
                if p.is_dir():
                    mounts.append(p)
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        for base in (Path("/media"), Path("/run/media")):
            if not base.is_dir():
                continue
            for p in base.rglob("*"):
                if p.is_dir() and (p / "DCIM").is_dir():
                    mounts.append(p)
    return mounts


def detect_connected_usb_cameras() -> Dict[str, Any]:
    """Inspect connected USB devices and local mounted SD/camera volumes (read-only)."""
    plat = platform.system()
    devices: List[Dict[str, Any]] = []
    note = ""

    if plat == "Darwin":
        try:
            proc = subprocess.run(
                ["system_profiler", "SPUSBDataType", "-json"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                payload = json.loads(proc.stdout)
                _walk_usb_tree(payload.get("SPUSBDataType", []), devices)
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            note = f"USB probe partial error: {exc}"
    elif plat == "Linux":
        try:
            proc = subprocess.run(["lsusb"], capture_output=True, text=True, timeout=5)
            for line in proc.stdout.splitlines():
                m = re.search(r"ID\s+([0-9a-fA-F]{4}):([0-9a-fA-F]{4})\s+(.*)", line)
                if not m:
                    continue
                vid, pid, desc = m.group(1).lower(), m.group(2).lower(), m.group(3).strip()
                vp = f"{vid}:{pid}"
                if vp in BUILDWIN_CLONE_VID_PIDS:
                    devices.append({
                        "name": desc,
                        "vendor": None,
                        "vid_pid": vp,
                        "status": "incompatible_clone",
                        "warning": BUILDWIN_CLONE_VID_PIDS[vp],
                    })
                elif vid in GENERALPLUS_VIDS or any(k in desc.lower() for k in GENERALPLUS_KEYWORDS):
                    devices.append({
                        "name": desc,
                        "vendor": None,
                        "vid_pid": vp,
                        "status": "generalplus_camera",
                        "warning": None,
                    })
        except (OSError, subprocess.SubprocessError) as exc:
            note = f"lsusb unavailable: {exc}"
    else:
        note = f"Automatic USB probing is best supported on macOS/Linux (host: {plat})."

    usb_cameras = [d for d in devices if d["status"] == "generalplus_camera"]
    clones = [d for d in devices if d["status"] == "incompatible_clone"]

    mounted_cards: List[Dict[str, Any]] = []
    for mp in _list_local_mount_points():
        try:
            entries = {c.name.lower() for c in mp.iterdir()}
        except OSError:
            continue
        if "dcim" in entries or "sensor.txt" in entries or "hacklog.txt" in entries or "studio.ini" in entries:
            try:
                scan = scan_camera_folder(mp, max_photos=100)
                mounted_cards.append({
                    "volume": str(mp),
                    "name": mp.name,
                    "report": scan,
                })
            except OSError:
                continue

    if not note:
        if clones:
            note = "WARNING: Detected incompatible Buildwin clone USB ID. Do NOT flash Generalplus firmware to it."
        elif usb_cameras or mounted_cards:
            note = f"Found {len(usb_cameras)} Generalplus USB device(s) and {len(mounted_cards)} candidate SD/camera volume(s)."
        else:
            note = (
                "No Charmera USB camera or mounted DCIM card detected. "
                "Connect the camera (USB mass storage) or insert its microSD card, then scan again."
            )

    return {
        "platform": plat,
        "usb_cameras": usb_cameras,
        "incompatible_clones": clones,
        "mounted_cards": mounted_cards,
        "note": note,
    }
