"""Cryptographic firmware fingerprint & compatibility checker for Kodak Charmera ROMs.

Computes multi-region SHA-1 / SHA-256 / SUM32 hashes, verifies structural invariants
(SPII header, ARM vector table, content-based SP140A/OV9732 sensor init tables,
loader/UVC patch state, flash-size SD safety), and returns a fail-closed verdict
comparing any user-provided .bin against known stock builds and target camera hardware.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional

HDR = 0x200
FIRMWARE_END = 0x169000
SOFTWARE_END = 0x170000
SAFE_EXT_END = 0x1E0000
FLASH_SIZE = 0x200000
CODE_START = 0x200
CODE_END = 0x100000
VEC_START = 0x200
VEC_END = 0x240
RESOURCE_BASE = 0x120000

LOADER_ORIG_PROLOGUE = bytes.fromhex("10402de930d04de2")
UVC_ORIG_BYTES = b"\x03\x00\x00\x1a"
UVC_PATCH_BYTES = b"\x00\x00\xa0\xe1"
ARM_VECTOR_SHA256 = "cf38b73deaf45d2c525aeba7778cae7d7924baed925fa535c2923f132eb659cd"

# Content-identifiable sensor init tables (offset-independent)
SP140A_TABLE_PREFIX = bytes.fromhex("fd002f1b")
SP140A_TABLE_LEN = 124
SP140A_TABLE_SHA256 = "aea3976bdf7ba2e747d8b56141f7ef0b4e3262481540dc2869457bc814fcb755"

OV9732_TABLE_PREFIX = bytes.fromhex("03010100000100000130000002300000")
OV9732_TABLE_LEN = 672
OV9732_TABLE_SHA256 = "718cf3a161fc9961fc79a1c8b5a1ba7016973818c6d634c9a0eef309265361d6"

BUILD_STRING_RE = re.compile(rb"JH5408\s+\d{8}")
COMPILE_DATE_RE = re.compile(rb"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}\s+20\d{2}")
JH_FILENAME_RE = re.compile(r"^JH_5408(\d{12})_([0-9A-Fa-f]{8})\.bin$")

KNOWN_STOCK_BUILDS: Dict[str, Dict[str, Any]] = {
    "v006_sp140a": {
        "display_name": "1987 Old (Wave 1) — v006 (Oct 14 2025)",
        "sensor": "SP140A",
        "source_tree": "v006",
        "fw_sha1": "d1f21227ab402bc842134070acc29a77041b4a63",
        "fw_sha256": "bffddd53d01a42725d63aa08dff5585433604a680a85520b23f3e176ae80f745",
        "software_sha256": "fe88e8de57e7b1ff1a0856127ee09a21fb3ce2dde2684662c533719b80adc5c8",
        "code_sha256": "297506be352e2efb0e9231936197c0798f2633dd27a005ae64a0b3ad547d33f6",
        "fw_sum32": 0x0852B369,
        "loader_file_off": 0x21618 + HDR,
        "stamp_file_off": 0x218C4,
        "uvc_patch_file_off": 0x22124,
        "known_full_sha256": {
            "75b911e9fc62cb3e4b461501916d1f1c336a28587296f03eba1f9d90cbc01082": "the-dumping-grounds clean 2 MiB dump",
            "cc3b4b2fd7eb71ba5a441decdc86984261fac8418ee3e105d7e2b3c38b7ea42f": "benbadio/keychain-camera-plus raw 2 MiB dump",
            "720ed0b65c91b149b0916498732b0ecf40227736ef5e3c126c487a7b5253436c": "Khimira/Project-Sirius raw 2 MiB dump",
        },
    },
    "v008_sp140a": {
        "display_name": "1987 Old (Wave 2) — v008_test (Nov 19 2025)",
        "sensor": "SP140A",
        "source_tree": "v008_test",
        "fw_sha1": "91499bd3bff3acde053cb8c8255a73cdeb6e3d33",
        "fw_sha256": "5b352e46f1f52175cb4da2278be8db32ecc36be4943424d58cfd8e2cc9c4386f",
        "software_sha256": None,
        "code_sha256": "8f9d8c7eb883765bb93d5c76469110cc500d1b15d5cbbd20f58fdddcef6359a8",
        "fw_sum32": 0x0852C329,
        "loader_file_off": 0x21624 + HDR,
        "stamp_file_off": 0x218D0,
        "uvc_patch_file_off": 0x22130,
        "known_full_sha256": {
            "5b352e46f1f52175cb4da2278be8db32ecc36be4943424d58cfd8e2cc9c4386f": "the-dumping-grounds 0x169000 update image",
        },
    },
    "v012_ov9732": {
        "display_name": "1987 New — v012 (Jan 12 2026)",
        "sensor": "OV9732",
        "source_tree": "v012",
        "fw_sha1": "2cc13517f5b88d3253f5cde7b5fcde9e43df5fce",
        "fw_sha256": "5c08c0e1ac6a6c458c7d071e39dbc667867310f6c9611f91919ae2ab8fc12a6f",
        "software_sha256": "c93c7b80a0c20b5ec1ec36c415b830172008b9a04b0253563e41c87ebaed3d66",
        "code_sha256": "6e0488e69715dd727b0361e197e59284f2ff0e616f746525d8ab377cb535656e",
        "fw_sum32": 0x0852E193,
        "loader_file_off": 0x21624 + HDR,
        "stamp_file_off": 0x218D0,
        "uvc_patch_file_off": 0x22130,
        "known_full_sha256": {
            "63e396846f949600c2c1881920860821f2fcd70a70ac79ca54eebaee4a0ccb1c": "the-dumping-grounds clean 2 MiB dump",
            "08a7d993996b93cf2468fe08d70a0e77d5e1a9d6ff16bf647f5c7a0edf5d85ce": "Original raw 2 MiB SPI read",
        },
    },
}

KNOWN_MODIFIED_SHA256 = {
    "23704722a192371387c69ce5317ab6c28177316e129b317d88db7b3438a95053": "charmera-more-pixel-filters modified v006 (not stock)",
    "9c3b2d389ec1968cae8a53c19f34be2d033b73114476443af90d1aabdeb8469f": "charmera-more-pixel-filters modified v012 (not stock)",
    "af8d0870607bc681ac1f5e858bb827a96255db41bbe9afb3578af33cf6e5cc0d": "charmera-more-pixel-filters bridge image (not stock)",
}


def _sum32(data: bytes) -> int:
    return sum(data) & 0xFFFFFFFF


def _scan_sensor_table(data: bytes) -> Dict[str, Any]:
    """Locate and cryptographically verify SP140A or OV9732 sensor init table anywhere in image."""
    idx = data.find(SP140A_TABLE_PREFIX)
    while idx >= 0:
        if idx + SP140A_TABLE_LEN <= len(data):
            h = hashlib.sha256(data[idx:idx + SP140A_TABLE_LEN]).hexdigest()
            if h == SP140A_TABLE_SHA256:
                return {
                    "sensor": "SP140A",
                    "offset": f"0x{idx:X}",
                    "length": SP140A_TABLE_LEN,
                    "sha256": h,
                    "verified": True,
                }
        idx = data.find(SP140A_TABLE_PREFIX, idx + 1)

    idx = data.find(OV9732_TABLE_PREFIX)
    while idx >= 0:
        if idx + OV9732_TABLE_LEN <= len(data):
            h = hashlib.sha256(data[idx:idx + OV9732_TABLE_LEN]).hexdigest()
            if h == OV9732_TABLE_SHA256:
                return {
                    "sensor": "OV9732",
                    "offset": f"0x{idx:X}",
                    "length": OV9732_TABLE_LEN,
                    "sha256": h,
                    "verified": True,
                }
        idx = data.find(OV9732_TABLE_PREFIX, idx + 1)

    return {
        "sensor": "UNKNOWN",
        "offset": None,
        "length": 0,
        "sha256": None,
        "verified": False,
    }


def _profile_sensor(profile_id: Optional[str]) -> Optional[str]:
    if not profile_id:
        return None
    if profile_id in KNOWN_STOCK_BUILDS:
        return KNOWN_STOCK_BUILDS[profile_id]["sensor"]
    low = profile_id.lower()
    if "sp140a" in low or "v006" in low or "v008" in low:
        return "SP140A"
    if "ov9732" in low or "v012" in low:
        return "OV9732"
    return None


def _normalize_sensor_family(sensor: Optional[str]) -> Optional[str]:
    if not sensor:
        return None
    up = sensor.upper()
    if "SP140A" in up:
        return "SP140A"
    if "OV9732" in up:
        return "OV9732"
    return None


def _add_check(checks: List[Dict[str, str]], label: str, state: str, detail: str) -> None:
    checks.append({"label": label, "state": state, "detail": detail})


def fingerprint_firmware_bytes(
    data: bytes,
    filename: str = "",
    target_profile_id: Optional[str] = None,
    detected_sensor: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute SHA fingerprints and compatibility verdict for a user-provided firmware image."""
    expected_sensor = detected_sensor
    size = len(data)
    sha256_full = hashlib.sha256(data).hexdigest()
    sha1_full = hashlib.sha1(data).hexdigest()
    sum32_full = _sum32(data)

    sha1_fw: Optional[str] = None
    sha256_fw: Optional[str] = None
    sha256_sw: Optional[str] = None
    sha256_code: Optional[str] = None
    sha256_vec: Optional[str] = None
    sum32_fw: Optional[int] = None

    if size >= FIRMWARE_END:
        fw_slice = data[:FIRMWARE_END]
        sha1_fw = hashlib.sha1(fw_slice).hexdigest()
        sha256_fw = hashlib.sha256(fw_slice).hexdigest()
        sum32_fw = _sum32(fw_slice)
    if size >= SOFTWARE_END:
        sha256_sw = hashlib.sha256(data[:SOFTWARE_END]).hexdigest()
    if size >= CODE_END:
        sha256_code = hashlib.sha256(data[CODE_START:CODE_END]).hexdigest()
    if size >= VEC_END:
        sha256_vec = hashlib.sha256(data[VEC_START:VEC_END]).hexdigest()

    checks: List[Dict[str, str]] = []
    warnings: List[str] = []

    spii_ok = size >= 4 and data[:4] == b"SPII"
    gp_ok = size >= RESOURCE_BASE + 4 and data[RESOURCE_BASE:RESOURCE_BASE + 4] == b"GP+\x00"
    vec_ok = (sha256_vec == ARM_VECTOR_SHA256) if sha256_vec else False
    sensor_tbl = _scan_sensor_table(data)

    build_m = BUILD_STRING_RE.search(data[:0x100000])
    build_str = build_m.group(0).decode("ascii", errors="ignore") if build_m else None
    date_m = COMPILE_DATE_RE.search(data[:0x100000])
    compile_date = date_m.group(0).decode("ascii", errors="ignore") if date_m else None
    stamp_218c4 = data[0x218C4:0x218C4 + 12].decode("ascii", errors="ignore") if size >= 0x218D0 else ""
    stamp_218d0 = data[0x218D0:0x218D0 + 12].decode("ascii", errors="ignore") if size >= 0x218DC else ""
    embedded_stamp = (
        stamp_218d0 if stamp_218d0.isdigit()
        else (stamp_218c4 if stamp_218c4.isdigit() else None)
    )

    # Check for incompatible Buildwin OR1K firmware or truncated/corrupt binary
    if size == 0x100000 and not spii_ok:
        _add_check(checks, "Flash Container", "fail", "1 MiB (0x100000 B) non-SPII image — looks like a Buildwin OR1K clone firmware.")
        return {
            "filename": filename,
            "size_bytes": size,
            "size_hex": f"0x{size:X}",
            "status": "incompatible_hardware",
            "verdict_title": "Incompatible Hardware (Likely Buildwin OR1K Clone)",
            "summary": "This 1 MiB image lacks the Generalplus SPII header and cannot be used on a Kodak Charmera (GPCV2247F).",
            "detected_profile_id": None,
            "detected_sensor": "UNKNOWN",
            "release_match": None,
            "safe_as_build_base": False,
            "safe_for_sd_root": False,
            "matches_target_profile": False if target_profile_id else None,
            "matches_detected_sensor": False if expected_sensor else None,
            "recommended_profile_id": None,
            "hashes": {
                "sha256_full": sha256_full,
                "sha1_full": sha1_full,
                "sum32_full": f"0x{sum32_full:08X}",
                "sha1_fw": None,
                "sha256_fw": None,
                "sha256_software": None,
                "sha256_code": None,
                "sha256_vector_table": None,
                "fw_sum32": None,
            },
            "sensor_table": sensor_tbl,
            "metadata": {"build_string": build_str, "compile_date": compile_date, "version_stamp": embedded_stamp},
            "checks": checks,
            "warnings": ["DO NOT flash this binary to a Generalplus Kodak Charmera."],
        }

    if not spii_ok or size < FIRMWARE_END:
        _add_check(
            checks,
            "Flash Container",
            "fail",
            f"Missing SPII header or truncated size ({size:,} B; need ≥ {FIRMWARE_END:,} B).",
        )
        return {
            "filename": filename,
            "size_bytes": size,
            "size_hex": f"0x{size:X}",
            "status": "corrupt",
            "verdict_title": "Invalid or Truncated Firmware File",
            "summary": "File is not a valid Generalplus SPII Kodak Charmera firmware image (too short or missing SPII magic).",
            "detected_profile_id": None,
            "detected_sensor": "UNKNOWN",
            "release_match": None,
            "safe_as_build_base": False,
            "safe_for_sd_root": False,
            "matches_target_profile": False if target_profile_id else None,
            "matches_detected_sensor": False if expected_sensor else None,
            "recommended_profile_id": None,
            "hashes": {
                "sha256_full": sha256_full,
                "sha1_full": sha1_full,
                "sum32_full": f"0x{sum32_full:08X}",
                "sha1_fw": sha1_fw,
                "sha256_fw": sha256_fw,
                "sha256_software": sha256_sw,
                "sha256_code": sha256_code,
                "sha256_vector_table": sha256_vec,
                "fw_sum32": f"0x{sum32_fw:08X}" if sum32_fw is not None else None,
            },
            "sensor_table": sensor_tbl,
            "metadata": {"build_string": build_str, "compile_date": compile_date, "version_stamp": embedded_stamp},
            "checks": checks,
            "warnings": ["Re-download or re-dump the firmware before building or flashing."],
        }

    # Basic valid SPII checks
    _add_check(checks, "SPII Header", "pass", "Valid Generalplus SPII magic at offset 0x000000.")
    _add_check(
        checks,
        "ARM Vector Table (0x200..0x240)",
        "pass" if vec_ok else "warn",
        f"Exact match ({ARM_VECTOR_SHA256[:12]}…)" if vec_ok else f"Differs from 1987 builds ({(sha256_vec or '')[:12]}…)",
    )
    _add_check(
        checks,
        "GP+ Resource Pack (0x120000)",
        "pass" if gp_ok else "warn",
        "GP+ magic present." if gp_ok else "GP+ magic missing at 0x120000.",
    )
    _add_check(
        checks,
        "Sensor Init Table",
        "pass" if sensor_tbl["verified"] else "warn",
        (
            f"Verified {sensor_tbl['sensor']} table @ {sensor_tbl['offset']} ({sensor_tbl['length']} B)"
            if sensor_tbl["verified"]
            else "No known 1987 SP140A/OV9732 sensor table matched."
        ),
    )

    # Size & SD-root safety check
    safe_for_sd_root = False
    if size == FIRMWARE_END:
        safe_for_sd_root = True
        _add_check(checks, "Image Size", "pass", f"0x169000 ({size:,} B) — safe SD card update size.")
    elif size == SAFE_EXT_END:
        safe_for_sd_root = False
        _add_check(checks, "Image Size", "warn", f"0x1E0000 ({size:,} B) — extended image up to calibration.")
        warnings.append("Studio always outputs 0x169000-byte SD update files for maximum safety.")
    elif size == FLASH_SIZE:
        safe_for_sd_root = False
        _add_check(checks, "Image Size", "warn", f"0x200000 ({size:,} B) — full 2 MiB SPI chip dump.")
        warnings.append(
            "DO NOT copy a raw 2 MiB (0x200000 B) dump directly onto an SD card root as JH_5408*.bin! "
            "The stock updater wraps the final 64 KiB erase around to 0x010000. Safe as a Studio compiler base."
        )
    else:
        _add_check(checks, "Image Size", "warn", f"Unusual size: 0x{size:X} ({size:,} B).")
        warnings.append(f"Non-standard file size ({size:,} B); expected 0x169000 or 0x200000 bytes.")

    # Verify JH_5408 filename SUM32 checksum if named as an SD update file
    if filename:
        fn_base = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        m = JH_FILENAME_RE.match(fn_base)
        if m:
            fn_sum = int(m.group(2), 16)
            if fn_sum == sum32_full:
                _add_check(checks, "Filename SUM32", "pass", f"Matches file contents (0x{fn_sum:08X}).")
            else:
                safe_for_sd_root = False
                _add_check(
                    checks,
                    "Filename SUM32",
                    "fail",
                    f"Mismatch: filename says 0x{fn_sum:08X}, file computes 0x{sum32_full:08X}.",
                )
                warnings.append("Filename SUM32 checksum does not match file contents — file may be corrupt or modified.")

    # Check known modified binaries first
    known_mod_label = KNOWN_MODIFIED_SHA256.get(sha256_full)
    # Check known stock builds by fw_sha1 / fw_sha256
    matched_pid: Optional[str] = None
    matched_info: Optional[Dict[str, Any]] = None
    variant_label: Optional[str] = None

    for pid, info in KNOWN_STOCK_BUILDS.items():
        if sha1_fw == info["fw_sha1"] and sha256_fw == info["fw_sha256"]:
            matched_pid = pid
            matched_info = info
            variant_label = info["known_full_sha256"].get(sha256_full)
            break

    # Detect loader.S / HACK.BIN / UVC modifications inside image
    has_loader_mod = False
    has_uvc_patch = False
    for pid, info in KNOWN_STOCK_BUILDS.items():
        lo = info["loader_file_off"]
        if lo + 8 <= size:
            prologue = data[lo:lo + 8]
            slot = data[lo:lo + 0xAC]
            if prologue != LOADER_ORIG_PROLOGUE and (b"HACK.BIN" in slot or b"STUDIO" in slot):
                has_loader_mod = True
                break
    for pid, info in KNOWN_STOCK_BUILDS.items():
        uo = info["uvc_patch_file_off"]
        if uo + 4 <= size and data[uo:uo + 4] == UVC_PATCH_BYTES and matched_pid is None:
            has_uvc_patch = True

    tail_has_data = False
    if size > SOFTWARE_END:
        tail = data[SOFTWARE_END:]
        tail_has_data = any(b != 0xFF for b in tail)

    # Determine status & safety verdict
    status = "unknown_generalplus"
    verdict_title = "Unknown Generalplus SPII Firmware"
    summary = ""
    safe_as_build_base = False
    detected_sensor = sensor_tbl["sensor"]

    if known_mod_label:
        status = "modified_firmware"
        verdict_title = "Known Modified Community Firmware (Not Stock)"
        summary = f"Matched known modified binary: {known_mod_label}. Use a clean stock ROM as the Studio build base."
        safe_for_sd_root = False
        warnings.append("Supply an unmodified factory stock firmware image as the compiler base.")
        _add_check(checks, "Stock Fingerprint", "fail", known_mod_label)
    elif matched_pid and matched_info:
        detected_sensor = matched_info["sensor"]
        if variant_label:
            status = "exact_stock_match"
            verdict_title = f"Verified Stock Match: {matched_info['display_name']}"
            summary = f"Exact cryptographic match ({variant_label}). Safe to use as the Studio compiler base for {matched_pid}."
            _add_check(checks, "Stock Fingerprint", "pass", f"{matched_pid} — {variant_label}")
        elif size == FLASH_SIZE and tail_has_data:
            status = "clean_variant_raw_dump"
            verdict_title = f"Verified Raw Stock Dump: {matched_info['display_name']}"
            summary = (
                f"Firmware region (0x000000–0x168FFF) matches factory {matched_pid} SHA-1 & SHA-256 exactly. "
                "The upper region (0x170000–0x1FFFFF) contains camera-specific settings/calibration data — safe as a Studio base."
            )
            _add_check(checks, "Stock Fingerprint", "pass", f"0..0x168FFF exact match for {matched_pid} (raw dump tail preserved).")
        else:
            status = "exact_stock_match"
            verdict_title = f"Verified Stock Match: {matched_info['display_name']}"
            summary = f"Firmware region (0x000000–0x168FFF) matches factory {matched_pid} SHA-1 & SHA-256 exactly."
            _add_check(checks, "Stock Fingerprint", "pass", f"0..0x168FFF exact match for {matched_pid}.")
        safe_as_build_base = True
    elif has_loader_mod or has_uvc_patch or (sensor_tbl["verified"] and vec_ok):
        status = "modified_firmware"
        verdict_title = "Modified / Already-Patched Firmware (Not Stock)"
        parts = []
        if has_loader_mod:
            parts.append("HACK.BIN SD-loader installed")
        if has_uvc_patch:
            parts.append("UVC webcam patch applied")
        if not parts:
            parts.append(f"code region differs from known factory {sensor_tbl['sensor']} builds")
        summary = (
            f"Valid {sensor_tbl['sensor']} Generalplus image, but modified ({', '.join(parts)}). "
            "Do not re-patch a modified image — supply a clean factory stock ROM as the Studio build base."
        )
        safe_for_sd_root = False if has_loader_mod else safe_for_sd_root
        warnings.append("Not an unmodified stock dump (" + ", ".join(parts) + ").")
        _add_check(checks, "Stock Fingerprint", "fail", "Modified: " + ", ".join(parts))
    else:
        summary = (
            "Valid SPII container, but does not match known 1987 builds (v006, v008_test, v012). "
            "If this is a Millennium / Millennium II dump, import it in the Millennium Profiler tab!"
        )
        safe_as_build_base = False
        safe_for_sd_root = False
        warnings.append("Unknown firmware revision — use the Millennium Profiler to map and inspect it before building.")
        _add_check(checks, "Stock Fingerprint", "warn", "No exact match in v006/v008_test/v012 catalog.")

    # Cross-check against selected target profile
    matches_target: Optional[bool] = None
    if target_profile_id:
        tgt_sensor = _profile_sensor(target_profile_id)
        if matched_pid:
            if matched_pid == target_profile_id:
                matches_target = True
                _add_check(checks, "Target Profile Match", "pass", f"Matches selected target {target_profile_id}.")
            else:
                matches_target = False
                if tgt_sensor and detected_sensor != tgt_sensor:
                    msg = (
                        f"CRITICAL SENSOR MISMATCH: Firmware is {matched_pid} ({detected_sensor}), "
                        f"but target profile is {target_profile_id} ({tgt_sensor})!"
                    )
                    _add_check(checks, "Target Profile Match", "fail", msg)
                    warnings.insert(0, msg)
                else:
                    msg = f"Version mismatch: firmware is {matched_pid}, but target profile is {target_profile_id}."
                    _add_check(checks, "Target Profile Match", "fail", msg)
                    warnings.append(msg)
        else:
            matches_target = False
            _add_check(checks, "Target Profile Match", "fail", f"Cannot confirm match for {target_profile_id}.")

    # Cross-check against detected camera sensor
    matches_sensor: Optional[bool] = None
    norm_det_sensor = _normalize_sensor_family(detected_sensor)
    norm_cam_sensor = _normalize_sensor_family(expected_sensor)
    if norm_cam_sensor:
        if norm_det_sensor == norm_cam_sensor:
            matches_sensor = True
            _add_check(checks, "Camera Sensor Match", "pass", f"Matches detected camera sensor ({norm_cam_sensor}).")
        elif norm_det_sensor:
            matches_sensor = False
            msg = (
                f"SENSOR MISMATCH: This firmware drives {norm_det_sensor}, "
                f"but your detected camera has {norm_cam_sensor}. Flashing it will freeze live view!"
            )
            _add_check(checks, "Camera Sensor Match", "fail", msg)
            warnings.insert(0, msg)
        else:
            matches_sensor = None

    return {
        "filename": filename,
        "size_bytes": size,
        "size_hex": f"0x{size:X}",
        "status": status,
        "verdict_title": verdict_title,
        "summary": summary,
        "detected_profile_id": matched_pid,
        "detected_sensor": detected_sensor,
        "recommended_profile_id": matched_pid,
        "release_match": {
            "profile_id": matched_pid,
            "display_name": matched_info["display_name"],
            "source_tree": matched_info["source_tree"],
            "variant": variant_label or ("raw 2 MiB dump" if tail_has_data else "stock firmware"),
        } if matched_pid and matched_info else None,
        "safe_as_build_base": safe_as_build_base,
        "safe_for_sd_root": safe_for_sd_root,
        "matches_target_profile": matches_target,
        "matches_detected_sensor": matches_sensor,
        "hashes": {
            "sha256_full": sha256_full,
            "sha1_full": sha1_full,
            "sum32_full": f"0x{sum32_full:08X}",
            "sha1_fw": sha1_fw,
            "sha256_fw": sha256_fw,
            "sha256_software": sha256_sw,
            "sha256_code": sha256_code,
            "sha256_vector_table": sha256_vec,
            "fw_sum32": f"0x{sum32_fw:08X}" if sum32_fw is not None else None,
        },
        "sensor_table": sensor_tbl,
        "metadata": {
            "build_string": build_str,
            "compile_date": compile_date,
            "version_stamp": embedded_stamp,
            "has_loader_mod": has_loader_mod,
            "has_uvc_patch": has_uvc_patch,
            "has_calibration_tail": tail_has_data,
        },
        "checks": checks,
        "warnings": warnings,
    }
