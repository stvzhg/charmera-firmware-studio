"""Tests for camera version detection (photo/AVI/SENSOR.TXT/USB/folder) & firmware fingerprinting."""
from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from studio.camera_detect import (
    analyze_media_batch,
    decode_sensor_txt,
    detect_connected_usb_cameras,
    scan_camera_folder,
)
from studio.fingerprint import (
    ARM_VECTOR_SHA256,
    OV9732_TABLE_SHA256,
    SP140A_TABLE_SHA256,
    fingerprint_firmware_bytes,
)
from studio.photo_id import (
    AVI_PACKER_SIG,
    BARE_HEADER_LEN,
    EXIF_MOD_HEADER_LEN,
    IJG_LUMINANCE,
    STILL_HEADER_LEN,
    ZIGZAG,
    identify_avi_bytes,
    identify_photo_bytes,
)
from studio.profiles.registry import find_stock_rom
from studio.server import app


# --- Helpers to build exact synthetic JPEG headers ---------------------------------------------------------------

def _seg(marker: int, payload: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(payload) + 2) + payload


def _make_dqt(table_id: int, quality: int = 85) -> bytes:
    scale = 5000 // quality if quality < 50 else 200 - quality * 2
    nat = [max(1, min(255, (v * scale + 50) // 100)) for v in IJG_LUMINANCE]
    zz = bytes(nat[ZIGZAG[k]] for k in range(64))
    return _seg(0xDB, bytes([table_id]) + zz)


def _make_tiff_exif(make: str = "", model: str = "", software: str = "") -> bytes:
    entries = []
    strings = bytearray()
    tags = []
    if make:
        tags.append((0x010F, make.encode("ascii") + b"\x00"))
    if model:
        tags.append((0x0110, model.encode("ascii") + b"\x00"))
    if software:
        tags.append((0x0131, software.encode("ascii") + b"\x00"))

    ifd_start = 8
    data_start = ifd_start + 2 + len(tags) * 12 + 4
    for tag, raw in tags:
        if len(raw) <= 4:
            val_field = raw.ljust(4, b"\x00")
        else:
            val_field = struct.pack("<I", data_start + len(strings))
            strings.extend(raw)
        entries.append(struct.pack("<HHI", tag, 2, len(raw)) + val_field)
    tiff = b"II" + struct.pack("<HI", 42, ifd_start) + struct.pack("<H", len(tags)) + b"".join(entries) + b"\x00\x00\x00\x00" + bytes(strings)
    return b"Exif\x00\x00" + tiff


def _make_sof0(w: int = 1440, h: int = 1080) -> bytes:
    return _seg(0xC0, struct.pack(">BHHB", 8, h, w, 3) + b"\x01\x21\x00\x02\x11\x01\x03\x11\x01")


def _pad_app1(exif_payload: bytes, target_total_len: int) -> bytes:
    """Build an APP1 segment whose total byte length (incl FF E1 + len) equals target_total_len."""
    payload_len = target_total_len - 4
    assert len(exif_payload) <= payload_len
    return _seg(0xE1, exif_payload + b"\x00" * (payload_len - len(exif_payload)))


def make_synthetic_sp140a_jpg(quality: int = 85) -> bytes:
    base = (
        b"\xff\xd8"
        + _make_sof0()
        + _seg(0xFE, b"GPEncoder      ")
        + _make_dqt(0, quality)
        + _make_dqt(1, quality)
        + _seg(0xDD, b"\x00\x00")
        + _seg(0xC4, b"\x00" * 28)
        + _seg(0xC4, b"\x10" * 64)
        + _seg(0xC4, b"\x01" * 28)
        + _seg(0xC4, b"\x11" * 64)
    )
    sos = _seg(0xDA, bytes.fromhex("03010002110311003f00"))
    app1_total = STILL_HEADER_LEN - len(base) - len(sos)
    exif = _make_tiff_exif("Generalplus", "CBB3", "20150615")
    hdr = base + _pad_app1(exif, app1_total) + sos
    assert len(hdr) == STILL_HEADER_LEN
    return hdr + b"\x00\x11\x22\xff\xd9"


def make_synthetic_ov9732_bare_jpg(quality: int = 85) -> bytes:
    base = (
        b"\xff\xd8"
        + _make_sof0()
        + _seg(0xFE, b"GPEncoder")
        + _make_dqt(0, quality)
        + _make_dqt(1, quality)
        + _seg(0xDD, b"\x00\x00")
        + _seg(0xC4, b"\x00" * 28)
        + _seg(0xC4, b"\x10" * 64)
        + _seg(0xC4, b"\x01" * 28)
        + _seg(0xC4, b"\x11" * 64)
    )
    sos = _seg(0xDA, bytes.fromhex("03010002110311003f00"))
    # Pad last DHT so exact header length matches 0x270
    delta = BARE_HEADER_LEN - (len(base) + len(sos))
    assert delta >= 0
    base = (
        b"\xff\xd8"
        + _make_sof0()
        + _seg(0xFE, b"GPEncoder")
        + _make_dqt(0, quality)
        + _make_dqt(1, quality)
        + _seg(0xDD, b"\x00\x00")
        + _seg(0xC4, b"\x00" * 28)
        + _seg(0xC4, b"\x10" * 64)
        + _seg(0xC4, b"\x01" * 28)
        + _seg(0xC4, b"\x11" * (64 + delta))
    )
    hdr = base + sos
    assert len(hdr) == BARE_HEADER_LEN
    return hdr + b"\x00\x11\x22\xff\xd9"


def make_synthetic_mod_v012_exif_jpg() -> bytes:
    bare = make_synthetic_ov9732_bare_jpg()
    # Replace SOI with SOI + 0xD0-byte APP1 (total = 0x270 + 0xD0 = 0x340)
    exif = _make_tiff_exif("Kodak", "Charmera", "charmera-ex v0.26")
    app1 = _pad_app1(exif, 0xD0)
    out = b"\xff\xd8" + app1 + bare[2:]
    assert out.index(b"\xff\xda") + 14 == EXIF_MOD_HEADER_LEN
    return out


def make_synthetic_resaved_jpg() -> bytes:
    return (
        b"\xff\xd8"
        + _seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
        + _make_sof0()
        + _make_dqt(0, 90)
        + _make_dqt(1, 90)
        + _seg(0xC4, b"\x00" * 16) * 4
        + _seg(0xDA, bytes.fromhex("03010002110311003f00"))
        + b"\xaa\xff\xd9"
    )


# --- 1. photo_id tests -------------------------------------------------------------------------------------------

def test_photo_id_exact_templates_and_rejection():
    sp = identify_photo_bytes(make_synthetic_sp140a_jpg(quality=85))
    assert sp["kind"] == "stock_sp140a_exif"
    assert sp["sensor"] == "SP140A"
    assert sp["confidence"] == "high"
    assert sp["is_camera_original"] is True
    assert sp["estimated_quality"] == 85

    # Genuine Generalplus GPCV2237_CardCam original (SOI->APP1(thumb)->SOF0->COM->...->SOS, no Software tag)
    bare98 = make_synthetic_ov9732_bare_jpg(quality=98)
    gp2237_exif = _make_tiff_exif("Generalplus", "GPCV2237_CardCam", None)
    gp2237_jpg = b"\xff\xd8" + _pad_app1(gp2237_exif, 0x2000) + bare98[2:]
    gp2237 = identify_photo_bytes(gp2237_jpg)
    assert gp2237["kind"] == "stock_gpcv2237_exif"
    assert gp2237["family"] == "GPCV2237"
    assert gp2237["is_camera_original"] is True
    assert gp2237["is_stock"] is True
    assert gp2237["confidence"] == "high"
    assert "gpcv2237_1987_template" in gp2237["recommended_profiles"]

    ov = identify_photo_bytes(make_synthetic_ov9732_bare_jpg(quality=92))
    assert ov["kind"] == "stock_ov9732_bare"
    assert ov["sensor"] == "OV9732"
    assert ov["confidence"] == "medium"
    assert ov["estimated_quality"] == 92
    assert any("charmera-ex#1" in c for c in ov["caveats"])

    mod = identify_photo_bytes(make_synthetic_mod_v012_exif_jpg())
    assert mod["kind"] == "mod_v012_exif"
    assert mod["sensor"] == "OV9732"
    assert mod["is_stock"] is False
    assert mod["software"] == "charmera-ex v0.26"

    resaved = identify_photo_bytes(make_synthetic_resaved_jpg())
    assert resaved["kind"] == "resaved_or_edited"
    assert resaved["is_camera_original"] is False
    assert resaved["sensor"] == "UNKNOWN"

    avi = identify_avi_bytes(b"RIFF\x00\x10\x00\x00AVI JUNK\x30\x00\x00\x00" + AVI_PACKER_SIG)
    assert avi["valid_avi"] is True
    assert avi["is_generalplus"] is True


# --- 2. camera_detect tests --------------------------------------------------------------------------------------

def test_decode_sensor_txt_all_layouts():
    # A7 16-bit OV9732 (0x36, regs 0x300A/B = 97 32)
    w1 = bytearray([0xFF] * 32)
    w1[0x0A], w1[0x0B], w1[0x0C] = 0x97, 0x32, 0x00
    w2 = bytes([0xFF] * 16)
    a7 = bytes([0xA7, 0x01, 0x01, 0x36]) + bytes(w1) + w2
    r_a7 = decode_sensor_txt(a7)
    assert r_a7["sensor"] == "OV9732"
    assert r_a7["confidence"] == "definitive"
    assert r_a7["recommended_profiles"] == ["v012_ov9732"]

    # A6 8-bit SP140A (0x3C, regs 0x02/0x03 = 14 0A)
    regs8 = bytearray([0x00] * 48)
    regs8[0x02], regs8[0x03] = 0x14, 0x0A
    a6 = bytes([0xA6, 0x01, 0x01, 0x3C]) + bytes(regs8)
    r_a6 = decode_sensor_txt(a6)
    assert r_a6["sensor"] == "SP140A"
    assert r_a6["confidence"] == "definitive"
    assert "v006_sp140a" in r_a6["recommended_profiles"]

    # A5 bus scan ACK at 0x36
    bmap = bytearray(16)
    bmap[0x36 >> 3] |= 1 << (0x36 & 7)
    a5 = bytes([0xA5, 0x01]) + bytes(bmap) + bytes([0x36, 0xFF, 0xFF])
    r_a5 = decode_sensor_txt(a5)
    assert r_a5["family"] == "OV9732"
    assert r_a5["confidence"] == "high"

    # Legacy 2-byte
    assert decode_sensor_txt(bytes([0x14, 0x0A]))["sensor"] == "SP140A"
    assert decode_sensor_txt(bytes([0x97, 0x32]))["sensor"] == "OV9732"
    assert decode_sensor_txt(bytes([0xFF, 0xFF]))["sensor"] == "UNKNOWN"


def test_scan_camera_folder_mixed_and_sensor_override(tmp_path: Path):
    dcim = tmp_path / "DCIM" / "100MEDIA"
    dcim.mkdir(parents=True)
    p1 = dcim / "PICT0001.JPG"
    p2 = dcim / "PICT0002.JPG"
    p1.write_bytes(make_synthetic_sp140a_jpg())
    p2.write_bytes(make_synthetic_ov9732_bare_jpg())
    os.utime(p1, (1700000000, 1700000000))  # oldest: SP140A
    os.utime(p2, (1700005000, 1700005000))  # newer: OV9732

    mixed = scan_camera_folder(tmp_path)
    assert mixed["mixed_families"] is True
    assert mixed["sensor"] == "SP140A"  # oldest dated photo wins
    assert mixed["confidence"] == "low"

    # Adding definitive SENSOR.TXT overrides mixed photos
    w1 = bytearray([0xFF] * 32)
    w1[0x0A], w1[0x0B] = 0x97, 0x32
    (tmp_path / "SENSOR.TXT").write_bytes(bytes([0xA7, 0x01, 0x01, 0x36]) + bytes(w1) + bytes([0xFF] * 16))
    overridden = scan_camera_folder(tmp_path)
    assert overridden["sensor"] == "OV9732"
    assert overridden["confidence"] == "definitive"
    assert overridden["source"] == "sensor_txt"


def test_detect_connected_usb_cameras_mocked():
    fake_usb = {
        "SPUSBDataType": [
            {
                "_name": "USB 3.1 Bus",
                "_items": [
                    {"_name": "GENPLUS USB-MSDC DISK A", "vendor_id": "0x1b3f", "product_id": "0x2008"},
                    {"_name": "Generic Clone Cam", "vendor_id": "0x0219", "product_id": "0x3280"},
                ],
            }
        ]
    }
    mock_proc = MagicMock(returncode=0, stdout=json.dumps(fake_usb))
    with patch("studio.camera_detect.platform.system", return_value="Darwin"), \
         patch("studio.camera_detect.subprocess.run", return_value=mock_proc), \
         patch("studio.camera_detect._list_local_mount_points", return_value=[]):
        res = detect_connected_usb_cameras()
    assert len(res["usb_cameras"]) == 1
    assert len(res["incompatible_clones"]) == 1
    assert "0219:3280" in res["incompatible_clones"][0]["vid_pid"]


# --- 3. fingerprint tests ----------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "profile_id,expected_sensor,expected_table_sha,expected_sd_safe",
    [
        ("v006_sp140a", "SP140A", SP140A_TABLE_SHA256, False),   # 2 MiB dump
        ("v008_sp140a", "SP140A", SP140A_TABLE_SHA256, True),    # 0x169000 update image
        ("v012_ov9732", "OV9732", OV9732_TABLE_SHA256, False),   # 2 MiB dump
    ],
)
def test_fingerprint_real_stock_roms(profile_id, expected_sensor, expected_table_sha, expected_sd_safe):
    rom_p = find_stock_rom(profile_id)
    if not rom_p:
        pytest.skip(f"Stock ROM for {profile_id} not available locally")
    raw = rom_p.read_bytes()
    rep = fingerprint_firmware_bytes(raw, filename=rom_p.name, target_profile_id=profile_id)
    assert rep["status"] == "exact_stock_match"
    assert rep["detected_profile_id"] == profile_id
    assert rep["detected_sensor"] == expected_sensor
    assert rep["hashes"]["sha256_vector_table"] == ARM_VECTOR_SHA256
    assert rep["sensor_table"]["verified"] is True
    assert rep["sensor_table"]["sha256"] == expected_table_sha
    assert rep["safe_as_build_base"] is True
    assert rep["safe_for_sd_root"] is expected_sd_safe
    assert rep["matches_target_profile"] is True


def test_fingerprint_raw_tail_and_mismatch_and_rejection():
    v012_p = find_stock_rom("v012_ov9732")
    if not v012_p:
        pytest.skip("v012 ROM not available locally")
    raw = bytearray(v012_p.read_bytes())

    # Raw 2 MiB dump with user settings/calibration in 0x170000..0x200000
    raw_tail = bytearray(raw)
    raw_tail[0x170000] = 0x42
    rep_tail = fingerprint_firmware_bytes(bytes(raw_tail), filename="my_dump.bin", target_profile_id="v012_ov9732")
    assert rep_tail["status"] == "clean_variant_raw_dump"
    assert rep_tail["safe_as_build_base"] is True
    assert rep_tail["safe_for_sd_root"] is False

    # Cross-sensor mismatch against target profile & detected camera
    rep_mismatch = fingerprint_firmware_bytes(
        bytes(raw),
        filename="v012.bin",
        target_profile_id="v006_sp140a",
        detected_sensor="SP140A",
    )
    assert rep_mismatch["matches_target_profile"] is False
    assert rep_mismatch["matches_detected_sensor"] is False
    assert any("MISMATCH" in w for w in rep_mismatch["warnings"])

    # Modified firmware (1 byte flipped in code region)
    mod = bytearray(raw)
    mod[0x1000] ^= 0xFF
    rep_mod = fingerprint_firmware_bytes(bytes(mod), filename="mod.bin")
    assert rep_mod["status"] == "modified_firmware"
    assert rep_mod["safe_as_build_base"] is False

    # Buildwin 1 MiB non-SPII
    rep_bw = fingerprint_firmware_bytes(b"\x00" * 0x100000, filename="clone.bin")
    assert rep_bw["status"] == "incompatible_hardware"
    assert rep_bw["safe_as_build_base"] is False

    # Corrupt short file
    rep_bad = fingerprint_firmware_bytes(b"NOT_FW", filename="bad.bin")
    assert rep_bad["status"] == "corrupt"
    assert rep_bad["safe_as_build_base"] is False


# --- 4. API integration tests ------------------------------------------------------------------------------------

def test_api_detect_and_staged_build():
    client = TestClient(app)

    r_photo = client.post(
        "/api/detect/photo",
        files=[("files", ("PICT0001.JPG", make_synthetic_sp140a_jpg(), "image/jpeg"))],
    )
    assert r_photo.status_code == 200
    assert r_photo.json()["sensor"] == "SP140A"

    r_st = client.post(
        "/api/detect/sensor-txt",
        files={"file": ("SENSOR.TXT", bytes([0x14, 0x0A]), "application/octet-stream")},
    )
    assert r_st.status_code == 200
    assert r_st.json()["sensor"] == "SP140A"
    assert r_st.json()["confidence"] == "definitive"

    v012_p = find_stock_rom("v012_ov9732")
    if not v012_p:
        pytest.skip("v012 ROM not available locally")

    r_fp = client.post(
        "/api/firmware/fingerprint",
        files={"file": (v012_p.name, v012_p.read_bytes(), "application/octet-stream")},
        data={"target_profile_id": "v012_ov9732", "stage_for_build": "true"},
    )
    assert r_fp.status_code == 200
    fp = r_fp.json()
    assert fp["safe_as_build_base"] is True
    assert fp["uploaded_rom_id"]

    # Reject build when uploaded ROM mismatches target profile
    r_bad_build = client.post(
        "/api/build",
        json={"profile_id": "v006_sp140a", "uploaded_rom_id": fp["uploaded_rom_id"]},
    )
    assert r_bad_build.status_code == 400

    # Succeed when uploaded ROM matches target profile
    r_ok_build = client.post(
        "/api/build",
        json={"profile_id": "v012_ov9732", "uploaded_rom_id": fp["uploaded_rom_id"]},
    )
    assert r_ok_build.status_code == 200
    manifest = r_ok_build.json()["builds"][0]["manifest"]
    assert manifest["base_firmware_fingerprint"]["status"] == "exact_stock_match"


# --- 5. CLI tests ------------------------------------------------------------------------------------------------

def test_cli_fingerprint_exit_codes():
    v012_p = find_stock_rom("v012_ov9732")
    if not v012_p:
        pytest.skip("v012 ROM not available locally")
    ok = subprocess.run(
        [sys.executable, "-m", "studio.cli", "fingerprint", str(v012_p), "--target", "v012_ov9732"],
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0
    assert "exact_stock_match" in ok.stdout

    bad = subprocess.run(
        [sys.executable, "-m", "studio.cli", "fingerprint", str(v012_p), "--target", "v006_sp140a"],
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 1


def test_register_profile_stock_rom_persists_and_reuses(tmp_path: Path, monkeypatch):
    v012_p = find_stock_rom("v012_ov9732")
    if not v012_p:
        pytest.skip("v012 ROM not available locally")

    monkeypatch.setenv("CHARMERA_DATA_DIR", str(tmp_path))
    client = TestClient(app)

    # Wrong profile must be rejected
    r_wrong = client.post(
        "/api/profiles/v006_sp140a/stock-rom",
        files={"file": (v012_p.name, v012_p.read_bytes(), "application/octet-stream")},
    )
    assert r_wrong.status_code == 400

    # Matching profile saves & persists to stock_paths.json
    r_ok = client.post(
        "/api/profiles/v012_ov9732/stock-rom",
        files={"file": (v012_p.name, v012_p.read_bytes(), "application/octet-stream")},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["has_local_stock"] is True
    assert Path(body["stock_rom_path"]).is_file()
    assert (tmp_path / "stock_paths.json").is_file()

    # /api/profiles now reports has_local_stock=True and stock_rom_path
    profs = {p["id"]: p for p in client.get("/api/profiles").json()["profiles"]}
    assert profs["v012_ov9732"]["has_local_stock"] is True
    assert profs["v012_ov9732"]["stock_rom_path"] == body["stock_rom_path"]
