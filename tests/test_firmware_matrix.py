"""End-to-end compile + 6-stage Unicorn emulator verification matrix across all 1987 targets."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from studio.compiler import BuildConfig, compile_build
from studio.verifier import verify_build

HAS_ARM_GCC = shutil.which("arm-none-eabi-gcc") is not None or Path("/opt/homebrew/bin/arm-none-eabi-gcc").is_file()


@pytest.mark.skipif(not HAS_ARM_GCC, reason="arm-none-eabi-gcc not installed")
@pytest.mark.parametrize("profile_id", ["v006_sp140a", "v008_sp140a", "v012_ov9732"])
def test_full_build_and_6stage_emulator_verification(tmp_path: Path, profile_id: str):
    out_dir = tmp_path / profile_id
    cfg = BuildConfig(
        profile_id=profile_id,
        out_dir=str(out_dir),
        version_stamp="202612290101",
        jpeg_quality="high",
        uvc_webcam=False,
    )
    manifest = compile_build(cfg)
    assert manifest["profile_id"] == profile_id
    assert manifest["payload_bss_end"] <= 0x10000
    assert (out_dir / manifest["bundle_zip"]).is_file()
    assert (out_dir / manifest["install_file"]).stat().st_size == 0x169000
    assert (out_dir / manifest["restore_file"]).stat().st_size == 0x169000

    report = verify_build(out_dir, run_emulator=True, capture_shots=8)
    for st in report["stages"]:
        assert st["passed"], f"{profile_id} Stage {st['stage']} ({st['name']}) failed: {st['details']}"
    assert report["overall_passed"] is True


@pytest.mark.skipif(not HAS_ARM_GCC, reason="arm-none-eabi-gcc not installed")
@pytest.mark.parametrize("profile_id", ["v006_sp140a", "v012_ov9732"])
def test_minimal_build_and_uvc_webcam_patch(tmp_path: Path, profile_id: str):
    out_dir = tmp_path / f"{profile_id}_uvc"
    cfg = BuildConfig(
        profile_id=profile_id,
        out_dir=str(out_dir),
        version_stamp="202612290202",
        jpeg_quality="stock",
        uvc_webcam=True,
        features={
            "film_looks": False,
            "pixel_fx": False,
            "kodak_frames": False,
            "custom_frames": False,
            "menu_osd": False,
            "themes": False,
            "ux_tweaks": False,
            "restore": True,
        },
    )
    manifest = compile_build(cfg)
    assert manifest["uvc_webcam"] is True
    report = verify_build(out_dir, run_emulator=True, capture_shots=2)
    for st in report["stages"]:
        assert st["passed"], f"{profile_id} UVC Stage {st['stage']} ({st['name']}) failed: {st['details']}"
    assert report["overall_passed"] is True
