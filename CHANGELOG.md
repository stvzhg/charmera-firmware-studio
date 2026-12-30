# Changelog

All notable changes to **Charmera Firmware Studio** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.0.1-alpha] - 2026-12-29

### Added
- **Compile Output Path Prompt & Finder/Explorer Reveal (`studio/paths.py`, `studio/server.py`, `web/src/pages/BuilderPage.tsx`):**
  - Added a compile-time **Choose Firmware Output Folder** prompt defaulting to the directory where the standalone app is located (`default_output_dir`, with editable path + native **Browse…** folder picker via `POST /api/system/pick-folder`).
  - Persisted custom build locations in `builds_index.json` so builds saved anywhere remain accessible in Verify Suite, Emulator, and Downloads.
  - Added `POST /api/builds/{build_id}/reveal` and a post-compile **Show in Finder** (macOS) / **Show in Explorer** (Windows) / **Open Folder** (Linux) button showing the saved output path.
- **Charmera Studio Doctor (`studio/server.py`, `web/src/pages/DoctorPage.tsx`, `web/src/App.tsx`):**
  - Renamed the startup check prompt to **Charmera Studio Doctor** and added a dedicated **Studio Doctor** tab (`GET /api/doctor` & `GET /api/health`).
  - Checks both ARM7TDMI toolchain dependencies (`arm-none-eabi-gcc`, `arm-none-eabi-binutils` with platform-specific copyable setup command) and per-version stock firmware ROMs (`v006_sp140a`, `v008_sp140a`, `v012_ov9732`) with inline `Select .bin` file pickers per version, **Recheck**, and a persisted **"Do not show next time"** checkbox.
- **Pipeline Methodology for Modular Features & Filter/Frame Addons (`studio/compiler.py`, `firmware/mods/film_looks.c`, `firmware/mods/studio_dat.h`, `studio/verifier.py`, `web/src/pages/BuilderPage.tsx`, `web/src/pages/EmulatorPage.tsx`):**
  - Redesigned the build flow into a 2-stage pipeline: **Step 1** applies selected core firmware features (`menu_osd`, `themes`, `ux_tweaks`, `pixel_fx`, `custom_frames`, `restore`); **Step 2** appends each selected film filter (with or without a frame), standalone Kodak/Pixel frame, built-in **Stock GP+ Frame** (`STRIP`, `DESKTOP`, `STICKERS`, `1987`), and **Pixel Palette** (stored via `StudioFilmLook.pixel_idx` so pressing **UP/DOWN** directly activates palettes as camera modes!) directly into `STUDIO.DAT` (bumped `MAX_STUDIO_FILMS` to 48, zero combinatorial explosion).
  - Simplified `EmulatorPage` capture preview to match real camera hardware: removed artificial override dropdowns and cycle exclusively through compiled modes via **UP/DOWN**.
  - Upgraded `studio/verifier.py` Stage 5 & 6 to test every enabled core feature individually and verify every selected filter, custom frame, stock GP+ frame, and pixel palette mode appears and functions in the compiled ARM7TDMI firmware.

### Fixed
- **Camera photo & SD card detector (`studio/photo_id.py`, `studio/camera_detect.py`):**
  - Added genuine camera-original recognition for `Generalplus / GPCV2237_CardCam` (`1440×1080`, `Q≈98`, `GPEncoder`, `SOI→APP1→SOF0→COM→2×DQT→DRI→4×DHT→SOS` with embedded EXIF thumbnail) and added a `gpcv2237_1987_template` (`awaiting_dump`) future-expansion hardware profile alongside `millennium_template`.
  - Skipped macOS `._*` AppleDouble hidden files during `scan_camera_folder` and accepted both `str` and `Path` inputs.
- **Viewport auto-scaling & scrollbar-free resize (`web/src/App.tsx`, `web/src/styles.css`, `studio/desktop_app.py`):**
  - Wrapped the Studio UI in a viewport-locked `.viewport-frame` (`overflow: hidden`) with dynamic `ResizeObserver` / `MutationObserver` auto-scaling (`transform: scale(...)` clamped `0.25–1.35`) so every tab adapts smoothly to window resizes with no horizontal or vertical scrollbars.
  - Lowered standalone window `min_size` to `640×420`.
- **Standalone macOS app stock firmware persistence & reuse (`studio/paths.py`, `studio/profiles/registry.py`, `studio/server.py`, `App.tsx`, `BuilderPage.tsx`, `VerifyPage.tsx`, `EmulatorPage.tsx`):**
  - Added persistent per-profile `stock_paths.json` registry + `POST /api/profiles/{profile_id}/stock-rom` endpoint so providing a verified stock `.bin` once saves it under `~/Library/Application Support/Charmera Firmware Studio/stock-firmware/` and reuses it across **Builder**, **Verify Suite**, and **Emulator** (even across restarts).
  - Uploading a verified stock ROM via `Detect & Verify FW` now also automatically registers it for its detected profile.
  - Added a shared once-per-version **Stock Firmware Required** prompt modal triggered automatically when selecting a missing-ROM profile in **Builder** or clicking **Run All 6 Stages** / **Boot Unicorn Emulator**.

### Added
- **Standalone macOS `.app` / `.dmg` / `.zip` build & verification target:**
  - `studio/paths.py`: Runtime path resolver supporting both source checkouts and frozen PyInstaller `.app` bundles (`~/Library/Application Support/Charmera Firmware Studio` writable data root).
  - `studio/desktop_app.py`: Standalone desktop launcher serving FastAPI + React UI inside a native macOS `WKWebView` window (`pywebview`) with browser fallback and `--headless` mode for automated verification.
  - `packaging/macos/make_icon.py`: Generates Kodak-Charmera-inspired `AppIcon.icns`.
  - `packaging/macos/charmera_studio.spec`: PyInstaller spec bundling `web/dist`, `firmware/`, `studio/profiles/*.json`, `studio/assets/stock_landscape_1440x1080.jpg`, `unicorn`, and `capstone` dynamic libraries.
  - `scripts/build_macos_app.sh` & `Makefile` (`macos-app`, `macos-verify`): Builds, ad-hoc signs, verifies, and packages `.dmg`, `.zip`, and `SHA256SUMS-macos.txt`.
  - `scripts/verify_macos_app.py`: Automated end-to-end verifier exercising the frozen `.app` binary (signature, DMG integrity, static UI, health, `1440×1080` preview, `SENSOR.TXT`, SHA fingerprint, ARM7TDMI build, and full 6-stage Unicorn + Capstone verification).
- **Documentation:** Added prominent **AS-IS / Early Alpha / Brick Risk / Zero Liability** disclaimer banner at the top of `README.md`.

### Note
- First public pre-release (`v0.0.1-alpha` / **Alpha 0.01**) consolidating features prototyped in `0.1.0`–`0.3.0`.

## [0.3.0] - 2026-12-29

### Added
- **Native `1440×1080` Preview Studio (`PreviewPage.tsx`, `PreviewSourceBar.tsx`):**
  - Bundled photorealistic AI-generated golden-hour lakeside landscape at exact native Kodak Charmera resolution (`studio/assets/stock_landscape_1440x1080.jpg`, `1440×1080` 4:3 RGB).
  - User image upload converter (`POST /api/preview/convert-upload`) with automatic EXIF orientation and `Fill 4:3 Crop` (`cover`) / `Fit with Letterbox` (`contain`) conversion to `1440×1080`.
  - Shared image source bar across **Preview Studio** (8th tab), **Filter Lab**, and **Frame Studio** with `Filtered` / `Original` / `Side-by-Side` comparison and lossless `1440×1080` PNG export.
- **Upgraded preview renderer (`studio/frames_codec.py`):**
  - Added `prepare_camera_image`, `load_stock_landscape`, and `render_film_look_preview` (fast YCbCr LUT mirroring `film_looks.c` EV, S-curve contrast, fade, WB, U/V offsets & gains, sharpness, and film grain).
  - Optimized `render_pixel_fx_preview` with C-backed Pillow (`BOX` downsample + tiled Bayer + `quantize` + `NEAREST` upscale) so `1440×1080` renders stay fast.
  - Scaled `render_kodak_frame_preview` proportionally to input resolution (`w / 800.0`) so both `800×600` and native `1440×1080` previews render crisp frames, sprockets, DX barcodes, and stamps.
- **API:** Added `GET /api/preview/stock-info`, `GET /api/preview/stock-image`, `POST /api/preview/convert-upload`, and extended `POST /api/preview/frame` with `mode="pipeline"`, `film_cfg`, `grain_override`, `source`, `fit_mode`, and `output_format`.
- **Tests:** Added `tests/test_preview_studio.py` (34/34 tests passing).

## [0.2.0] - 2026-12-29

### Added
- **Camera Version & Sensor Detector (`studio/camera_detect.py` + upgraded `studio/photo_id.py`):**
  - Strict JPEG template matcher (`0x590` `Generalplus/CBB3/20150615`, `0x270` bare `GPEncoder`, `0x340` `Kodak/Charmera` EXIF mod), IJG quality estimation, `exif-fix` copy detection, re-saved/edited rejection (`APP0`/`APP2`/`APP13`/`APP14`/`XMP`/`SOF2`/portrait), and `GP$322 Generalplus AviPackerV3 20140916` AVI signature check.
  - Full `SENSOR.TXT` I²C sensor-ID probe decoder supporting `0xA7 0x01` (16-bit `OV9732` `97 32 @ 0x36`), `0xA6 0x01` (8-bit `SP140A` `14 0A @ 0x3C`), `0xA5 0x01` bus scan, and legacy 2-byte / ASCII hex dumps.
  - Multi-photo & SD card (`DCIM/`, `HACKLOG.TXT`, `STUDIO.INI`, `HACK.INI`) scanner handling mixed pre/post-flash cards (oldest dated photo precedence + `SENSOR.TXT` definitive override).
  - Read-only USB camera & local removable volume detector (skips network shares) identifying Generalplus MSDC devices and flagging incompatible Buildwin OR1K clones (`0219:3280`, `05e3:f12b`).
- **Firmware Fingerprint & Compatibility Checker (`studio/fingerprint.py`):**
  - Computes full-file SHA-256/SHA-1/`SUM32`, official `0x000000–0x168FFF` SHA-1/SHA-256/`SUM32`, software-region, code-region, and ARM vector-table SHA-256, plus offset-independent SHA-256 verification of `SP140A` (124 B) and `OV9732` (672 B) sensor init tables.
  - Matches known clean and raw stock `v006`, `v008_test`, and `v012` dumps; rejects modified/community binaries, incompatible 1 MiB Buildwin clones, and corrupt files; warns against copying raw 2 MiB dumps directly onto SD root; checks `JH_5408*.bin` filename `SUM32`.
  - Records `base_firmware_fingerprint` inside every build's `MANIFEST.json`.
- **FastAPI endpoints & CLI commands:**
  - Endpoints: `POST /api/detect/photo`, `POST /api/detect/sensor-txt`, `POST /api/detect/usb`, `POST /api/detect/folder`, `POST /api/firmware/fingerprint` (with staging for `POST /api/build` via `uploaded_rom_id`).
  - CLI: `charmera-studio detect (--usb | --card | --photo | --sensor-txt)` and `charmera-studio fingerprint <fw.bin> [--target <profile>] [--sensor <SP140A|OV9732>]`.
- **React Studio GUI (`DetectPage.tsx` + `BuilderPage.tsx`):**
  - Added 7th tab **Detect & Verify FW** with one-click USB/SD scan, multi-photo/AVI analyzer, `SENSOR.TXT` decoder, full SHA fingerprint & integrity table, and handoff CTAs directly into Builder.
  - Added inline **Upload & Verify Base FW (.bin)** picker inside `BuilderPage.tsx`.
- **Tests:** Added `tests/test_detect_and_fingerprint.py` (30/30 tests passing).

## [0.1.0] - 2026-12-29

### Added
- **Multi-hardware profile registry (`studio/profiles/`)** supporting all three 1987 Kodak Charmera firmware revisions (`1987 Old v006 SP140A`, `1987 Old v008_test SP140A`, `1987 New v012 OV9732`) plus `millennium_template.json` and an automatic masked-instruction anchor & literal-pool profiler (`profiler.py`) for future Millennium / Millennium II dumps.
- **Modular ARM7TDMI custom firmware (`firmware/`)** with 160-byte SD boot loader (`loader.S`), `crt0` checksum seal + `FW_IS_TARGET()` guard, compile-time `FEAT_*` flags, and runtime `STUDIO.DAT` / `STUDIO.INI` configuration:
  - `film_looks.c`: 16 built-in film looks + up to 24 user-authored looks from `STUDIO.DAT`, ISP U/V offset & gain (`FW_GAIN_NORMAL / 32` auto-scaled), 128-word gamma S-curve + fade, EV/WB/sharpness controls.
  - `pixel_fx.c`: Clean-room MIT ordered 4×4/8×8 Bayer + RGB555 redmean LUT multi-palette pixelizer (`2×2` Detailed & `4×4` Soft), custom 2–8 color palettes, Color Lottery (`L1`–`L3`), and film grain.
  - `kodak_frame.c`: Procedural Kodak film rebate presets (`KODAK_NEG_AMBER`, `KODAK_NEG_DARK`, `KODAK_SLIDE`, `KODAK_BW`), **pixel-art frames** (`PIXEL_KODAK_FILM`, `PIXEL_HANDHELD`), and photon-noise + tick-seeded PRNG random stamper (`RANDOM_ROLL36`, `RANDOM_RANGE`, `SEQUENTIAL`, DX latent barcode, emulsion batch code, retro `'87` quartz date back).
  - `custom_frames.c`: Built-in `GP+` stock frames (`STRIP`, `DESKTOP`, `STICKERS`, `1987`) + unlimited SD-card `C:\FRAMES\*.FRM` transparent overlays with optional random-number stamp anchors.
  - `menu_osd.c`: In-camera `PLAY` quick-settings overlay menu, live film/frame name badge, and optional black capture flash cue.
  - `themes.c`: 13 built-in UI color/pattern themes + custom `RGB565` theme from `STUDIO.DAT`.
  - `ux_tweaks.c`: Boot-to-photo/video/menu, remember last filter/frame, sound mutes, flash override, burst mode, language lock, and stock filter visibility mask.
  - `restore.c`: Safe zero-write SD factory-restore trigger.
- **Python compiler, codec, emulator & verifier (`studio/`)**:
  - `frames_codec.py`: BT.601 PNG ↔ `GP420`, `Z_FIXED` `GPZP` (with `luma=140` transparency nudge), `PV00n` RGB565 thumbnails, `.FRM` packer, and instant preview renderer.
  - `compiler.py`: Compiles `loader.S` into safe `0x169000`-byte install/restore `JH_5408*.bin` images (optional JPEG Q92/Q95 and UVC webcam toggle), compiles feature-selected `HACK.BIN` (≤ 64 KiB), and bundles `STUDIO.DAT`, `STUDIO.INI`, `FRAMES/*.FRM`, `MANIFEST.json`, `SHA256SUMS`, and `sd_bundle_<profile>.zip`.
  - `emulator.py`: Multi-hardware Unicorn ARM7TDMI emulator (NOR flash stock SD updater, boot loader, interactive `160×80` `RGB565` LCD + button stepping, and full `GP420` capture with ISP register trace & heap guard canaries).
  - `verifier.py`: 6-stage fail-closed verification & emulator test suite across all targets including cross-hardware mismatch guard and 8-shot random stamp proof.
  - `photo_id.py`: `PICT*.JPG` sensor/firmware identifier + offline EXIF date fixer helper.
  - `server.py` & `cli.py`: FastAPI REST backend and `charmera-studio` CLI.
- **React + TypeScript + Vite Studio GUI (`web/`)** with 6 tabs: Builder, Filter Lab, Frame & Random Stamp Studio, Interactive Emulator, Verification Suite, and Millennium Dump Profiler.
- **Documentation**: `README.md` with full upstream credits, `docs/IMPLEMENTATION_PLAN.md`, and `AGENTS.md` doc-sync & safety invariants.
