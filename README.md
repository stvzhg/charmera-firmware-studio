# Charmera Firmware Studio

> [!CAUTION]
> **WARNING — PROVIDED "AS IS" · EARLY ALPHA DEVELOPMENT (`v0.0.1-alpha`) · USE AT YOUR OWN RISK**
>
> - This package and any precompiled release binaries are provided **"AS IS"**, without warranty of any kind, express or implied.
> - This project is still under **early alpha development**. There is **no guarantee of proper functionality**, stability, or compatibility with your device.
> - Modifying or flashing camera firmware carries a **real risk of permanently bricking, corrupting, or damaging your camera**.
> - The creator/author **does not promise proper function** and **takes no responsibility or liability whatsoever** for any damage, bricked hardware, data loss, or other harm caused by using this software or its outputs.

Modular custom firmware studio, GUI builder, **Kodak random-stamp film & pixel frame designer**, multi-hardware ARM7TDMI emulator, and fail-closed verification suite for the **Kodak Charmera** keychain digital camera (Generalplus `GPCV2247F`).

Supports **all three 1987 firmware revisions** out of the box and includes an automatic anchor-matching profiler + `GP+` asset extractor ready for **Millennium / Millennium II** dumps the moment you dump your camera's SPI flash.

> **Disclaimer & Safety Notice:** This project is independent and **not affiliated with, endorsed by, or sponsored by Kodak, Reto, or Generalplus**. Zero manufacturer firmware binaries are included or distributed in this repository. Modifying camera firmware carries a risk of bricking—always charge the battery, back up your flash chip when possible, and **never** copy a raw 2 MiB (`0x200000`) chip dump directly onto a microSD card as `JH_5408*.bin`.

---

## Architecture

```text
  React + Vite Studio GUI (web/)
            │
            ▼
  FastAPI Backend & CLI (studio/server.py, studio/cli.py)
     ├── Hardware Registry & Millennium Auto-Profiler (studio/profiles/)
     ├── Camera Version Detector (studio/camera_detect.py, photo_id.py)
     ├── Firmware SHA Fingerprint Verifier (studio/fingerprint.py)
     ├── ARM7TDMI Compiler & SD Bundler (studio/compiler.py)
     ├── GP420 / GPZP / .FRM Frame Codec (studio/frames_codec.py)
     ├── Multi-Hardware Unicorn Emulator (studio/emulator.py)
     └── 6-Stage Verification Test Suite (studio/verifier.py)
            │
            ▼
  Safe Flash Output (0x169000 B)         Hot-Swappable SD Payload (≤ 64 KiB)
  • JH_5408<stamp>_<sum>.bin (install)   • HACK.BIN  (loader.S target-guarded PIE)
  • JH_5408202505201029_<sum>.bin (rst)  • STUDIO.DAT (filters, palettes, frames)
                                         • STUDIO.INI + FRAMES/*.FRM
```

Why a **hybrid SD-loader** (`loader.S` + `HACK.BIN` + `STUDIO.DAT`)?
1. You only run the safe `0x169000`-byte SD updater **once** (the stock updater's trailing 64 KiB erase lands harmlessly on the settings block at `0x170000`, never wrapping around to `0x010000`).
2. Toggling features, editing film looks, adding custom Bayer pixel palettes, or creating new random-stamped Kodak film frames updates files on the SD card—**no reflashing SPI flash**.
3. Removing `HACK.BIN` (or booting without a card) cleanly disables every runtime modification.

---

## Hardware Support Matrix

| Profile ID | Camera Revision | Sensor | Factory Build | FW SHA-1 (`0x000000–0x168FFF`) | Runtime ID Guard | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `v006_sp140a` | **1987 Old (Wave 1)** | SuperPix `SP140A` | `v006` (Oct 14 2025) | `d1f21227…4a63` | `0xDEAD4 = 0x000DAC59` | Verified in Unicorn emulator |
| `v008_sp140a` | **1987 Old (Wave 2)** | SuperPix `SP140A` | `v008_test` (Nov 19 2025) | `91499bd3…3e33` | `0xDE760 = 0x000DA8E5` | Verified in Unicorn emulator |
| `v012_ov9732` | **1987 New** | OmniVision `OV9732` | `v012` (Jan 12 2026) | `2cc13517…5fce` | `0xDEB88 = 0x000DAD0D` | Verified in Unicorn emulator (`48/32` gain scale) |
| `gpcv2237_1987_template` | **1987 `GPCV2237_CardCam`** | *TBD* | *Awaiting dump* | *Auto-detected* | *Auto-mapped* | Future expansion via **Millennium Profiler** (`profiler.py`) |
| `millennium_template` | **Millennium / Millennium II** | `OV9732` (expected) | *Awaiting dump* | *Auto-detected* | *Auto-mapped* | Ready via **Millennium Profiler** (`profiler.py`) |

> **Important:** Hardware profiles never contain manufacturer firmware. Supply your own lawfully obtained clean stock dumps locally via `CHARMERA_STOCK_DIR` or upload them in the GUI.

---

## Feature Set

- **Camera Version & Sensor Detector (`studio/camera_detect.py`, `studio/photo_id.py`):** Detects `SP140A` (`v006`/`v008_test`) vs `OV9732` (`v012`, incl. Millennium II) via four methods:
  1. **USB & Mounted SD Card Scan:** Identifies genuine Generalplus MSDC cameras and flags incompatible Buildwin OR1K clones (`0219:3280`, `05e3:f12b`).
  2. **Strict JPEG / AVI Header Analysis:** Exact template matching (`0x590` `Generalplus/CBB3/20150615`, `0x270` bare `GPEncoder`, `0x340` `Kodak/Charmera` EXIF mod), IJG quality estimation, re-saved/edited rejection, `exif-fix` detection, mixed-card handling, and `AviPackerV3` AVI check.
  3. **SD Card / `DCIM/` Folder Scanner:** Combines `SENSOR.TXT`, `HACKLOG.TXT`, `STUDIO.INI`, `HACK.INI`, and photo dates into a unified verdict.
  4. **Definitive `SENSOR.TXT` I²C Probe Decoder:** Parses `0xA7 0x01` (16-bit `OV9732` `97 32 @ 0x36`), `0xA6 0x01` (8-bit `SP140A` `14 0A @ 0x3C`), `0xA5 0x01` bus scan, and legacy 2-byte reads.
- **Firmware Fingerprint & Compatibility Checker (`studio/fingerprint.py`):** Computes full-file SHA-256/SHA-1/`SUM32`, `0x000000–0x168FFF` firmware-region SHA-1/SHA-256/`SUM32`, code-region & ARM vector-table SHA-256, and offset-independent content verification of `SP140A`/`OV9732` sensor init tables. Detects known clean & raw stock dumps, flags already-modified/community images and incompatible Buildwin 1 MiB images, warns against copying raw 2 MiB dumps directly to SD root, and validates user-uploaded `.bin` files before compiling in the Builder.
- **Native `1440×1080` Preview Studio (`PreviewPage`, `studio/frames_codec.py`):** Preview **Film Looks**, **Bayer Pixelizer + Grain**, and **Kodak / Pixel Frames** individually or chained together at the Charmera's exact native `1440×1080` (`4:3`) still resolution. Choose between the bundled **AI-generated golden-hour landscape** (already native `1440×1080` — `studio/assets/stock_landscape_1440x1080.jpg`) or **any uploaded photo** (auto EXIF-oriented and converted to `1440×1080` with `Fill 4:3 Crop` or `Fit with Letterbox`), with `Filtered` / `Original` / `Side-by-Side` comparison and full-resolution PNG export.
- **Film Look Engine (`FEAT_FILM_LOOKS`):** 16 built-in Kodak/creative film stocks + up to 24 user-authored looks in `STUDIO.DAT` (ISP U/V offset & gain auto-scaled per sensor, 128-word gamma S-curve, black-lift fade, EV, WB, edge sharpness, stock filter visibility mask).
- **Ordered Bayer Pixelizer, Lottery & Grain (`FEAT_PIXEL_FX`):** Clean-room MIT 4×4/8×8 ordered Bayer + RGB555 redmean-weighted LUT pixelizer (`2×2` Detailed & `4×4` Soft block scales), built-in presets (Teal & Orange, Moss & Plum, Green Screen, GB 4-Green, Amber CRT, Red Darkroom, 1-bit Halftone) + custom 2–8 color palettes, Color Lottery (`L1`–`L3`), and film grain.
- **Kodak Film Frame & Random Number Stamper (`FEAT_KODAK_FRAMES`):**
  - Procedural film rebates: `KODAK_NEG_AMBER`, `KODAK_NEG_DARK`, `KODAK_SLIDE`, `KODAK_BW`.
  - **Pixel-art frames:** `PIXEL_KODAK_FILM` (chunky dithered film rebate, pixelated sprocket holes & pixel edge text) and `PIXEL_HANDHELD` (retro handheld/CRT bezel with corner brackets & status bar).
  - Entropy-seeded PRNG (`fw_ticks()` + 64-sample `GP420` sensor LSB hash + capture counter):
    - `RANDOM_ROLL36`: Random 35mm roll number `00`–`36` (`► 24` / `24A`), random 4-digit emulsion batch code, and **DX latent-image edge barcode** derived from the frame number.
    - `RANDOM_RANGE`: Custom `[min..max]` range with prefix/suffix formatting.
    - `SEQUENTIAL`: Uses the camera's `PICTnnnn` number.
    - Optional retro `'87`–`'99` 7-segment orange quartz date-back stamp.
- **Stock `GP+` & Unlimited Custom `.FRM` Frames (`FEAT_CUSTOM_FRAMES`):** Use the 4 built-in `GP+` frames (`STRIP`, `DESKTOP`, `STICKERS`, `1987`) on any filter, or import transparent PNGs to pack unlimited SD-card `C:\FRAMES\*.FRM` overlays with optional random-number stamp anchors (and optional `Z_FIXED` `GPZP` injection into `GP+`).
- **In-Camera Menu, Themes & UX Tweaks:** `PLAY` quick-settings overlay menu (`FEAT_MENU_OSD`), 13 built-in + custom `RGB565` UI themes (`FEAT_THEMES`), boot mode / sound mutes / flash override / burst / language lock / remember filter (`FEAT_UX_TWEAKS`), and zero-write safe factory restore (`FEAT_RESTORE`).
- **Charmera Studio Doctor (`GET /api/doctor`, `DoctorPage.tsx`):** Startup check prompt (with **"Do not show next time"** checkbox) and dedicated **Studio Doctor** tab diagnosing `arm-none-eabi-gcc`/`binutils` (with copyable setup command) and per-version stock firmware ROMs (with inline `Select .bin` picker for each version).
- **2-Stage Modular Pipeline Builder & Verifier:** Step 1 applies core firmware features (`menu_osd`, `themes`, `ux_tweaks`, `pixel_fx`, `custom_frames`, `restore`); Step 2 appends selected film filters (with or without frames), standalone Kodak/Pixel frames, built-in **Stock GP+ frames** (`STRIP`, `DESKTOP`, `STICKERS`, `1987`), and **Pixel Palettes** (registered as camera modes via `pixel_idx` so **UP/DOWN** cycles through them directly) into `STUDIO.DAT` (up to 48 modes, no combinatorial expansion). Compiling prompts for an output folder (defaulting to the standalone app's directory, with native **Browse…** picker) and provides a **Show in Finder / Explorer** button once complete. The Unicorn verifier tests every enabled feature and confirms every selected mode is present in the compiled ARM firmware.
- **Flash-Level Build Options:** Stock / High (`92/85/90`) / Ultra (`95/88/92`) JPEG quality and optional 1-instruction **UVC Webcam** patch (`0300001a` → `0000a0e1`) verified across `v006`, `v008_test`, and `v012`.
- **6-Stage Fail-Closed Verifier & Multi-Hardware Emulator:** Tests static flash safety, NOR-flash SD updater install & byte-exact factory restore, loader execution & cross-hardware mismatch guard, Capstone patch audit, filter/menu execution (`48/32` gain scaling), and 8-shot random Kodak frame captures with buffer guard canaries.

---

## Quickstart

### Prerequisites
- Python **3.11+** (tested with 3.13)
- **Arm GNU Toolchain** (`arm-none-eabi-gcc`, `arm-none-eabi-as`, `arm-none-eabi-ld`, `arm-none-eabi-objcopy`, `arm-none-eabi-objdump`, `arm-none-eabi-nm`)
  - macOS: `brew install arm-none-eabi-gcc`
- Node.js **20+** (only needed to rebuild `web/dist`)

### Setup & Launch GUI
```bash
git clone https://github.com/stvzhg/charmera-firmware-studio.git
cd charmera-firmware-studio

python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Build frontend (if not already built)
cd web && npm install && npm run build && cd ..

# Launch Studio GUI + API at http://127.0.0.1:8408
./charmera-studio serve
```

### CLI Usage
```bash
# Identify camera sensor family from an original PICT*.JPG
./charmera-studio identify path/to/PICT0001.JPG

# Multi-source camera detection (USB/SD card, folder, photos/AVI, or SENSOR.TXT)
./charmera-studio detect --usb
./charmera-studio detect --card /Volumes/CHARMERA
./charmera-studio detect --photo path/to/PICT0001.JPG path/to/PICT0002.JPG
./charmera-studio detect --sensor-txt path/to/SENSOR.TXT

# Verify SHA fingerprints & hardware compatibility of a user-provided firmware .bin
./charmera-studio fingerprint path/to/firmware.bin --target v012_ov9732 --sensor OV9732

# Build & verify a target profile
./charmera-studio build --profile v012_ov9732 --stock path/to/charmera-v012-2026-01-12-clean.bin --out dist/v012
./charmera-studio verify --build-dir dist/v012 --stock path/to/charmera-v012-2026-01-12-clean.bin

# Auto-profile a new dump (e.g., Millennium II SPI flash dump)
./charmera-studio profile-dump path/to/millennium2.bin --ref-profile v012_ov9732 --extract-assets out/m2_assets
```

### Standalone macOS Application (`.app` / `.dmg` / `.zip`)
```bash
# Install macOS packaging extras
pip install -e ".[macos]"

# Build & ad-hoc sign dist/Charmera Firmware Studio.app, .dmg, and .zip
make macos-app    # or ./scripts/build_macos_app.sh

# Verify the frozen .app end-to-end (UI, 1440x1080 preview, SENSOR.TXT, SHA, build, Unicorn verify)
make macos-verify
```
> **Note:** Detection, SHA fingerprinting, the native `1440×1080` Preview Studio, and the bundled React UI run out of the box inside `Charmera Firmware Studio.app`. Compiling custom ARM7TDMI firmware images requires the Arm GNU Toolchain (`brew install arm-none-eabi-gcc`). Place your lawfully obtained stock ROMs in `~/Library/Application Support/Charmera Firmware Studio/stock-firmware/` (or set `CHARMERA_STOCK_DIR`).

### Run Verification Test Suite
```bash
.venv/bin/pytest -v
```

---

## Credits & Upstream Ecosystem

This studio synthesizes ideas, reverse-engineering findings, and community standards from the following Kodak Charmera open-source projects:

- **[Hyperlite-Media/charmera-film-mods](https://github.com/Hyperlite-Media/charmera-film-mods)** (*MIT*) — Pioneered the `HACK.BIN` SD-card loader architecture, film look controls, sprocket film border concept, in-camera `PLAY` menu, and safe `0x169000` SD update sizing.
- **[99z/charmera-ex](https://github.com/99z/charmera-ex)** (*0BSD / MIT*) — Multi-build address mapping (`v008` & `v012`), `48/32` chroma gain scaling insight, Unicorn emulator harness, 13 UI themes, stock `GP+` frame loading, Color Lottery, grain, and `v012` Millennium Edition verification.
- **[ctrlaltjakub/hackmera](https://github.com/ctrlaltjakub/hackmera)** (*0BSD / MIT*) — Web-based film simulation lab UX, configurable stock filter masking, `STUDIO.DAT`/binary config packing inspiration, and direct-transfer workflow ideas.
- **[daemond-dev/charmera-toolkit](https://github.com/daemond-dev/charmera-toolkit)** (*MIT*) — Fail-closed verification philosophy, `PICT*.JPG` sensor identification rules, `GP+` / `GPZP` (`Z_FIXED`, `luma=140`) frame format specs, EXIF date repair logic, and hardware SPI backup/recovery documentation.
- **[filmicgaze/charmera-raw](https://github.com/filmicgaze/charmera-raw)** (*MIT*) — `OV9732` `v012` open-gate sensor research and exposure/verification rigor.
- **[yeahdef/charmera-print](https://github.com/yeahdef/charmera-print)** (*MIT*) — Photo header checks, USB mode transition notes, and `v012`/`v006` build-script validation patterns.
- **[benbadio/keychain-camera-plus](https://github.com/benbadio/keychain-camera-plus)** (*MIT*) — Single-instruction `U_DISK.GPZ` → `PC_CAM.GPZ` USB-C UVC webcam patch (`0300001a` → `0000a0e1`), extended and verified here across `v006`, `v008_test`, and `v012`.
- **[Demon0H/charmera-more-pixel-filters](https://github.com/Demon0H/charmera-more-pixel-filters)** (*MITNC-1.0*) — Cited for conceptual inspiration (dual-scale Bayer pixel filter presets) and `v006`/`v012` hardware findings only. **Zero code from that repository is copied or included here**; our ordered Bayer + RGB555 redmean-LUT pixelizer is implemented clean-room under MIT (inspired by the MIT `retro-pixelizer` concept).
- **[Khimira/Project-Sirius](https://github.com/Khimira/Project-Sirius)** — Early static triage (`SPII` container & entropy analysis) reference.
- **[the-dumping-grounds](https://github.com/the-dumping-grounds)** — Clean public reference stock firmware archives for repair and offline verification:
  - [`charmera-firmware-v006`](https://github.com/the-dumping-grounds/charmera-firmware-v006) (`SP140A` Wave 1)
  - [`charmera-firmware-v008_test`](https://github.com/the-dumping-grounds/charmera-firmware-v008_test) (`SP140A` Wave 2)
  - [`charmera-firmware-v012`](https://github.com/the-dumping-grounds/charmera-firmware-v012) (`OV9732`)
- **[azbezd/charmera-sboy](https://github.com/azbezd/charmera-sboy)** (*MIT*) — Buildwin OR1K alternate-hardware research reference *(explicitly noted: **incompatible** with Generalplus `GPCV2247F` Kodak Charmera cameras)*.

---

## Documentation

- [Implementation Plan](docs/IMPLEMENTATION_PLAN.md)
- [Agent & Contributor Guidelines](AGENTS.md)
- [Changelog](CHANGELOG.md)

## License

All original code, documentation, and tooling in this repository are licensed under the **[MIT License](LICENSE)**. Third-party names and trademarks belong to their respective owners; Kodak firmware binaries are excluded.
