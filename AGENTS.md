# AGENTS.md — Contributor & AI Agent Guidelines for `charmera-firmware-studio`

This document establishes **non-negotiable safety invariants**, **doc-sync rules**, and **development workflows** for anyone (human or AI agent) working in this repository.

---

## 1. Doc-Sync Contract (Always Keep Docs in Sync)

Every commit or PR that changes:
- hardware profiles (`studio/profiles/*.json`),
- firmware feature flags (`-DFEAT_*`) or `STUDIO.DAT` / `.FRM` binary schemas,
- CLI subcommands or flags (`studio/cli.py`),
- FastAPI REST routes (`studio/server.py`), or
- GUI tabs / major controls (`web/src/pages/`),

**MUST** update the matching documentation **in the same change**:
1. `README.md` (hardware support matrix, feature list, CLI usage, upstream credits)
2. `docs/IMPLEMENTATION_PLAN.md` (architecture, roadmap, status of implemented vs planned items)
3. `CHANGELOG.md` (record user-visible additions, fixes, or breaking schema changes)

---

## 2. Hardware & Flash Safety Invariants (Non-Negotiable)

Violating any rule below can permanently brick a camera or introduce license/copyright contamination:

1. **No Vendor Firmware in Git:** Never commit Kodak/Generalplus `.bin` dumps, `JH_5408*.bin` update packages, `.elf`, `.o`, `.map`, `build/`, `dist/`, or `backups/`. Always double-check `git status` before committing.
2. **Safe Update Size (`0x169000` bytes):** Every SD update image (`JH_5408<stamp>_<sum32>.bin`) **MUST** be exactly `0x169000` (1,478,656) bytes. Never produce a `0x200000` (2 MiB) SD update file—the stock updater's final 64 KiB erase wraps around (`0x210000 → 0x010000`) and erases the bootloader.
3. **Immutable Critical Regions:** Never modify the `SPII` header, ARM vector table (`0x200..0x240`), or image-sensor initialization tables (`SP140A` 61-write table / `OV9732` 167-write table).
4. **Target Guard & Verified Opcode Patching:**
   - Every payload entry (`firmware/mods/main.c`) **MUST** check `if (!FW_IS_TARGET()) return 0;` before logging or calling any firmware address.
   - Every runtime patch **MUST** use `patch32(addr, expected_stock_word, new_word)`—never blind-write memory without verifying the expected stock instruction.
5. **ARMv4 Freestanding Payload Constraints (`firmware/`):**
   - Compile with `-mcpu=arm7tdmi -marm -Os -fPIE -ffreestanding -fno-builtin`.
   - **Zero floating-point math** (integer fixed-point only).
   - **Zero static tables of pointers** (payload is loaded into dynamic heap RAM without relocation fixups).
   - Total binary + `.bss` (`__bss_end`) **MUST** be `<= 0x10000` (65,536 bytes). Pad `HACK.BIN` to exact 65,536 bytes with valid `crt0` `(size, rotl1_sum)` seal at words 1 and 2.
6. **`GPZP` & Transparency Key Compliance:**
   - All `GPZP` streams written for the stock `GP+` pack **MUST** use `zlib` `Z_FIXED` (fixed-Huffman only; the camera inflater has no dynamic-Huffman decoder) and reject stored/dynamic blocks.
   - Opaque `GP420` pixel pairs whose both luma bytes equal `140` (`0x8C`) must be nudged (`140 → 141`) so they do not become transparent holes.
7. **License Hygiene (Strictly MIT / 0BSD):**
   - **Never copy code** from `Demon0H/charmera-more-pixel-filters` (`MITNC-1.0` No-Claude license) or any non-MIT/0BSD repo. All pixelizer, frame, and profiler logic in this repo is clean-room MIT.
   - Preserve credit notices in `README.md` for all upstream ecosystem projects.

---

## 3. Mandatory Verification Gate

Before declaring any task done or pushing changes:

1. **Python & Emulator Verification Suite (must pass 100%):**
   ```bash
   .venv/bin/pytest -v
   ```
   This compiles firmware across all three real 1987 targets (`v006_sp140a`, `v008_sp140a`, `v012_ov9732`) and executes the 6-stage `studio/verifier.py` Unicorn ARM7TDMI test suite (updater install/restore, loader, cross-hardware mismatch guard, Capstone patch audit, `48/32` gain scaling, PLAY menu, pixelizer, stock `GP+` frames, pixel frames, and 8-shot random Kodak film-frame capture with guard canaries).
2. **Frontend Build Check (when editing `web/`):**
   ```bash
   cd web && npm run build
   ```
   Plus live visual inspection in the built-in browser against `http://127.0.0.1:8408` with zero console/network errors.
3. **Git Cleanliness Check:**
   ```bash
   git status
   ```
   Confirm no `.bin`, `.elf`, `.o`, `.map`, `.zip`, or stock dumps appear in tracked/untracked changes.

---

## 4. SOP: Adding a New Hardware Target (e.g., Millennium / Millennium II)

1. Dump the camera's 2 MiB SPI flash chip cleanly (two or three identical SHA-256 reads via Raspberry Pi 4B `flashrom` or 3.3 V programmer; never place the raw dump on an SD card).
2. Run the auto-profiler:
   ```bash
   ./charmera-studio profile-dump path/to/dump.bin --ref-profile v012_ov9732 --id millennium_ii --extract-assets out/m2_assets
   ```
3. Review every symbol's confidence score in the generated `studio/profiles/custom/millennium_ii.json`. Manually confirm any `inferred` or `missing` addresses (especially `LOADER`, `LOADER_END`, `MODE_BYTE`, `SETTINGS`, `GAIN_NORMAL`, and `CAPTURE_OVERLAY_CALL`).
4. Run the full verification suite against the new profile:
   ```bash
   .venv/bin/pytest -v
   ```
   (and run `./charmera-studio verify --build-dir ... --stock path/to/dump.bin`).
5. Promote the verified JSON from `custom/` to `studio/profiles/`, update `README.md` hardware matrix, `docs/IMPLEMENTATION_PLAN.md`, and `CHANGELOG.md`.

---

## 5. Repository Structure Quick Reference

| Path | Responsibility |
| :--- | :--- |
| `firmware/` | Freestanding ARM7TDMI `loader.S`, `sdk/`, and modular `mods/*.c` |
| `studio/profiles/` | Hardware JSON profiles (`v006`, `v008`, `v012`, `millennium_template`), `registry.py`, `profiler.py` |
| `studio/frames_codec.py` | PNG ↔ `GP420` / `GPZP` (`Z_FIXED`) / `RGB565` thumbnail / `.FRM` codec & preview renderer |
| `studio/compiler.py` | `arm-none-eabi-gcc` driver, `JH_5408*.bin` patcher, `STUDIO.DAT` & SD bundle builder |
| `studio/emulator.py` | Multi-hardware Unicorn ARM7TDMI emulator (updater, loader, live LCD, `GP420` capture) |
| `studio/verifier.py` | 6-stage fail-closed verification & emulator test suite |
| `studio/photo_id.py` | `PICT*.JPG` sensor/firmware identifier & EXIF date repair helper |
| `studio/server.py` / `cli.py` | FastAPI REST backend & `charmera-studio` CLI |
| `web/` | React + TypeScript + Vite Studio GUI (6 tabs) |
| `tests/` | Automated `pytest` suite covering profiles, codecs, firmware matrix, and API |
