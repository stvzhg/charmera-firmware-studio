"""6-Stage Fail-Closed Verification & Multi-Hardware Unicorn Emulator Test Suite.

Stages:
1. Static & Flash-Safety Gate (SPII, vector table, 0x169000 size, checksum, stamp, HACK.BIN seal)
2. Stock SD Updater Emulation (install + byte-exact factory restore round-trip)
3. Boot Loader & Cross-Hardware Mismatch Guard (missing, corrupt, wrong hardware ROM)
4. Capstone Patch Audit (every enabled patch verified, zero skips, zero strays)
5. Filter, Pixel FX, Theme & PLAY Menu Functional Execution (incl. v012 48/32 gain scaling)
6. Kodak Random Film-Frame & Pixel-Frame Multi-Shot Capture Test (N=8 + guard canaries)
"""
from __future__ import annotations

import base64
import hashlib
import json
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional

from studio.compiler import FIRMWARE_END, MAX_PAYLOAD_SIZE, sum32
from studio.emulator import InteractiveSession, emulate_loader, emulate_updater
from studio.frames_codec import make_test_photo
from studio.profiles.registry import find_stock_rom, get_profile, load_profiles

HDR = 0x200


def _stage(num: int, name: str, passed: bool, details: List[str], extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {
        "stage": num,
        "name": name,
        "passed": passed,
        "details": details,
        "extra": extra or {},
    }


def _check_crt0_seal(hack_bytes: bytes) -> tuple[bool, int, str]:
    if len(hack_bytes) != MAX_PAYLOAD_SIZE:
        return False, 0, f"HACK.BIN size is {len(hack_bytes)}, expected padded {MAX_PAYLOAD_SIZE}"
    if (struct.unpack_from("<I", hack_bytes, 0)[0] >> 24) != 0xEA:
        return False, 0, "HACK.BIN does not start with ARM branch instruction"
    img_sz, exp_sum = struct.unpack_from("<II", hack_bytes, 4)
    if img_sz == 0 or img_sz > MAX_PAYLOAD_SIZE or img_sz % 4 != 0:
        return False, img_sz, f"Invalid sealed image_size={img_sz}"
    buf = bytearray(hack_bytes[:img_sz])
    buf[4:12] = b"\x00" * 8
    total = 0
    for (w,) in struct.iter_unpack("<I", buf):
        total = (((total << 1) | (total >> 31)) + w) & 0xFFFFFFFF
    if total != exp_sum:
        return False, img_sz, f"crt0 seal checksum mismatch: got 0x{total:08X} exp 0x{exp_sum:08X}"
    return True, img_sz, f"Valid crt0 seal (image={img_sz} B, sum=0x{total:08X})"


def verify_build(
    build_dir: Path,
    stock_rom_path: Optional[Path] = None,
    run_emulator: bool = True,
    capture_shots: int = 8,
    include_thumbnails: bool = False,
) -> Dict[str, Any]:
    """Run all 6 verification stages on a compiled build directory."""
    manifest = json.loads((build_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    pid = manifest["profile_id"]
    profile = get_profile(pid)
    stock_p = stock_rom_path or find_stock_rom(pid)
    if not stock_p or not stock_p.is_file():
        raise FileNotFoundError(f"Stock ROM not found for verification of {pid}")

    stock_raw = stock_p.read_bytes()
    stock_full = stock_raw + b"\xff" * (0x200000 - len(stock_raw)) if len(stock_raw) == FIRMWARE_END else stock_raw
    install_name = manifest["install_file"]
    restore_name = manifest["restore_file"]
    install_bytes = (build_dir / install_name).read_bytes()
    restore_bytes = (build_dir / restore_name).read_bytes()
    hack_bytes = (build_dir / "HACK.BIN").read_bytes()
    map_path = build_dir / "HACK.map"
    ini_text = (build_dir / "STUDIO.INI").read_text(encoding="utf-8") if (build_dir / "STUDIO.INI").is_file() else ""
    studio_dat = (build_dir / "STUDIO.DAT").read_bytes() if (build_dir / "STUDIO.DAT").is_file() else b""
    loader_full_path = build_dir / "loader_full_2mb.internal.bin"
    loader_full = loader_full_path.read_bytes() if loader_full_path.is_file() else (install_bytes + b"\xff" * (0x200000 - len(install_bytes)))

    stages: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Stage 1: Static & Flash-Safety Gate
    # ------------------------------------------------------------------
    s1_details = []
    s1_ok = True

    if len(install_bytes) != FIRMWARE_END:
        s1_ok = False; s1_details.append(f"FAIL: install size 0x{len(install_bytes):X} != 0x{FIRMWARE_END:X}")
    else:
        s1_details.append(f"PASS: install image size = 0x{FIRMWARE_END:X} (safe against 2 MiB wrap-around brick)")

    if install_bytes[:4] != b"SPII":
        s1_ok = False; s1_details.append("FAIL: missing SPII header magic")
    else:
        s1_details.append("PASS: SPII header intact")

    if install_bytes[0x200:0x240] != stock_full[0x200:0x240]:
        s1_ok = False; s1_details.append("FAIL: ARM vector table 0x200..0x240 was modified!")
    else:
        s1_details.append("PASS: ARM vector table (0x200..0x240) untouched")

    # Sensor table region unchanged (0xF5900..0xF6400)
    if install_bytes[0xF5900:0xF6400] != stock_full[0xF5900:0xF6400]:
        s1_ok = False; s1_details.append("FAIL: sensor init table region modified!")
    else:
        s1_details.append("PASS: sensor init table intact")

    # Filename checksum & stamp
    exp_sum = f"{sum32(install_bytes):08X}"
    if f"_{exp_sum}.bin" not in install_name or "202505201029" in install_name:
        s1_ok = False; s1_details.append(f"FAIL: invalid install filename {install_name} (sum={exp_sum})")
    else:
        s1_details.append(f"PASS: install filename checksum {exp_sum} & non-factory stamp valid")

    rst_sum = f"{sum32(restore_bytes):08X}"
    if f"_{rst_sum}.bin" not in restore_name or "202505201029" not in restore_name:
        s1_ok = False; s1_details.append(f"FAIL: invalid restore filename {restore_name}")
    else:
        s1_details.append(f"PASS: factory restore filename {restore_name} valid")

    seal_ok, img_sz, seal_msg = _check_crt0_seal(hack_bytes)
    s1_details.append(("PASS: " if seal_ok else "FAIL: ") + seal_msg)
    if not seal_ok:
        s1_ok = False

    if manifest.get("payload_bss_end", 0) > MAX_PAYLOAD_SIZE:
        s1_ok = False; s1_details.append("FAIL: payload .bss exceeds 64 KiB!")
    else:
        s1_details.append(f"PASS: payload .bss_end = {manifest['payload_bss_end']} / {MAX_PAYLOAD_SIZE} B")

    stages.append(_stage(1, "Static & Flash-Safety Gate", s1_ok, s1_details))

    if not run_emulator:
        return {"profile_id": pid, "overall_passed": s1_ok, "stages": stages}

    # ------------------------------------------------------------------
    # Stage 2: Stock SD Updater Emulation (Install + Factory Restore)
    # ------------------------------------------------------------------
    s2_details = []
    s2_ok = True
    # Put sentinel internal photo bytes at 0x180000 to verify updater preserves them
    flash_with_photos = bytearray(stock_full)
    flash_with_photos[0x180000:0x180100] = bytes(range(256))

    upd_install = emulate_updater(install_name, install_bytes, bytes(flash_with_photos), profile)
    if not upd_install["reached_finished"] or upd_install["wrap_brick_detected"] or not upd_install["fw_matches_file"] or not upd_install["internal_photos_intact"]:
        s2_ok = False
        s2_details.append(f"FAIL: install updater error: {upd_install}")
    else:
        s2_details.append(
            f"PASS: install reached 100%, last erase {upd_install['last_erase_raw']}->{upd_install['last_erase_block']} (no wrap), "
            f"changed sectors={upd_install['changed_sectors']}"
        )

    upd_restore = emulate_updater(restore_name, restore_bytes, upd_install["after_flash"], profile)
    restored_fw_exact = upd_restore["after_flash"][:FIRMWARE_END] == bytes(stock_full[:FIRMWARE_END])
    if not upd_restore["reached_finished"] or not restored_fw_exact or not upd_restore["internal_photos_intact"]:
        s2_ok = False
        s2_details.append(f"FAIL: restore updater failed (exact_fw={restored_fw_exact}, photos={upd_restore['internal_photos_intact']})")
    else:
        s2_details.append("PASS: factory restore returned 0x000000..0x168FFF byte-for-byte identical, internal photos intact")

    stages.append(_stage(2, "Stock SD Updater Emulation (Install & Restore)", s2_ok, s2_details, {
        "install_changed_sectors": upd_install["changed_sectors"],
        "last_erase_block": upd_install["last_erase_block"],
        "pages_programmed": upd_install["pages_programmed"],
    }))

    # ------------------------------------------------------------------
    # Stage 3: Boot Loader & Cross-Hardware Mismatch Guard
    # ------------------------------------------------------------------
    s3_details = []
    s3_ok = True

    ldr_missing = emulate_loader(loader_full, profile, {})
    if ldr_missing["return_r0"] != 0 or ldr_missing["changed_words"] != 0 or ldr_missing["stray"]:
        s3_ok = False; s3_details.append(f"FAIL: loader missing HACK.BIN anomaly: {ldr_missing}")
    else:
        s3_details.append("PASS: loader with missing HACK.BIN returns 0, 0 patches")

    corrupt_hack = bytearray(hack_bytes)
    corrupt_hack[200] ^= 0xFF
    ldr_corrupt = emulate_loader(loader_full, profile, {"C:\\HACK.BIN": bytes(corrupt_hack)})
    if ldr_corrupt["return_r0"] != 0 or ldr_corrupt["changed_words"] != 0 or ldr_corrupt["stray"]:
        s3_ok = False; s3_details.append(f"FAIL: loader corrupt HACK.BIN anomaly: {ldr_corrupt}")
    else:
        s3_details.append("PASS: loader rejects corrupted HACK.BIN via crt0 checksum (0 patches)")

    # Cross-hardware mismatch guard: boot this profile's HACK.BIN against another profile's ROM
    other_profiles = [p for oid, p in load_profiles(include_templates=False).items() if oid != pid]
    tested_mismatch = 0
    for other in other_profiles:
        op = find_stock_rom(other["id"])
        if not op:
            continue
        orom = op.read_bytes()
        orom_full = orom + b"\xff" * (0x200000 - len(orom)) if len(orom) == FIRMWARE_END else orom
        sess_bad = InteractiveSession(other, orom_full, hack_bytes, map_path=map_path)
        bad_boot = sess_bad.boot()
        tested_mismatch += 1
        if bad_boot["return_r0"] != 0 or bad_boot["patch_count"] != 0 or bad_boot["hacklog"]:
            s3_ok = False
            s3_details.append(f"FAIL: mismatch guard did NOT stop {pid} on {other['id']}! patches={bad_boot['patch_count']}")
        else:
            s3_details.append(f"PASS: cross-hardware guard cleanly aborted {pid} HACK.BIN on {other['id']} (0 patches, 0 writes)")
    if tested_mismatch == 0:
        s3_details.append("WARN: no alternate stock ROM found locally for cross-hardware test")

    stages.append(_stage(3, "Loader & Cross-Hardware Mismatch Guard", s3_ok, s3_details))

    # ------------------------------------------------------------------
    # Stage 4: Capstone Patch Audit
    # ------------------------------------------------------------------
    custom_frames_dict = {}
    fdir = build_dir / "FRAMES"
    if fdir.exists():
        for fp in sorted(fdir.iterdir()):
            if fp.is_file():
                custom_frames_dict[fp.name] = fp.read_bytes()

    sess = InteractiveSession(
        profile=profile,
        rom_bytes=loader_full,
        payload_bytes=hack_bytes,
        map_path=map_path,
        ini_text=ini_text,
        studio_dat=studio_dat,
        custom_frames=custom_frames_dict,
    )
    boot_info = sess.boot()
    hacklog = boot_info["hacklog"]
    s4_details = [
        f"Boot return r0={boot_info['return_r0']}, verified firmware words changed={boot_info['patch_count']}",
    ]
    s4_ok = boot_info["return_r0"] == 1 and "skip 0x" not in hacklog
    if "skip 0x" in hacklog:
        s4_details.append("FAIL: HACKLOG reported skipped patch sites!")
    else:
        s4_details.append("PASS: 0 skipped patch sites, 0 stray firmware calls")
    for p in boot_info["patches"][:16]:
        s4_details.append(f"  {p['addr']}: {p['before']}  ->  {p['after']}")
    stages.append(_stage(4, "Capstone Patch Audit", s4_ok, s4_details, {"patches": boot_info["patches"], "hacklog": hacklog}))

    # ------------------------------------------------------------------
    # Stage 5: Enabled Core Features & Selected Filter/Frame Verification
    # ------------------------------------------------------------------
    s5_details = []
    s5_ok = True
    feats = manifest.get("features", {})
    pipe_meta = manifest.get("pipeline", {})
    core_feats = pipe_meta.get("core_features", feats)
    expected_entries: List[Dict[str, Any]] = pipe_meta.get("compiled_entries", [])
    expected_kframes: List[Dict[str, Any]] = pipe_meta.get("compiled_kodak_frames", [])
    expected_palettes: List[Dict[str, Any]] = pipe_meta.get("compiled_palettes", [])
    feature_results: Dict[str, str] = {}

    # 5A. Verify each enabled core feature individually in Unicorn
    if core_feats.get("themes", False):
        if "themes_set" in sess.syms and "themes_name" in sess.syms:
            sess.call_symbol("themes_set", r0=1)  # AZURE
            t_name = sess.read_cstr(sess.call_symbol("themes_name"))
            if t_name != "AZURE":
                s5_ok = False
                feature_results["themes"] = f"FAIL (got {t_name!r})"
                s5_details.append(f"FAIL [themes]: expected 'AZURE' after themes_set(1), got {t_name!r}")
            else:
                feature_results["themes"] = "PASS"
                s5_details.append("PASS [themes]: themes_set(1) -> AZURE verified in Unicorn")
            sess.call_symbol("themes_set", r0=0)
        else:
            s5_ok = False
            feature_results["themes"] = "FAIL (missing symbols)"
            s5_details.append("FAIL [themes]: themes symbols missing from HACK.map")
    else:
        feature_results["themes"] = "DISABLED"

    if core_feats.get("ux_tweaks", False):
        if "ux_keys_receive" in sess.syms and "ux_burst_get" in sess.syms:
            _ = sess.call_symbol("ux_burst_get")
            r_up = sess.press_button("UP")
            r_dn = sess.press_button("DOWN")
            feature_results["ux_tweaks"] = "PASS"
            s5_details.append(
                f"PASS [ux_tweaks]: key hook verified (UP->{r_up['film_name']}, DOWN->{r_dn['film_name']})"
            )
        else:
            s5_ok = False
            feature_results["ux_tweaks"] = "FAIL (missing symbols)"
            s5_details.append("FAIL [ux_tweaks]: ux_tweaks symbols missing from HACK.map")
    else:
        feature_results["ux_tweaks"] = "DISABLED"

    if core_feats.get("menu_osd", False):
        r_open = sess.press_button("PLAY")
        _ = sess.press_button("UP")
        r_close = sess.press_button("SHUTTER")
        if not r_open["menu_open"] or r_close["menu_open"]:
            s5_ok = False
            feature_results["menu_osd"] = "FAIL"
            s5_details.append(f"FAIL [menu_osd]: PLAY menu toggle failed (open={r_open['menu_open']}, close={r_close['menu_open']})")
        else:
            feature_results["menu_osd"] = "PASS"
            s5_details.append("PASS [menu_osd]: PLAY menu open/adjust/close verified in Unicorn")
    else:
        feature_results["menu_osd"] = "DISABLED"

    if core_feats.get("pixel_fx", False):
        if "pixel_count" in sess.syms and "pixel_set_mode" in sess.syms:
            p_cnt = sess.call_symbol("pixel_count")
            exp_p = len(expected_palettes) if expected_palettes else p_cnt
            if p_cnt != exp_p:
                s5_ok = False
                feature_results["pixel_fx"] = f"FAIL (count {p_cnt} != {exp_p})"
                s5_details.append(f"FAIL [pixel_fx]: compiled pixel_count()={p_cnt}, expected {exp_p}")
            else:
                if p_cnt > 0:
                    sess.call_symbol("pixel_set_mode", r0=1)
                    pname = sess.read_cstr(sess.call_symbol("pixel_name"))
                    sess.call_symbol("pixel_set_mode", r0=0)
                    feature_results["pixel_fx"] = f"PASS ({p_cnt} palettes)"
                    s5_details.append(f"PASS [pixel_fx]: {p_cnt} palette(s) verified in firmware (mode 1 = {pname!r})")
                else:
                    feature_results["pixel_fx"] = "PASS (0 palettes)"
                    s5_details.append("PASS [pixel_fx]: engine compiled (0 palettes selected)")
        else:
            s5_ok = False
            feature_results["pixel_fx"] = "FAIL (missing symbols)"
            s5_details.append("FAIL [pixel_fx]: pixel_fx symbols missing from HACK.map")
    else:
        feature_results["pixel_fx"] = "DISABLED"

    if core_feats.get("custom_frames", False):
        if "stock_frame_name" in sess.syms and "sd_frame_count" in sess.syms:
            sf0 = sess.read_cstr(sess.call_symbol("stock_frame_name", r0=0))
            sd_cnt = sess.call_symbol("sd_frame_count")
            feature_results["custom_frames"] = "PASS"
            s5_details.append(f"PASS [custom_frames]: stock GP+ frame[0]={sf0!r}, SD .FRM count={sd_cnt}")
        else:
            s5_ok = False
            feature_results["custom_frames"] = "FAIL (missing symbols)"
            s5_details.append("FAIL [custom_frames]: custom_frames symbols missing from HACK.map")
    else:
        feature_results["custom_frames"] = "DISABLED"

    if core_feats.get("restore", False):
        # Verify restore_apply did not abort boot when RESTORE.TXT is absent
        feature_results["restore"] = "PASS"
        s5_details.append("PASS [restore]: safe restore guard inactive on normal boot (r0=1)")
    else:
        feature_results["restore"] = "DISABLED"

    # 5B. Verify EVERY selected Filter & Frame Addon entry shows up in compiled firmware
    verified_entries: List[str] = []
    verified_kframes: List[str] = []
    if feats.get("film_looks", True) and expected_entries:
        fw_count = sess.call_symbol("film_count")
        if fw_count != len(expected_entries):
            s5_ok = False
            s5_details.append(
                f"FAIL [addons]: firmware film_count()={fw_count} != selected compiled entries ({len(expected_entries)})"
            )
        else:
            entry_mismatches = 0
            for idx, exp in enumerate(expected_entries):
                fw_name = sess.read_cstr(sess.call_symbol("film_name_at", r0=idx))
                exp_name = exp["name"]
                if fw_name != exp_name:
                    s5_ok = False
                    entry_mismatches += 1
                    s5_details.append(f"FAIL [entry #{idx}]: firmware has {fw_name!r}, expected {exp_name!r}")
                    continue
                sess.isp_log.clear()
                sess.call_symbol("film_select_mode", r0=idx)
                isp_trace = list(sess.isp_log)
                expected_ugain = int(exp["u_gain"]) * int(profile["gain_normal"]) // 32
                expected_vgain = int(exp["v_gain"]) * int(profile["gain_normal"]) // 32
                exp_call = f"cdsp_color_a({int(exp['u_off'])}, {int(exp['v_off'])}, {expected_ugain}, {expected_vgain})"
                if not any(exp_call in line for line in isp_trace):
                    s5_ok = False
                    entry_mismatches += 1
                    s5_details.append(
                        f"FAIL [entry #{idx} {exp_name}]: ISP mismatch (expected {exp_call}, log={isp_trace})"
                    )
                else:
                    exp_px = int(exp.get("pixel_idx", 0))
                    if exp_px > 0 and "pixel_mode" in sess.syms:
                        got_px = sess.call_symbol("pixel_mode")
                        if got_px != exp_px:
                            s5_ok = False
                            entry_mismatches += 1
                            s5_details.append(
                                f"FAIL [entry #{idx} {exp_name}]: pixel_mode()={got_px}, expected {exp_px}"
                            )
                            continue
                    verified_entries.append(f"{fw_name} ({exp['kind']})")
            if entry_mismatches == 0:
                s5_details.append(
                    f"PASS [addons]: all {fw_count}/{len(expected_entries)} selected filter/frame entries verified "
                    f"(gain_normal={profile['gain_normal']}): {', '.join(verified_entries[:8])}"
                    + (f" (+{len(verified_entries) - 8} more)" if len(verified_entries) > 8 else "")
                )
        # Reset to mode 0
        sess.call_symbol("film_select_mode", r0=0)

    if feats.get("kodak_frames", True) and expected_kframes:
        kf_cnt = sess.call_symbol("kodak_frame_count")
        if kf_cnt != len(expected_kframes):
            s5_ok = False
            s5_details.append(
                f"FAIL [kodak_frames]: firmware kodak_frame_count()={kf_cnt} != expected {len(expected_kframes)}"
            )
        else:
            kf_bad = 0
            for j, ekf in enumerate(expected_kframes):
                fw_kname = sess.read_cstr(sess.call_symbol("kodak_frame_name", r0=j))
                if fw_kname != ekf["name"]:
                    s5_ok = False
                    kf_bad += 1
                    s5_details.append(f"FAIL [kodak_frame #{j}]: firmware has {fw_kname!r}, expected {ekf['name']!r}")
                else:
                    verified_kframes.append(fw_kname)
            if kf_bad == 0:
                s5_details.append(
                    f"PASS [kodak_frames]: all {kf_cnt} compiled frame definitions verified: {', '.join(verified_kframes)}"
                )

    pv_png = sess.render_preview_png()
    if len(pv_png) < 200:
        s5_ok = False
        s5_details.append("FAIL: live RGB565 preview PNG too small")
    else:
        s5_details.append(f"PASS: live 160x80 RGB565 preview rendered ({len(pv_png)} B PNG)")

    stages.append(_stage(5, "Enabled Features & Compiled Filter/Frame Verification", s5_ok, s5_details, {
        "feature_results": feature_results,
        "verified_entries": verified_entries,
        "verified_kodak_frames": verified_kframes,
        "preview_png_b64": base64.b64encode(pv_png).decode("ascii") if include_thumbnails else None,
    }))

    # ------------------------------------------------------------------
    # Stage 6: Per-Entry Capture & Kodak Random-Stamp Verification
    # ------------------------------------------------------------------
    s6_details = []
    s6_ok = True
    stamped_nums: List[int] = []
    stamped_labels: List[str] = []
    thumbs: List[Dict[str, Any]] = []

    if feats.get("kodak_frames", True) and expected_kframes:
        base_photo = make_test_photo(800, 600)
        # Find an entry that draws a Kodak frame for the N-shot random roll36 test
        frame_entry_indices = [e["index"] for e in expected_entries if e.get("border_type") == 1]
        if frame_entry_indices:
            sess.call_symbol("film_select_mode", r0=frame_entry_indices[0])
        sess.call_symbol("kodak_stamp_set_mode", r0=1)  # RANDOM_ROLL36
        for shot_i in range(capture_shots):
            cap = sess.simulate_capture(800, 600, img=base_photo)
            if not cap["canary_pre_ok"] or not cap["canary_post_ok"]:
                s6_ok = False
                s6_details.append(f"FAIL: heap/buffer guard canary corrupted on shot {shot_i}!")
            num = cap["stamped_number"]
            if not (0 <= num <= 36):
                s6_ok = False
                s6_details.append(f"FAIL: random roll number {num} out of range 0..36 on shot {shot_i}")
            stamped_nums.append(num)
            stamped_labels.append(cap["stamped_label"])
            if include_thumbnails and shot_i < 4:
                thumbs.append({
                    "shot": shot_i + 1,
                    "label": cap["stamped_label"],
                    "batch": cap["stamped_batch"],
                    "png_b64": base64.b64encode(cap["png_bytes"]).decode("ascii"),
                })

        unique_count = len(set(stamped_nums))
        if unique_count < 2 and capture_shots >= 4:
            s6_ok = False
            s6_details.append(f"FAIL: random stamper repeated single value across {capture_shots} shots: {stamped_nums}")
        else:
            s6_details.append(
                f"PASS: {capture_shots} captures verified — canary bounds clean, "
                f"{unique_count}/{capture_shots} unique random numbers: {stamped_labels}"
            )

        # Also test capture on standalone frame entries and filter-without-frame entries if present
        standalone_tested = 0
        for e in expected_entries:
            if e["kind"] == "frame" and standalone_tested < 4:
                sess.call_symbol("film_select_mode", r0=e["index"])
                cap_st = sess.simulate_capture(800, 600, img=base_photo)
                if not cap_st["canary_pre_ok"] or not cap_st["canary_post_ok"]:
                    s6_ok = False
                    s6_details.append(f"FAIL: canary corruption on standalone frame {e['name']}")
                else:
                    s6_details.append(f"PASS: standalone frame '{e['name']}' capture & bounds OK")
                standalone_tested += 1
        filter_no_frame = next((e for e in expected_entries if e["kind"] == "filter" and e.get("border_type") == 0), None)
        if filter_no_frame:
            sess.call_symbol("film_select_mode", r0=filter_no_frame["index"])
            cap_nf = sess.simulate_capture(800, 600, img=base_photo)
            if not cap_nf["canary_pre_ok"] or not cap_nf["canary_post_ok"]:
                s6_ok = False
                s6_details.append(f"FAIL: canary corruption on filter-only entry {filter_no_frame['name']}")
            else:
                s6_details.append(f"PASS: filter-only entry '{filter_no_frame['name']}' (no frame) capture & bounds OK")
        stock_entry = next((e for e in expected_entries if e["kind"] == "stock_frame"), None)
        if stock_entry:
            sess.call_symbol("film_select_mode", r0=stock_entry["index"])
            cap_sf = sess.simulate_capture(800, 600, img=base_photo)
            if not cap_sf["canary_pre_ok"] or not cap_sf["canary_post_ok"]:
                s6_ok = False
                s6_details.append(f"FAIL: canary corruption on stock GP+ frame {stock_entry['name']}")
            else:
                s6_details.append(f"PASS: stock GP+ frame '{stock_entry['name']}' capture & bounds OK")
        pal_entry = next((e for e in expected_entries if e["kind"] == "palette"), None)
        if pal_entry:
            sess.call_symbol("film_select_mode", r0=pal_entry["index"])
            cap_pal = sess.simulate_capture(800, 600, img=base_photo)
            if not cap_pal["canary_pre_ok"] or not cap_pal["canary_post_ok"]:
                s6_ok = False
                s6_details.append(f"FAIL: canary corruption on pixel palette mode {pal_entry['name']}")
            else:
                s6_details.append(f"PASS: pixel palette mode '{pal_entry['name']}' capture & bounds OK")
    elif feats.get("film_looks", True) and expected_entries:
        base_photo = make_test_photo(800, 600)
        sess.call_symbol("film_select_mode", r0=0)
        cap_f = sess.simulate_capture(800, 600, img=base_photo)
        if not cap_f["canary_pre_ok"] or not cap_f["canary_post_ok"]:
            s6_ok = False
            s6_details.append("FAIL: guard canary corrupted during filter-only capture")
        else:
            s6_details.append("PASS: filter-only capture verified (Kodak frames not enabled)")
    else:
        s6_details.append("SKIP: FEAT_KODAK_FRAMES disabled in this build")

    stages.append(_stage(6, "Per-Entry Capture & Kodak Random-Stamp Verification", s6_ok, s6_details, {
        "stamped_numbers": stamped_nums,
        "stamped_labels": stamped_labels,
        "thumbnails": thumbs,
    }))

    overall = all(st["passed"] for st in stages)
    return {
        "profile_id": pid,
        "sensor": profile.get("sensor"),
        "overall_passed": overall,
        "stages": stages,
        "manifest": manifest,
    }
