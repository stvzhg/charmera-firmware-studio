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


@pytest.mark.skipif(not HAS_ARM_GCC, reason="arm-none-eabi-gcc not installed")
def test_pipeline_mixed_filters_and_standalone_frames_in_emulator(tmp_path: Path):
    """Verify pipeline appends selected filters (with/without frame) + standalone frames (no filter) without combinations."""
    from studio.dat_format import default_film_looks, default_kodak_frames, default_pixel_palettes

    all_films = default_film_looks()
    all_frames = default_kodak_frames()
    all_palettes = default_pixel_palettes()

    # Pick 2 filters: one WITH frame (GOLD 200), one WITHOUT frame (TRI-X 400)
    f_with_frame = dict(all_films[0])
    f_with_frame["border_type"] = 1
    f_with_frame["border_idx"] = 0  # KODAK NEG
    f_no_frame = dict(all_films[10])
    f_no_frame["border_type"] = 0
    f_no_frame["border_idx"] = 0

    # Pick 3 standalone frames (no filter): SLIDE 100, PIXEL FILM, PIXEL LCD
    standalone = [all_frames[2], all_frames[4], all_frames[5]]

    out_dir = tmp_path / "v012_pipeline"
    cfg = BuildConfig(
        profile_id="v012_ov9732",
        out_dir=str(out_dir),
        version_stamp="202612300101",
        jpeg_quality="high",
        features={
            "menu_osd": True,
            "themes": True,
            "ux_tweaks": True,
            "pixel_fx": True,
            "custom_frames": True,
            "restore": True,
        },
        films=[f_with_frame, f_no_frame],
        kodak_frames=all_frames,
        standalone_frames=standalone,
        stock_frames=[0, 3],  # GP STRIP, GP 1987
        palettes=all_palettes[:2],  # H1 TEAL-ORG, H2 MOSS-PLM
    )
    manifest = compile_build(cfg)
    entries = manifest["pipeline"]["compiled_entries"]
    # Exact 2 filters + 3 standalone frames + 2 stock GP+ frames + 2 pixel palettes = 9 modes (no combinations)
    assert len(entries) == 9
    assert [e["name"] for e in entries] == [
        "GOLD 200", "TRI-X 400",
        "SLIDE 100", "PIXEL FILM", "PIXEL LCD",
        "GP STRIP", "GP 1987",
        "H1 TEAL-ORG", "H2 MOSS-PLM",
    ]
    assert [e["kind"] for e in entries] == [
        "filter", "filter",
        "frame", "frame", "frame",
        "stock_frame", "stock_frame",
        "palette", "palette",
    ]
    assert entries[0]["border_type"] == 1
    assert entries[1]["border_type"] == 0
    assert entries[2]["border_type"] == 1
    assert entries[5]["border_type"] == 2
    assert entries[7]["pixel_idx"] == 1
    assert entries[8]["pixel_idx"] == 2

    report = verify_build(out_dir, run_emulator=True, capture_shots=4)
    for st in report["stages"]:
        assert st["passed"], f"Pipeline Stage {st['stage']} ({st['name']}) failed: {st['details']}"
    assert report["overall_passed"] is True
    s5 = report["stages"][4]
    assert len(s5["extra"]["verified_entries"]) == 9
    assert s5["extra"]["feature_results"]["themes"] == "PASS"
    assert s5["extra"]["feature_results"]["menu_osd"] == "PASS"
    assert s5["extra"]["feature_results"]["ux_tweaks"] == "PASS"
    assert s5["extra"]["feature_results"]["pixel_fx"].startswith("PASS")
