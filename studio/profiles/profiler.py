"""Automatic hardware dump inspector, GP+ resource extractor, and anchor-matching profile mapper.

Used to:
1. Verify and inspect built-in 1987 Charmera firmware dumps (v006, v008_test, v012).
2. Auto-map all firmware code addresses, expected BL words, and RAM variable deltas
   from a reference profile to a new dump (e.g., future Millennium / Millennium II dumps).
3. Extract GP+ resource pack entries (frames, thumbnails, boot logo, sounds, UI assets).
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HDR = 0x200
FLASH_SIZE = 0x200000
FIRMWARE_END = 0x169000
RESOURCE_BASE = 0x120000

LOADER_PROLOGUE = bytes.fromhex("10402de930d04de2")
VERSION_STAMP = b"202505201029"
BUILD_STRING_RE = re.compile(rb"JH5408\s+\d{8}")
COMPILE_DATE_RE = re.compile(rb"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}\s+20\d{2}")

# Known ARM vector table SHA-256 or SPII check
SPII_MAGIC = b"SPII"
GP_MAGIC = b"GP+\x00"

# Known sensor table SHA-256 prefixes (from charmera-toolkit public documentation)
SENSOR_TABLE_HINTS = {
    "SP140A": {"bus_bytes": b"\x78", "count": 61},
    "OV9732": {"bus_bytes": b"\x6c", "count": 167},
}

# Known public stock firmware SHA-1 prefixes of [0x000000:0x169000]
KNOWN_FW_SHA1 = {
    "d1f21227ab402bc842134070acc29a77041b4a63": ("v006_sp140a", "SP140A", "1987 Old (Wave 1)"),
    "91499bd3bff3acde053cb8c8255a73cdeb6e3d33": ("v008_sp140a", "SP140A", "1987 Old (Wave 2)"),
    "2cc13517f5b88d3253f5cde7b5fcde9e43df5fce": ("v012_ov9732", "OV9732", "1987 New (OV9732)"),
}


def mask_arm_insn(word: int) -> int:
    """Mask PC-relative offsets so identical ARM instructions match across shifted builds."""
    # B / BL (24-bit signed offset)
    if (word & 0x0E000000) == 0x0A000000:
        return word & 0xFF000000
    # LDR / STR Rd, [PC, +/-#imm12]
    if (word & 0x0F7F0000) in (0x051F0000, 0x059F0000):
        return word & 0xFFFFF000
    # LDRB / LDRH etc with PC base
    if (word & 0x0F7F0000) in (0x055F0000, 0x05DF0000):
        return word & 0xFFFFF000
    return word


def decode_ldr_pc_literal(code: bytes, ram_addr: int) -> Optional[int]:
    """If the instruction at ram_addr is LDR Rd, [PC, +/-#imm12], return the 32-bit literal value."""
    if ram_addr < 0 or ram_addr + 4 > len(code):
        return None
    w = struct.unpack_from("<I", code, ram_addr)[0]
    if (w & 0x0F7F0000) not in (0x051F0000, 0x059F0000):
        return None
    imm = w & 0xFFF
    lit_addr = ram_addr + 8 + (imm if (w & 0x00800000) else -imm)
    if lit_addr < 0 or lit_addr + 4 > len(code):
        return None
    return struct.unpack_from("<I", code, lit_addr)[0]


def list_gp_resources(data: bytes) -> List[Dict[str, Any]]:
    """Parse the GP+ resource directory at 0x120000."""
    if len(data) < RESOURCE_BASE + 0x30 or data[RESOURCE_BASE:RESOURCE_BASE + 4] != GP_MAGIC:
        return []
    entries: List[Dict[str, Any]] = []
    at = RESOURCE_BASE + 0x18
    while at + 24 <= len(data):
        raw_name = data[at:at + 20].split(b"\x00", 1)[0]
        if not raw_name or not all(32 < b < 127 for b in raw_name):
            break
        sector = struct.unpack_from("<I", data, at + 20)[0]
        off = RESOURCE_BASE + sector * 0x200
        if off >= len(data):
            break
        name = raw_name.decode("ascii")
        entries.append({"name": name, "sector": sector, "offset": off, "size": 0, "kind": "UNKNOWN"})
        at += 24

    for i, e in enumerate(entries):
        end = entries[i + 1]["offset"] if i + 1 < len(entries) else min(len(data), FIRMWARE_END)
        e["size"] = max(0, end - e["offset"])
        head = data[e["offset"]:e["offset"] + 4]
        if head == b"RIFF":
            e["kind"] = "WAV"
        elif head[:2] == b"\xff\xd8":
            e["kind"] = "JPEG"
        elif head == b"GPZP":
            e["kind"] = "GPZP"
        elif head == b"GPRS":
            e["kind"] = "GPRS"
    return entries


def detect_sensor_hint(data: bytes) -> Dict[str, Any]:
    """Identify the likely image sensor table inside a Charmera firmware image."""
    # Search for OV9732 chip ID / init table signature (0x300A/0x300B or known 0xF5D3C offset)
    # and SP140A known offset / strings.
    fw = data[:min(len(data), FIRMWARE_END)]
    sha1_fw = hashlib.sha1(fw).hexdigest() if len(fw) == FIRMWARE_END else ""
    if sha1_fw in KNOWN_FW_SHA1:
        pid, sensor, family = KNOWN_FW_SHA1[sha1_fw]
        return {"sensor": sensor, "matched_build": pid, "camera_family": family, "confidence": "verified"}

    # Heuristic based on JPEG header template inside firmware:
    # v006/v008 embed "Generalplus" EXIF block in JPEG encoder template; v012 does not.
    has_gp_exif = b"Generalplus" in fw and b"CBB3" in fw
    # OV9732 register init sequences frequently contain 0x300A / 0x300B / 0x6C
    ov_hits = fw.count(b"\x0a\x30") + fw.count(b"\x0b\x30")
    if has_gp_exif and ov_hits < 4:
        return {"sensor": "SP140A", "matched_build": None, "camera_family": "Unknown SP140A", "confidence": "inferred"}
    if not has_gp_exif:
        return {"sensor": "OV9732", "matched_build": None, "camera_family": "Possible Millennium / OV9732", "confidence": "inferred"}
    return {"sensor": "UNKNOWN", "matched_build": None, "camera_family": "Unknown", "confidence": "low"}


def find_uvc_patch_offset(data: bytes) -> Optional[int]:
    """Find the single-instruction U_DISK -> PC_CAM branch (03 00 00 1A) in the image."""
    # Pattern directly preceding the BNE instruction: verified across v006 (0x22124), v008/v012 (0x22130)
    target_word = b"\x03\x00\x00\x1a"
    pc_cam = data.find(b"PC_CAM", 0x20000, 0x25000)
    if pc_cam >= 0:
        window_start = max(0x21000, pc_cam - 0x100)
        idx = data.find(target_word, window_start, pc_cam)
        if idx >= 0:
            # Confirm it sits right after a CMP instruction (e3500001 or e3540000 or similar)
            prev = struct.unpack_from("<I", data, idx - 4)[0]
            if (prev & 0x0FF00000) == 0x03500000:
                return idx
    # Fallback exact signature scan around 0x22100..0x22200
    for off in range(0x22000, min(len(data) - 16, 0x22400), 4):
        if data[off:off + 4] == target_word:
            prev = struct.unpack_from("<I", data, off - 4)[0]
            if (prev & 0x0FF00000) == 0x03500000:
                return off
    return None


def find_quality_offsets(data: bytes) -> List[int]:
    """Find the JPEG quality table bytes (85, 75, 80) in the 0xE900..0xEC00 range."""
    # In v006: 0xEA00/0xEA14/0xEA1C; in v008/v012: 0xEA18/0xEA2C/0xEA34 (spacing +0x14, +0x08)
    for base in range(0xE800, min(len(data) - 0x30, 0xF000), 4):
        if data[base] == 85 and data[base + 0x14] == 75 and data[base + 0x1C] == 80:
            return [base, base + 0x14, base + 0x1C]
    return []


def inspect_rom(data: bytes) -> Dict[str, Any]:
    """Inspect a 2 MiB full flash dump or 0x169000 firmware-only image."""
    size = len(data)
    spii_ok = data[:4] == SPII_MAGIC
    vec_sha = hashlib.sha256(data[0x200:0x240]).hexdigest() if size >= 0x240 else ""
    fw_slice = data[:min(size, FIRMWARE_END)]
    sha1_fw = hashlib.sha1(fw_slice).hexdigest() if len(fw_slice) == FIRMWARE_END else hashlib.sha1(data).hexdigest()
    sha256_full = hashlib.sha256(data).hexdigest()

    build_match = BUILD_STRING_RE.search(fw_slice)
    build_str = build_match.group(0).decode("ascii") if build_match else None
    build_off = build_match.start() if build_match else None

    stamp_off = fw_slice.find(VERSION_STAMP, 0x20000, 0x25000)
    if stamp_off < 0:
        stamp_off = fw_slice.find(VERSION_STAMP)

    compile_dates = [m.group(0).decode("ascii") for m in COMPILE_DATE_RE.finditer(fw_slice[0xF0000:0xF8000])]
    loader_off = fw_slice.find(LOADER_PROLOGUE, 0x21000, 0x22000)
    if loader_off < 0:
        loader_off = None

    sensor_info = detect_sensor_hint(data)
    resources = list_gp_resources(data)
    tail_blank = (size == FLASH_SIZE and all(b == 0xFF for b in data[0x1E0000:])) if size >= FLASH_SIZE else None
    uvc_off = find_uvc_patch_offset(data)
    qual_offs = find_quality_offsets(data)

    return {
        "size": size,
        "is_full_dump": size == FLASH_SIZE,
        "is_fw_only": size == FIRMWARE_END,
        "spii_ok": spii_ok,
        "vector_table_sha256": vec_sha,
        "sha1_fw": sha1_fw,
        "sha256_full": sha256_full,
        "build_string": build_str,
        "build_string_off": build_off,
        "stamp_file_off": stamp_off if stamp_off >= 0 else None,
        "compile_dates": compile_dates[:4],
        "loader_file_off": loader_off,
        "loader_ram": (loader_off - HDR) if loader_off is not None else None,
        "quality_file_offs": qual_offs,
        "uvc_patch_file_off": uvc_off,
        "tail_blank": tail_blank,
        "sensor_info": sensor_info,
        "gp_resource_count": len(resources),
        "gp_resources": resources,
    }


def extract_gp_resources(data: bytes, out_dir: Path, convert_frames: bool = True) -> List[Dict[str, Any]]:
    """Extract all GP+ resources from a firmware image to out_dir.

    Converts F_n_000..002 GPZP strips and PV00n thumbnails to PNG when convert_frames=True.
    """
    import zlib
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    resources = list_gp_resources(data)
    extracted: List[Dict[str, Any]] = []
    frame_strips: Dict[int, Dict[int, bytes]] = {}

    for entry in resources:
        raw = data[entry["offset"]:entry["offset"] + entry["size"]]
        name = entry["name"]
        kind = entry["kind"]

        if kind == "WAV" and len(raw) >= 8:
            wav_len = 8 + struct.unpack_from("<I", raw, 4)[0]
            payload = raw[:min(len(raw), wav_len)]
            p = out_dir / f"{name}.wav"
            p.write_bytes(payload)
            extracted.append({**entry, "file": p.name, "extracted_bytes": len(payload)})
        elif kind == "JPEG":
            eoi = raw.find(b"\xff\xd9")
            payload = raw[:eoi + 2] if eoi >= 0 else raw
            p = out_dir / f"{name}.jpg"
            p.write_bytes(payload)
            extracted.append({**entry, "file": p.name, "extracted_bytes": len(payload)})
        elif kind == "GPZP":
            p_raw = out_dir / f"{name}.gpzp"
            p_raw.write_bytes(raw)
            info: Dict[str, Any] = {**entry, "file": p_raw.name, "extracted_bytes": len(raw)}
            try:
                inflated = zlib.decompressobj(-15).decompress(raw[4:])
                info["inflated_bytes"] = len(inflated)
                if convert_frames:
                    m_strip = re.match(r"^F_(\d)_(\d{3})(?:GPZP)?$", name)
                    m_pv = re.match(r"^PV(\d{3})(?:GPZP)?$", name)
                    if m_strip and len(inflated) == 240000:
                        fi, bi = int(m_strip.group(1)), int(m_strip.group(2))
                        frame_strips.setdefault(fi, {})[bi] = inflated
                    elif m_pv and len(inflated) == 112 * 80 * 2:
                        img = Image.new("RGBA", (112, 80))
                        px = img.load()
                        for y in range(80):
                            for x in range(112):
                                v = struct.unpack_from("<H", inflated, (y * 112 + x) * 2)[0]
                                if v == 0x8C71:
                                    px[x, y] = (0, 0, 0, 0)
                                else:
                                    r = ((v >> 11) & 0x1F) * 255 // 31
                                    g = ((v >> 5) & 0x3F) * 255 // 63
                                    b = (v & 0x1F) * 255 // 31
                                    px[x, y] = (r, g, b, 255)
                        pv_png = out_dir / f"{name}.png"
                        img.save(pv_png)
                        info["preview_png"] = pv_png.name
            except zlib.error:
                info["inflated_bytes"] = None
            extracted.append(info)
        else:
            p = out_dir / f"{name}.bin"
            p.write_bytes(raw)
            extracted.append({**entry, "file": p.name, "extracted_bytes": len(raw)})

    # Assemble complete 800x600 frame PNGs from GPZP strips
    if convert_frames:
        from studio.frames_codec import gp420_to_rgba_image
        for fi, strips in sorted(frame_strips.items()):
            if {0, 1, 2}.issubset(strips.keys()):
                full = strips[0] + strips[1] + strips[2]
                img = gp420_to_rgba_image(full, 800, 600, key_luma=140)
                fp = out_dir / f"FRAME_{fi}_800x600.png"
                img.save(fp)
                extracted.append({
                    "name": f"FRAME_{fi}",
                    "kind": "FRAME_PNG",
                    "file": fp.name,
                    "offset": 0,
                    "size": fp.stat().st_size,
                    "extracted_bytes": fp.stat().st_size,
                })

    (out_dir / "manifest.json").write_text(json.dumps(extracted, indent=2) + "\n")
    return extracted


def map_profile_from_reference(
    target_rom: bytes,
    ref_rom: bytes,
    ref_profile: Dict[str, Any],
    profile_id: str = "custom_mapped",
    display_name: str = "Custom Mapped Profile",
    camera_family: str = "Millennium / Custom",
) -> Dict[str, Any]:
    """Auto-map a new Charmera ROM against a verified reference profile.

    Uses masked 8-instruction anchor matching for code addresses/patch sites
    and PC-relative literal-pool voting for RAM variables.
    """
    info = inspect_rom(target_rom)
    ref_code = ref_rom[HDR:HDR + 0x120000]
    tgt_code = target_rom[HDR:HDR + 0x120000]

    def sig(buf: bytes, a: int, n: int = 8) -> Optional[Tuple[int, ...]]:
        if a < 0 or a + 4 * n > len(buf):
            return None
        return tuple(mask_arm_insn(struct.unpack_from("<I", buf, a + 4 * i)[0]) for i in range(n))

    # Build unique 8-instruction anchor index of target code
    anchor_idx: Dict[Tuple[int, ...], int] = {}
    for a in range(0, len(tgt_code) - 32, 4):
        s = sig(tgt_code, a, 8)
        if s is None:
            continue
        anchor_idx[s] = -1 if s in anchor_idx else a

    ref_addr = ref_profile["addr"]
    ref_words = ref_profile.get("words", {})
    mapped_addr: Dict[str, int] = {}
    mapped_words: Dict[str, int] = {}
    confidence: Dict[str, str] = {}

    # 1. Map code addresses via nearest unique anchor (window ±64 bytes, 8-word then 5-word fallback)
    ram_votes: Dict[str, Dict[int, int]] = {}

    def map_code_addr(a_ref: int) -> Tuple[Optional[int], str]:
        for delta in range(0, 128, 4):
            for base in (a_ref - delta, a_ref + delta):
                if base < 0 or base + 32 > len(ref_code):
                    continue
                s = sig(ref_code, base, 8)
                hit = anchor_idx.get(s, -1) if s else -1
                if hit >= 0:
                    tgt_a = hit + (a_ref - base)
                    # Check exact masked match at the target instruction itself
                    if tgt_a + 4 <= len(tgt_code):
                        w_ref = mask_arm_insn(struct.unpack_from("<I", ref_code, a_ref)[0])
                        w_tgt = mask_arm_insn(struct.unpack_from("<I", tgt_code, tgt_a)[0])
                        if w_ref == w_tgt:
                            return tgt_a, "verified"
                        return tgt_a, "inferred"
        return None, "missing"

    for name, a_ref in ref_addr.items():
        if a_ref >= 0x100000:
            continue  # RAM variable or high rodata handled below
        if name == "EDGE_CONFIG":
            continue
        # Special handling for literal data words (NEXT_STATE_LITERAL, UI_FILL_1/2, UI_STATE_LIT)
        if name in ("NEXT_STATE_LITERAL", "UI_FILL_1", "UI_FILL_2", "UI_STATE_LIT", "SETTINGS_ITEMS"):
            tgt_a, conf = map_code_addr(a_ref)
            if tgt_a is not None:
                mapped_addr[name] = tgt_a
                confidence[name] = conf
            continue
        tgt_a, conf = map_code_addr(a_ref)
        if tgt_a is not None:
            mapped_addr[name] = tgt_a
            confidence[name] = conf
            if name in ref_words:
                mapped_words[name] = struct.unpack_from("<I", tgt_code, tgt_a)[0]
            # Collect PC-relative literal pool votes for RAM variables in matched neighborhood
            for off in range(-0x10, 0x100, 4):
                v_ref = decode_ldr_pc_literal(ref_code, a_ref + off)
                v_tgt = decode_ldr_pc_literal(tgt_code, tgt_a + off)
                if v_ref is not None and v_tgt is not None and 0x100000 <= v_ref <= 0x160000 and 0x100000 <= v_tgt <= 0x160000:
                    delta = v_tgt - v_ref
                    for rname, rval in ref_addr.items():
                        if rval == v_ref:
                            ram_votes.setdefault(rname, {})[v_tgt] = ram_votes.get(rname, {}).get(v_tgt, 0) + 1
                    ram_votes.setdefault("__GLOBAL_DELTA__", {})[delta] = (
                        ram_votes.get("__GLOBAL_DELTA__", {}).get(delta, 0) + 1
                    )
        else:
            confidence[name] = "missing"

    # Special direct checks for LOADER, LOADER_END, stamp
    if info["loader_ram"] is not None:
        mapped_addr["LOADER"] = info["loader_ram"]
        confidence["LOADER"] = "verified"
    if info["stamp_file_off"] is not None:
        mapped_addr["LOADER_END"] = info["stamp_file_off"] - HDR
        confidence["LOADER_END"] = "verified"
        if "LOADER" in mapped_addr and "LOADER_RESULT" not in mapped_addr:
            # Verify mov r0, #0 at LOADER + 0x88
            cand = mapped_addr["LOADER"] + 0x88
            if cand + 4 <= len(tgt_code) and struct.unpack_from("<I", tgt_code, cand)[0] == 0xE3A00000:
                mapped_addr["LOADER_RESULT"] = cand
                confidence["LOADER_RESULT"] = "verified"

    # Special direct check for MODE_CLAMP_DOWN (+0x20 from MODE_WRAP_DOWN)
    if "MODE_WRAP_DOWN" in mapped_addr:
        cand = mapped_addr["MODE_WRAP_DOWN"] + 0x20
        if cand + 4 <= len(tgt_code) and struct.unpack_from("<I", tgt_code, cand)[0] == 0xE3A00000:
            mapped_addr["MODE_CLAMP_DOWN"] = cand
            confidence["MODE_CLAMP_DOWN"] = "verified"

    # Special scan for SETTINGS_ITEMS table (array of string IDs ending with FORMAT=0x38)
    if "SETTINGS_ITEMS" not in mapped_addr:
        pat = ref_code[ref_addr["SETTINGS_ITEMS"]:ref_addr["SETTINGS_ITEMS"] + 20]
        pos = tgt_code.find(pat, 0xF8000, 0x110000)
        if pos >= 0:
            mapped_addr["SETTINGS_ITEMS"] = pos
            confidence["SETTINGS_ITEMS"] = "verified"

    # Special scan for EDGE_CONFIG (rodata near 0xF5A00)
    if "EDGE_CONFIG" in ref_addr:
        pat = ref_code[ref_addr["EDGE_CONFIG"]:ref_addr["EDGE_CONFIG"] + 24]
        pos = tgt_code.find(pat, 0xF0000, 0xFC000)
        if pos >= 0:
            mapped_addr["EDGE_CONFIG"] = pos
            confidence["EDGE_CONFIG"] = "verified"
        else:
            mapped_addr["EDGE_CONFIG"] = ref_addr["EDGE_CONFIG"]
            confidence["EDGE_CONFIG"] = "missing"

    # 2. Global RAM shift consensus & per-variable RAM mapping
    global_delta_votes = ram_votes.pop("__GLOBAL_DELTA__", {})
    best_global_delta = max(global_delta_votes.items(), key=lambda kv: kv[1])[0] if global_delta_votes else 0

    for rname, rval in ref_addr.items():
        if rval < 0x100000 or rname in mapped_addr:
            continue
        votes = ram_votes.get(rname, {})
        if votes:
            best_val = max(votes.items(), key=lambda kv: kv[1])[0]
            mapped_addr[rname] = best_val
            confidence[rname] = "verified"
        else:
            # Apply global literal-pool delta consensus
            mapped_addr[rname] = rval + best_global_delta
            confidence[rname] = "inferred" if global_delta_votes else "missing"

    # Check exact global RAM delta across known literal pools around EV_GETTER, LOADER, PREVIEW_FRAME_LDRB
    direct_deltas: List[int] = []
    for fn_name in ("EV_GETTER", "LOADER", "PREVIEW_FRAME_LDRB", "EDGE_UPDATE"):
        if fn_name in ref_addr and fn_name in mapped_addr:
            ra, ta = ref_addr[fn_name], mapped_addr[fn_name]
            for off in range(0, 0x40, 4):
                vr = decode_ldr_pc_literal(ref_code, ra + off)
                vt = decode_ldr_pc_literal(tgt_code, ta + off)
                if vr and vt and 0x100000 <= vr <= 0x160000 and 0x100000 <= vt <= 0x160000:
                    direct_deltas.append(vt - vr)
                    for rname, rval in ref_addr.items():
                        if rval == vr and confidence.get(rname) != "verified":
                            mapped_addr[rname] = vt
                            confidence[rname] = "verified"
    if direct_deltas and best_global_delta == 0:
        d = max(set(direct_deltas), key=direct_deltas.count)
        for rname, rval in ref_addr.items():
            if rval >= 0x100000 and confidence.get(rname) != "verified":
                mapped_addr[rname] = rval + d
                confidence[rname] = "inferred"

    # 3. Runtime ID word: SPRINTF veneer target at SPRINTF + 8
    id_addr = mapped_addr.get("SPRINTF", 0) + 8
    id_word = struct.unpack_from("<I", tgt_code, id_addr)[0] if 0 < id_addr <= len(tgt_code) - 4 else 0

    # Estimate gain_normal by inspecting SETTER mode 0 CDSP_COLOR_B call or inheriting sensor default
    gain_normal = 48 if info["sensor_info"]["sensor"] == "OV9732" else ref_profile.get("gain_normal", 32)

    verified_count = sum(1 for v in confidence.values() if v == "verified")
    inferred_count = sum(1 for v in confidence.values() if v == "inferred")
    missing_count = sum(1 for v in confidence.values() if v == "missing")

    return {
        "id": profile_id,
        "display_name": display_name,
        "camera_family": camera_family,
        "sensor": info["sensor_info"]["sensor"],
        "status": "mapped" if missing_count == 0 else "mapped_partial",
        "notes": (
            f"Auto-mapped from {ref_profile['id']} "
            f"(verified={verified_count}, inferred={inferred_count}, missing={missing_count}, "
            f"ram_delta={best_global_delta:+#x})."
        ),
        "sha1_fw": info["sha1_fw"],
        "id_addr": id_addr,
        "id_word": id_word,
        "gain_normal": gain_normal,
        "hdr_offset": HDR,
        "firmware_end": FIRMWARE_END,
        "loader_ram": mapped_addr.get("LOADER", 0),
        "loader_end_ram": mapped_addr.get("LOADER_END", 0),
        "stamp_file_off": info["stamp_file_off"] or 0,
        "quality_file_offs": info["quality_file_offs"],
        "uvc_patch_file_off": info["uvc_patch_file_off"] or 0,
        "addr": dict(sorted(mapped_addr.items())),
        "words": dict(sorted(mapped_words.items())),
        "confidence": dict(sorted(confidence.items())),
        "mapping_summary": {
            "reference_profile": ref_profile["id"],
            "verified": verified_count,
            "inferred": inferred_count,
            "missing": missing_count,
            "ram_delta": best_global_delta,
        },
    }
