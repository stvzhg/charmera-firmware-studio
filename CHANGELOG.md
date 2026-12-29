# Changelog

All notable changes to **Charmera Firmware Studio** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
