# Implementation Plan: `charmera-firmware-studio`

> **Status:** Finalized & Executing (v0.1.0) — Last synced: 2026-12-29

---

## 1. Goals & Architectural Decisions

1. **Multi-Hardware 1987 Support + Future Millennium Extension:**
   - Unify **all three 1987 Kodak Charmera builds** under a single profile-driven build & emulation architecture:
     - **`v006_sp140a` (Old 1987 Wave 1, `SP140A`):** `LOADER @ 0x21618..0x216C4` (stamp `@ file 0x218C4`), JPEG quality `@ file 0xEA00/0xEA14/0xEA1C`, UVC offset `@ file 0x22124`, lower code `-0x18`/`-0x0C`, upper code `+0x374`, RAM vars **`-0xC0`** vs `v008`, `gain_normal = 32`.
     - **`v008_sp140a` (Old 1987 Wave 2, `SP140A`):** `LOADER @ 0x21624..0x216D0` (stamp `@ file 0x218D0`), JPEG quality `@ file 0xEA18/0xEA2C/0xEA34`, UVC offset `@ file 0x22130`, `gain_normal = 32`.
     - **`v012_ov9732` (New 1987, `OV9732`):** `LOADER @ 0x21624..0x216D0` (stamp `@ file 0x218D0`), JPEG quality `@ file 0xEA18/0xEA2C/0xEA34`, UVC offset `@ file 0x22130`, upper code `+0x37C..+0x428`, RAM vars **`-0x300`** vs `v008`, `gain_normal = 48` (`48/32` chroma scaling).
     - **`gpcv2237_1987_template` (Future Expansion — 1987 `GPCV2237_CardCam`):** Template awaiting a 2 MiB SPI dump for 1987 units writing `Generalplus / GPCV2237_CardCam` EXIF (`1440×1080`, `Q≈98`, embedded thumbnail).
     - **`millennium_template` (Future Millennium / Millennium II):** Automated masked-instruction anchor matcher + PC-relative literal-pool delta voter + `GP+` asset extractor (`studio/profiles/profiler.py`) so dropping a future 2 MiB SPI dump produces a ready-to-verify profile in one step.
2. **Clean MIT Licensing:**
   - Strictly **MIT** (drawing architectural concepts from `0BSD`/`MIT` upstream repos). Zero code copied from `MITNC-1.0` (`charmera-more-pixel-filters`). Ordered 4×4/8×8 Bayer + RGB555 redmean LUT pixelizer is implemented clean-room in freestanding C11.
3. **Hybrid SD-Loader + Data-Driven Pack (`HACK.BIN` + `STUDIO.DAT`) + Optional `GP+` Patcher:**
   - Safe one-time `0x169000`-byte `JH_5408*.bin` flash installs `loader.S` (plus optional JPEG quality upgrade & UVC webcam toggle) so the trailing 64 KiB erase safely lands on `0x170000` (settings) instead of wrapping around.
   - Companion factory restore `JH_5408202505201029_<SUM32>.bin` is generated alongside every build.
   - Hot-swappable SD files (`HACK.BIN` ≤ 64 KiB, `STUDIO.DAT`, `STUDIO.INI`, `FRAMES/*.FRM`) allow toggling features, editing film looks/pixel palettes, and adding Kodak/pixel frames without reflashing SPI flash.
4. **Tech Stack:**
   - Firmware: `arm-none-eabi-gcc` (`-mcpu=arm7tdmi -marm -Os -fPIE -ffreestanding -fno-builtin`).
   - Backend/CLI: Python 3.13 (`.venv`), `unicorn`, `capstone`, `Pillow`, `fastapi`, `uvicorn`, `pydantic`, `pytest`, `httpx`.
   - GUI: React + TypeScript + Vite served by FastAPI (`http://127.0.0.1:8408`).

---

## 2. Repository Structure

```text
charmera-firmware-studio/
├── README.md                        # Overview, quickstart, hardware matrix & ALL upstream credits
├── AGENTS.md                        # Doc-sync contract, safety invariants & contributor SOP
├── CHANGELOG.md                     # Semantic version history
├── LICENSE                          # MIT
├── pyproject.toml                   # Package metadata & CLI entrypoint (`charmera-studio`)
├── charmera-studio                  # Executable wrapper invoking `.venv/bin/charmera-studio`
├── docs/IMPLEMENTATION_PLAN.md      # This document
├── firmware/                        # Freestanding ARM7TDMI C11 & ASM source
│   ├── loader.S                     # 160-byte position-independent SD boot loader
│   ├── sdk/                         # crt0.S, payload.ld, fw.h, lib.c
│   └── mods/                        # main.c, film_looks.c, pixel_fx.c, kodak_frame.c,
│                                    # custom_frames.c, menu_osd.c, themes.c, ux_tweaks.c, restore.c
├── studio/                          # Python backend, compiler, profiler, emulator & verifier
│   ├── profiles/                    # v006/v008/v012 JSONs, millennium_template.json, registry.py, profiler.py
│   ├── frames_codec.py              # PNG <-> GP420 / GPZP (Z_FIXED) / RGB565 PV / .FRM codec & preview
│   ├── compiler.py                  # Loader + HACK.BIN compiler, STUDIO.DAT packer & SD bundle zip
│   ├── emulator.py                  # Multi-hardware Unicorn ARM7TDMI emulator
│   ├── verifier.py                  # 6-stage fail-closed verification & emulator test suite
│   ├── photo_id.py                  # Strict PICT*.JPG / AVI header template analyzer
│   ├── camera_detect.py             # USB, SD card, multi-photo & SENSOR.TXT I²C detector
│   ├── fingerprint.py               # Multi-region SHA/SUM32 & sensor-table firmware verifier
│   ├── server.py                    # FastAPI REST API (incl. /api/doctor, pipeline build & reveal/pick-folder) + static GUI server
│   └── cli.py                       # CLI commands (serve, build, verify, detect, fingerprint, profile-dump, identify)
├── web/                             # React + TypeScript + Vite Studio GUI (9 tabs incl. Studio Doctor)
└── tests/                           # Automated pytest suite across v006, v008_test & v012
```

---

## 3. Feature Architecture

### 3.1 Kodak Film Frames, Pixel Frames & Random Number Stamper (`firmware/mods/kodak_frame.c`)
- **Entropy-Seeded PRNG (`xorshift32`):** Combines `fw_ticks()`, 64-sample `GP420` buffer luma/chroma LSB hash (physical sensor shot noise), monotonic capture counter, and optional `STUDIO.INI` seed override (deterministic mode supported for unit testing).
- **Frame Styles:**
  1. `KODAK_NEG_AMBER`: Classic orange-brown color negative mask, amber edge markings, rounded KS-1870 sprocket holes.
  2. `KODAK_NEG_DARK`: Lab-scan matte black film rebate with glowing amber-gold `KODAK ...` markings.
  3. `KODAK_SLIDE`: Ektachrome black rebate with bright light-through sprocket holes.
  4. `KODAK_BW`: Tri-X silver-gray negative base with dark ink edge print.
  5. `PIXEL_KODAK_FILM`: Chunky 8-bit dithered pixel-art Kodak film rebate, pixelated sprocket holes, retro pixel edge text + random frame number.
  6. `PIXEL_HANDHELD`: Pixel-art retro handheld/CRT bezel with corner brackets, dithered status bar, and pixel-font random frame badge (`'87` / frame counter).
- **Stamp Modes:**
  - `STAMP_RANDOM_ROLL36`: Random `00`–`36` (`► 24` / `24A`), optional random 4-digit emulsion batch code, and **procedural DX latent-image edge barcode**.
  - `STAMP_RANDOM_RANGE`: Custom `[min..max]` with configurable prefix/suffix (e.g. `NO.07A`, `#42`).
  - `STAMP_SEQUENTIAL`: Actual `PICTnnnn` file number.
  - Optional `'87`–`'99` 7-segment orange quartz date-back corner stamp.

### 3.2 Extensible Filter & Pixelizer Engine (`film_looks.c` + `pixel_fx.c` + `STUDIO.DAT`)
- **Film Looks:** 16 built-in + up to 24 user-defined looks in `STUDIO.DAT` (zero C recompile needed).
- **Bayer + RGB555 LUT Pixelizer:** Clean-room MIT ordered 4×4/8×8 Bayer matrix + 32 KiB RGB555 redmean LUT allocated on heap at runtime (keeps `.bss` tiny!). Ships with Teal/Orange (`H1`/`L1`), Moss/Plum (`H2`/`L2`), Green Screen (`H3`/`L3`), GB 4-Green, Amber CRT, Red Darkroom, and 1-bit Halftone + custom 2–8 color palettes. Includes Color Lottery (`L1`–`L3`) and Film Grain.

### 3.3 Custom Graphical Frames (`custom_frames.c` + `frames_codec.py`)
- Built-in `GP+` frames (`0 STRIP`, `1 DESKTOP` retro pixel paint window, `2 STICKERS` pixel stickers, `3 1987` yellow Kodak camera).
- Unlimited SD-card `C:\FRAMES\CF00.FRM`..`CF15.FRM` transparent overlays with optional random-number stamp anchor region.
- Optional `Z_FIXED` `GPZP` replacement of stock `GP+` frame slots.

### 3.4 Multi-Hardware Emulator & 6-Stage Verification Test Suite
1. **Static & Flash-Safety Gate:** `SPII`, vector table (`0x200..0x240`), sensor table, `0x169000` size (zero wrap), `JH_5408` checksum & stamp, `HACK.BIN <= 64 KiB` & `crt0` seal.
2. **Stock SD Updater Emulation:** Virtual 2 MiB NOR flash install + byte-exact factory restore round-trip (`0x000000..0x168FFF`), intact internal photos (`0x180000+`).
3. **Loader & Cross-Hardware Mismatch Guard:** Missing `HACK.BIN`, corrupt `HACK.BIN`, and mismatched hardware boot (`FW_IS_TARGET()` aborts with 0 patches).
4. **Capstone Patch Audit:** Verifies every enabled hook matches stock word & produces valid ARM patch with zero skips/strays.
5. **Filter, Pixel FX, Theme & Menu Functional Execution:** Verifies `48/32` chroma gain scaling on `v012` vs `v006`/`v008`, `PLAY` menu navigation, and `RGB565` live preview output.
6. **Kodak Random Film-Frame & Pixel-Frame 8-Shot Capture Test:** Advances `fw_ticks()` with varied test pixels and heap guard canaries; validates rebates, sprockets, random numbers in range, non-identical spread, and zero buffer overruns.

---

## 4. Studio GUI (`web/` — 8 Tabs)

1. **Builder:** Target cards (`v006`, `v008_test`, `v012`, `Millennium` + custom), Build All 1987 batch mode, inline `PICT*.JPG` sensor identifier & user-uploaded `.bin` SHA fingerprint check, modular feature toggles, `.bss` gauge (`XX KB / 64 KB`), 1-click Compile & Verify, bundle downloads.
2. **Detect & Verify FW:** Multi-source Camera Version Detector (USB/mounted SD card scan incl. Buildwin clone warning, `DCIM/` folder scan, multi-photo/AVI dropzone, `SENSOR.TXT` I²C probe decoder) + Firmware Fingerprint & SHA Checker (multi-region SHA-256/SHA-1/`SUM32`, sensor init table hash, stock/raw/modified/Buildwin verdict, stage verified `.bin` straight into Builder).
3. **Preview Studio:** Full native `1440×1080` (`4:3`) live pipeline preview combining Film Looks, Grain, Bayer Pixelizer, and Kodak/Pixel Frames using either the bundled AI-generated stock landscape (`1440×1080`) or any user-uploaded image (auto EXIF-oriented & converted to `1440×1080` cover/contain), with `Filtered` / `Original` / `Side-by-Side` compare and PNG export.
4. **Filter Lab:** Browse/edit 16 built-in + custom film looks & custom Bayer pixel palettes with live `1440×1080` preview (Stock AI Landscape or uploaded image; `Film Look` / `Bayer Pixel` / `Film + Pixel` / `Original`).
5. **Frame & Random Stamp Studio:** Kodak film rebates, pixel frames (`PIXEL_KODAK_FILM`, `PIXEL_HANDHELD`), stock `GP+` frames (`STRIP`, `DESKTOP`, `STICKERS`, `1987`), PNG upload to `.FRM`/`GPZP`, random stamp config + **Roll Random Stamp** live `1440×1080` preview on Stock AI Landscape or uploaded image with optional Film Look overlay.
6. **Interactive Emulator:** Virtual Charmera body with real Unicorn `160×80` `RGB565` LCD, clickable buttons (`SHUTTER`, `UP`, `DOWN`, `PLAY`, `POWER`), full `GP420` capture button, ISP register trace, instruction counts, and live `HACKLOG.TXT`.
7. **Verification Suite:** Run 6-stage verification across one or all targets with pass/fail cards, Capstone disassembly, NOR flash diff, mismatch guard proof, and 8-shot random stamp gallery.
8. **Millennium Profiler:** Upload future 2 MiB SPI dump, inspect `SPII`/sensor/`GP+`, extract exclusive assets, run anchor-matching symbol mapping with confidence table, and register custom profile.

---

## 5. Execution Checklist

- [x] Step 1: Install `arm-none-eabi-gcc` (16.2.0), initialize git repo & `.venv`
- [x] Step 2: Save docs (`README.md`, `LICENSE`, `AGENTS.md`, `docs/IMPLEMENTATION_PLAN.md`, `CHANGELOG.md`)
- [x] Step 3: Implement `studio/profiles/` (`profiler.py`, `registry.py`, `v006`/`v008`/`v012`/`millennium_template` JSONs; 37/37 patch sites verified)
- [x] Step 4: Implement `firmware/` (`loader.S`, `sdk/`, all feature-gated `mods/*.c`)
- [x] Step 5: Implement `studio/` (`frames_codec.py`, `compiler.py`, `emulator.py`, `verifier.py`, `photo_id.py`, `server.py`, `cli.py`)
- [x] Step 6: Build React+Vite Studio GUI (`web/`) & run `npm run build` (0 TS errors, 175.53 kB bundle)
- [x] Step 7a: Run full `.venv/bin/pytest -v` matrix (20/20 passed across `v006_sp140a`, `v008_sp140a`, `v012_ov9732`, UVC webcam builds, 6-stage Unicorn verification, codecs, profiler, API)
- [x] Step 7b: Add Camera Version Detector (`photo_id.py`, `camera_detect.py`) & Firmware Fingerprint Checker (`fingerprint.py`), **Detect & Verify FW** tab, CLI `detect`/`fingerprint` commands, and Builder staged-ROM check (30/30 pytest passed)
- [x] Step 7c: Add native `1440×1080` **Preview Studio** tab, bundled AI-generated stock landscape (`studio/assets/stock_landscape_1440x1080.jpg`), user image upload converter, and fast Pillow film/pixel/frame pipeline (34/34 pytest passed)
- [x] Step 7d: Add standalone macOS `.app`/`.dmg`/`.zip` build target (`studio/paths.py`, `studio/desktop_app.py`, `packaging/macos/`, `scripts/build_macos_app.sh`, `scripts/verify_macos_app.py`, `Makefile`), add AS-IS disclaimer to `README.md`, and prepare `v0.0.1-alpha` GitHub pre-release
- [ ] Step 7e: Live browser visual QA (waiting on Chrome remote debugging permission)
- [x] Step 7f: Update workspace indexes & publish public GitHub repo `stvzhg/charmera-firmware-studio`
