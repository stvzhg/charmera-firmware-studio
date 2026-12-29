"""Tests for hardware profiles and automatic dump profiler."""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from studio.profiles.profiler import extract_gp_resources, inspect_rom, map_profile_from_reference
from studio.profiles.registry import find_stock_rom, get_profile, load_profiles


def test_builtin_profiles_loaded():
    profiles = load_profiles(include_templates=True)
    for pid in ("v006_sp140a", "v008_sp140a", "v012_ov9732", "millennium_template"):
        assert pid in profiles
    assert profiles["millennium_template"]["status"] == "awaiting_dump"


@pytest.mark.parametrize("pid,expected_sensor,expected_gain", [
    ("v006_sp140a", "SP140A", 32),
    ("v008_sp140a", "SP140A", 32),
    ("v012_ov9732", "OV9732", 48),
])
def test_profile_matches_real_stock_rom(pid: str, expected_sensor: str, expected_gain: int):
    rom_path = find_stock_rom(pid)
    assert rom_path is not None, f"Missing local stock ROM for {pid}"
    rom = rom_path.read_bytes()
    prof = get_profile(pid)
    info = inspect_rom(rom)

    assert info["spii_ok"] is True
    assert info["sha1_fw"] == prof["sha1_fw"]
    assert prof["sensor"] == expected_sensor
    assert prof["gain_normal"] == expected_gain
    assert info["gp_resource_count"] >= 40
    assert info["uvc_patch_file_off"] == prof["uvc_patch_file_off"]
    assert info["quality_file_offs"] == prof["quality_file_offs"]

    # Check ID word at id_addr + 0x200
    got_id = struct.unpack_from("<I", rom, prof["id_addr"] + 0x200)[0]
    assert got_id == prof["id_word"]

    # Check loader prologue
    l_off = prof["loader_ram"] + 0x200
    assert rom[l_off:l_off + 8] == bytes.fromhex("10402de930d04de2")


def test_auto_profiler_maps_v006_from_v008():
    v006_path = find_stock_rom("v006_sp140a")
    v008_path = find_stock_rom("v008_sp140a")
    assert v006_path and v008_path

    mapped = map_profile_from_reference(
        target_rom=v006_path.read_bytes(),
        ref_rom=v008_path.read_bytes(),
        ref_profile=get_profile("v008_sp140a"),
        profile_id="v006_automap_test",
    )
    assert mapped["mapping_summary"]["missing"] == 0
    assert mapped["mapping_summary"]["ram_delta"] == -0xC0
    assert mapped["addr"]["MODE_CLAMP_DOWN"] == 0x1DC90
    assert mapped["addr"]["LOADER"] == 0x21618
    assert mapped["addr"]["LOADER_END"] == 0x216C4


def test_extract_gp_resources_from_v012(tmp_path: Path):
    v012_path = find_stock_rom("v012_ov9732")
    assert v012_path
    ext = extract_gp_resources(v012_path.read_bytes(), tmp_path, convert_frames=True)
    assert len(ext) > 35
    names = {e["name"] for e in ext}
    assert any("POWER_ON_LOGO" in n for n in names)
    assert (tmp_path / "FRAME_0_800x600.png").is_file()
    assert (tmp_path / "manifest.json").is_file()
