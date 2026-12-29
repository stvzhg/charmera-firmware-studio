"""Multi-hardware Unicorn ARM7TDMI emulator for Kodak Charmera firmware.

Supports any registered profile (v006_sp140a, v008_sp140a, v012_ov9732, or imported Millennium).
Provides:
1. emulate_updater(): runs the camera's own ARM stock SD updater on a virtual 2 MiB NOR flash chip.
2. emulate_loader(): runs loader.S with mocked SD card (missing, corrupt, valid HACK.BIN).
3. InteractiveSession: persistent ARM session supporting live button presses (PLAY, UP, DOWN,
   SHUTTER, POWER), 160x80 RGB565 LCD preview, full GP420 capture with guard canaries,
   ISP register trace, and Capstone patch disassembly.
"""
from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import capstone
from PIL import Image
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM, Uc, UcError
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
)

from studio.frames_codec import (
    gp420_to_rgba_image,
    image_to_png_bytes,
    make_test_photo,
    rgba_image_to_gp420,
)

HDR = 0x200
RAM_SIZE = 0x1B0000
CHIP_SIZE = 0x200000
PAYLOAD_BASE = 0x400000
STACK_TOP = 0x510000
STOP_ADDR = 0x600000
FRAME_ADDR = 0x700000
GP420_BASE = 0x2000000
HEAP_BASE = 0x1000000
FAKE_CTX = 0x300000

CANARY_BYTES = b"\xA5\x5A\xC3\x3C" * 64  # 256-byte guard canary before & after GP420

MSG_SHUTTER = 0x7001
MSG_DOWN = 0x7002
MSG_UP = 0x7003
MSG_PLAY = 0x7061
MSG_POWER = 0x7063


def _disasm_word(md: capstone.Cs, raw4: bytes, addr: int) -> str:
    ins = next(md.disasm(raw4, addr), None)
    return f"{ins.mnemonic} {ins.op_str}" if ins else raw4.hex()


def _load_map_symbols(map_path: Optional[Path], base: int = PAYLOAD_BASE) -> Dict[str, int]:
    syms: Dict[str, int] = {}
    if map_path and map_path.is_file():
        for line in map_path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 3:
                try:
                    syms[parts[2]] = base + int(parts[0], 16)
                except ValueError:
                    pass
    return syms


def _rgb565_to_png(raw: bytes, w: int = 160, h: int = 80) -> bytes:
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            v = struct.unpack_from("<H", raw, (y * w + x) * 2)[0]
            px[x, y] = (
                ((v >> 11) & 0x1F) * 255 // 31,
                ((v >> 5) & 0x3F) * 255 // 63,
                (v & 0x1F) * 255 // 31,
            )
    return image_to_png_bytes(img)


def _image_to_rgb565(img: Image.Image, w: int = 160, h: int = 80) -> bytes:
    rgb = img.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
    px = rgb.tobytes()
    out = bytearray(w * h * 2)
    for i in range(w * h):
        r, g, b = px[i * 3], px[i * 3 + 1], px[i * 3 + 2]
        struct.pack_into("<H", out, i * 2, ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3))
    return bytes(out)


def emulate_updater(
    update_name: str,
    update_bytes: bytes,
    flash_rom: bytes,
    profile: Dict[str, Any],
) -> Dict[str, Any]:
    """Execute the camera's own stock SD updater (UPGRADE) on a virtual 2 MiB NOR flash."""
    if len(flash_rom) == 0x169000:
        flash = bytearray(flash_rom + b"\xff" * (CHIP_SIZE - 0x169000))
    else:
        flash = bytearray(flash_rom)
    before = bytes(flash)
    A = {k: int(v) for k, v in profile["addr"].items()}

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(0, 0x200000)
    mu.mem_write(0, before[HDR:HDR + RAM_SIZE])
    mu.mem_map(HEAP_BASE, 0x100000)
    mu.mem_map(STACK_TOP - 0x10000, 0x10000)
    mu.mem_map(STOP_ADDR, 0x1000)
    for base in (0xC0000000, 0xD0000000, 0xD0800000):
        mu.mem_map(base, 0x100000 if base == 0xC0000000 else 0x10000)
    mu.mem_write(A["DIRENT"] + 0x12, update_name.encode("ascii") + b"\x00")

    def arg(i: int) -> int:
        if i < 4:
            return mu.reg_read((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)[i])
        sp = mu.reg_read(UC_ARM_REG_SP)
        return struct.unpack("<I", mu.mem_read(sp + 4 * (i - 4), 4))[0]

    pos = [0]
    heap = [HEAP_BASE]
    erases: List[Tuple[int, int]] = []
    stats = {"program": 0, "read": 0}
    done = [False]

    def f_open() -> int: return 3
    def f_close() -> int: return 0
    def f_fstat() -> int:
        mu.mem_write(arg(1) + 4, struct.pack("<I", len(update_bytes)))
        return 0
    def f_read() -> int:
        chunk = update_bytes[pos[0]:pos[0] + arg(2)]
        mu.mem_write(arg(1), chunk)
        pos[0] += len(chunk)
        return len(chunk)
    def f_lseek() -> int:
        pos[0] = arg(1)
        return pos[0]
    def f_malloc() -> int:
        p = heap[0]
        heap[0] += (arg(0) + 31) & ~31
        return p
    def f_erase() -> int:
        raw_a = arg(0)
        blk = (raw_a % CHIP_SIZE) & ~0xFFFF
        erases.append((raw_a, blk))
        flash[blk:blk + 0x10000] = b"\xff" * 0x10000
        return 0
    def f_prog() -> int:
        a = arg(0) % CHIP_SIZE
        page = bytes(mu.mem_read(arg(1), 256))
        # NOR flash: bits transition 1 -> 0 only
        flash[a:a + 256] = bytes(x & y for x, y in zip(flash[a:a + 256], page))
        stats["program"] += 1
        return 0
    def f_flash_read() -> int:
        a = arg(0) % CHIP_SIZE
        mu.mem_write(arg(1), bytes(flash[a:a + 256]))
        stats["read"] += 1
        return 0
    def f_done() -> int:
        done[0] = True
        mu.emu_stop()
        return 0
    ok = lambda: 0

    stubs = {
        A["OPEN"]: f_open, A["FSTAT"]: f_fstat, A["READ"]: f_read, A["LSEEK"]: f_lseek,
        A["CLOSE"]: f_close, A["MALLOC"]: f_malloc, A["FREE"]: ok,
        A["FLASH_ERASE64K"]: f_erase, A["FLASH_PROGRAM"]: f_prog, A["FLASH_READ"]: f_flash_read,
        A["UPD_FINISHED"]: f_done,
        A["UPD_NOP_1"]: ok, A["UPD_NOP_2"]: ok, A["UPD_NOP_3"]: ok,
        A["UPD_NOP_4"]: ok, A["UPD_NOP_5"]: ok, A["UPD_NOP_6"]: ok,
        A["LED"]: ok, A["DELAY"]: ok, A["CHDIR"]: ok, A["TICKS"]: ok,
    }

    def on_code(uc: Uc, addr: int, size: int, _: Any) -> None:
        if addr in stubs:
            uc.reg_write(UC_ARM_REG_R0, stubs[addr]() & 0xFFFFFFFF)
            if not done[0]:
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    mu.hook_add(UC_HOOK_CODE, on_code)
    mu.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x100)
    mu.reg_write(UC_ARM_REG_LR, STOP_ADDR)
    mu.emu_start(A["UPGRADE"], STOP_ADDR, count=200_000_000)

    changed_sectors = sorted({a & ~0xFFF for a in range(CHIP_SIZE) if flash[a] != before[a]})
    wrap_brick = any(raw >= CHIP_SIZE for raw, _ in erases)
    return {
        "reached_finished": done[0],
        "wrap_brick_detected": wrap_brick,
        "blocks_erased": len(erases),
        "first_erase": hex(erases[0][1]) if erases else None,
        "last_erase_raw": hex(erases[-1][0]) if erases else None,
        "last_erase_block": hex(erases[-1][1]) if erases else None,
        "pages_programmed": stats["program"],
        "pages_read": stats["read"],
        "changed_sectors": [f"0x{s:06x}" for s in changed_sectors],
        "fw_matches_file": bytes(flash[:len(update_bytes)]) == update_bytes,
        "internal_photos_intact": flash[0x180000:] == before[0x180000:],
        "after_flash": bytes(flash),
    }


def emulate_loader(
    loader_full_rom: bytes,
    profile: Dict[str, Any],
    card_files: Dict[str, bytes],
) -> Dict[str, Any]:
    """Run loader.S inside Unicorn with a mocked SD card."""
    A = {k: int(v) for k, v in profile["addr"].items()}
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(0, 0x200000)
    mu.mem_write(0, loader_full_rom[HDR:HDR + RAM_SIZE])
    mu.mem_map(HEAP_BASE, 0x200000)
    mu.mem_map(STACK_TOP - 0x10000, 0x10000)
    mu.mem_map(STOP_ADDR, 0x1000)
    mu.mem_map(FAKE_CTX, 0x2000)
    mu.mem_write(A["EDGE_CTX_PTR"] + 0xC, struct.pack("<I", FAKE_CTX))
    mu.mem_map(0xD0800000, 0x1000)
    before = bytes(mu.mem_read(0, RAM_SIZE))

    def cstr(addr: int) -> str:
        return bytes(mu.mem_read(addr, 256)).split(b"\x00", 1)[0].decode("latin-1")

    def arg(i: int) -> int:
        if i < 4:
            return mu.reg_read((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)[i])
        sp = mu.reg_read(UC_ARM_REG_SP)
        return struct.unpack("<I", mu.mem_read(sp + 4 * (i - 4), 4))[0]

    heap = [HEAP_BASE]
    reads: Dict[int, List[Any]] = {}
    fds: Dict[int, str] = {}
    written: Dict[str, bytes] = {}
    calls: List[str] = []
    stray: List[int] = []
    tick = [1000]

    def f_open() -> int:
        path, flags = cstr(arg(0)), arg(1)
        calls.append(f"open({path},{flags})")
        if flags == 0:
            if path not in card_files:
                return 0xFFFFFFFF
            fd = 100 + len(reads)
            reads[fd] = [card_files[path], 0]
            return fd
        fd = 3 + len(fds)
        fds[fd] = path
        written[path] = b""
        return fd

    def f_read() -> int:
        fd, dst, n = arg(0), arg(1), arg(2)
        calls.append(f"read({fd},{n})")
        data, pos = reads[fd]
        chunk = data[pos:pos + n]
        mu.mem_write(dst, chunk)
        reads[fd][1] += len(chunk)
        return len(chunk)

    def f_write() -> int:
        fd, src, n = arg(0), arg(1), arg(2)
        written[fds[fd]] += bytes(mu.mem_read(src, n))
        return n

    def f_close() -> int:
        calls.append("close")
        return 0

    def f_malloc() -> int:
        sz = arg(0)
        calls.append(f"malloc({sz})")
        p = heap[0]
        heap[0] += (sz + 15) & ~15
        return p

    def f_free() -> int:
        calls.append("free")
        return 0

    def f_findfirst() -> int:
        prefix = cstr(arg(0)).split("*", 1)[0]
        for p in card_files:
            if p.startswith(prefix):
                mu.mem_write(arg(1) + 0x12, p[3:].encode("ascii") + b"\x00")
                return 1
        return 0xFFFFFFFF

    def f_sprintf() -> int:
        fmt = cstr(arg(1))
        idx = [2]
        def conv(m: re.Match[str]) -> str:
            v = arg(idx[0])
            idx[0] += 1
            spec = m.group(0)
            if spec[-1] == "s":
                return cstr(v)
            if spec[-1] == "d":
                v = v - (1 << 32) if v & 0x80000000 else v
            return ("%" + spec[1:]) % v
        out = re.sub(r"%[-0-9]*[dxXus]", conv, fmt).encode("latin-1")
        mu.mem_write(arg(0), out + b"\x00")
        return len(out)

    def f_ticks() -> int:
        tick[0] += 13
        return tick[0]

    stubs = {
        A["OPEN"]: f_open, A["READ"]: f_read, A["WRITE"]: f_write, A["CLOSE"]: f_close,
        A["MALLOC"]: f_malloc, A["FREE"]: f_free, A["FINDFIRST"]: f_findfirst,
        A["SPRINTF"]: f_sprintf, A["DELAY"]: lambda: 0, A["TICKS"]: f_ticks,
    }

    def on_code(uc: Uc, addr: int, size: int, _: Any) -> None:
        if A["LOADER"] <= addr < A["LOADER_END"]:
            return
        if addr in stubs:
            uc.reg_write(UC_ARM_REG_R0, stubs[addr]() & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        elif addr < RAM_SIZE:
            stray.append(addr)
            uc.emu_stop()

    mu.hook_add(UC_HOOK_CODE, on_code, begin=0, end=RAM_SIZE - 1)
    mu.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x100)
    mu.reg_write(UC_ARM_REG_LR, STOP_ADDR)
    mu.emu_start(A["LOADER"], STOP_ADDR, count=10_000_000)

    r0 = mu.reg_read(UC_ARM_REG_R0)
    after = bytes(mu.mem_read(0, RAM_SIZE))
    # Ignore loader.S's own ran_once flag inside LOADER..LOADER_END
    changed = [
        a for a in range(0, RAM_SIZE, 4)
        if after[a:a + 4] != before[a:a + 4] and not (A["LOADER"] <= a < A["LOADER_END"])
    ]
    return {
        "return_r0": r0,
        "calls": calls,
        "stray": [hex(s) for s in stray],
        "changed_words": len(changed),
        "changed_addrs": [hex(a) for a in changed],
        "written_files": {k: v.decode("latin-1", errors="replace") for k, v in written.items()},
    }


class InteractiveSession:
    """Persistent Unicorn ARM7TDMI camera emulation session for GUI & verifier tests."""

    def __init__(
        self,
        profile: Dict[str, Any],
        rom_bytes: bytes,
        payload_bytes: bytes,
        map_path: Optional[Path] = None,
        ini_text: str = "",
        studio_dat: bytes = b"",
        custom_frames: Optional[Dict[str, bytes]] = None,
        test_image: Optional[Image.Image] = None,
    ) -> None:
        self.profile = profile
        self.A = {k: int(v) for k, v in profile["addr"].items()}
        self.rom_bytes = rom_bytes
        self.ram_before = rom_bytes[HDR:HDR + RAM_SIZE]
        self.payload_bytes = payload_bytes
        self.syms = _load_map_symbols(map_path, PAYLOAD_BASE)
        self.md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)

        self.card: Dict[str, bytes] = {}
        if ini_text:
            self.card["C:\\STUDIO.INI"] = ini_text.encode("utf-8")
        if studio_dat:
            self.card["C:\\STUDIO.DAT"] = studio_dat
        if custom_frames:
            for fname, blob in custom_frames.items():
                self.card[f"C:\\FRAMES\\{fname}"] = blob

        self.written_files: Dict[str, bytes] = {}
        self.isp_log: List[str] = []
        self.stray: List[int] = []
        self.tick = 1000
        self.capture_count = 0
        self.test_image = test_image if test_image is not None else make_test_photo(800, 600)
        self.last_capture_png: Optional[bytes] = None
        self.msg_queue: List[int] = []

        # Parse GP+ resource pack from the ROM
        self.pack: List[Tuple[str, int]] = []
        at = 0x120018
        while at + 24 <= len(rom_bytes):
            nm = rom_bytes[at:at + 20].split(b"\x00", 1)[0]
            if not nm or not all(32 < b < 127 for b in nm):
                break
            self.pack.append((nm.decode("ascii"), 0x120000 + struct.unpack_from("<I", rom_bytes, at + 20)[0] * 0x200))
            at += 24

        self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.mu.mem_map(0, 0x200000)
        self.mu.mem_write(0, self.ram_before)
        self.mu.mem_map(PAYLOAD_BASE, 0x10000)
        self.mu.mem_write(PAYLOAD_BASE, payload_bytes)
        self.mu.mem_map(STACK_TOP - 0x10000, 0x10000)
        self.mu.mem_map(STOP_ADDR, 0x1000)
        self.mu.mem_map(0xD0800000, 0x1000)
        self.mu.mem_map(FAKE_CTX, 0x2000)
        self.mu.mem_write(self.A["EDGE_CTX_PTR"] + 0xC, struct.pack("<I", FAKE_CTX))
        self.ram_before = bytes(self.mu.mem_read(0, RAM_SIZE))
        self.mu.mem_map(HEAP_BASE, 0x400000)
        self.mu.mem_map(FRAME_ADDR, 0x10000)
        self.mu.mem_write(FRAME_ADDR, _image_to_rgb565(self.test_image, 160, 80))

        self._heap_ptr = HEAP_BASE
        self._reads: Dict[int, List[Any]] = {}
        self._fds: Dict[int, str] = {}
        self._allowed: set[int] = set()
        self._install_hooks()

    def _cstr(self, addr: int) -> str:
        return bytes(self.mu.mem_read(addr, 256)).split(b"\x00", 1)[0].decode("latin-1")

    def _arg(self, i: int) -> int:
        if i < 4:
            return self.mu.reg_read((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)[i])
        sp = self.mu.reg_read(UC_ARM_REG_SP)
        return struct.unpack("<I", self.mu.mem_read(sp + 4 * (i - 4), 4))[0]

    def _install_hooks(self) -> None:
        A = self.A
        mu = self.mu

        def f_sprintf() -> int:
            fmt = self._cstr(self._arg(1))
            n = [2]
            def conv(m: re.Match[str]) -> str:
                v = self._arg(n[0]); n[0] += 1
                spec = m.group(0)
                if spec[-1] == "s":
                    return self._cstr(v)
                if spec[-1] == "d":
                    v = v - (1 << 32) if v & 0x80000000 else v
                return ("%" + spec[1:]) % v
            out = re.sub(r"%[-0-9]*[dxXus]", conv, fmt).encode("latin-1")
            mu.mem_write(self._arg(0), out + b"\x00")
            return len(out)

        def f_open() -> int:
            path, flags = self._cstr(self._arg(0)), self._arg(1)
            if flags == 0:
                if path not in self.card:
                    return 0xFFFFFFFF
                fd = 100 + len(self._reads)
                self._reads[fd] = [self.card[path], 0]
                return fd
            fd = 3 + len(self._fds)
            self._fds[fd] = path
            self.written_files[path] = b""
            return fd

        def f_read() -> int:
            fd, dst, n = self._arg(0), self._arg(1), self._arg(2)
            data, pos = self._reads[fd]
            chunk = data[pos:pos + n]
            mu.mem_write(dst, chunk)
            self._reads[fd][1] += len(chunk)
            return len(chunk)

        def f_write() -> int:
            fd, src, n = self._arg(0), self._arg(1), self._arg(2)
            data = bytes(mu.mem_read(src, n))
            self.written_files[self._fds[fd]] += data
            return n

        def f_findfirst() -> int:
            prefix = self._cstr(self._arg(0)).split("*", 1)[0]
            for path in self.card:
                if path.startswith(prefix):
                    mu.mem_write(self._arg(1) + 0x12, path[3:].encode("ascii") + b"\x00")
                    return 1
            return 0xFFFFFFFF

        def f_malloc() -> int:
            p = self._heap_ptr
            n = (self._arg(0) + 15) & ~15
            if p + n > HEAP_BASE + 0x400000:
                return 0
            self._heap_ptr += n
            return p

        def f_ticks() -> int:
            self.tick += 17
            return self.tick

        def f_edge_update() -> int:
            ctx = struct.unpack("<I", mu.mem_read(A["EDGE_CTX_PTR"] + 0xC, 4))[0]
            d8c, d90 = struct.unpack("<II", mu.mem_read(ctx + 0xD8C, 8))
            mu.mem_write(ctx + 0xE48, struct.pack("<I", d90))
            self.isp_log.append(f"edge_update(normal={d8c}, low={d90})")
            return 0

        def f_gamma() -> int:
            raw = bytes(mu.mem_read(self._arg(0), 512))
            w0 = struct.unpack_from("<I", raw, 0)[0] & 0xFF
            w64 = struct.unpack_from("<I", raw, 64 * 4)[0] & 0xFF
            w127 = struct.unpack_from("<I", raw, 127 * 4)[0] & 0xFF
            self.isp_log.append(f"gamma_load(0->{w0}, 512->{w64}, 1016->{w127})")
            return 0

        def f_rec(name: str):
            def fn() -> int:
                vals = [self._arg(i) for i in range(4)]
                svals = [v - (1 << 32) if v & 0x80000000 else v for v in vals]
                self.isp_log.append(f"{name}({', '.join(str(x) for x in svals)})")
                return 0
            return fn

        def f_rec1(name: str):
            def fn() -> int:
                v = self._arg(0)
                sv = v - (1 << 32) if v & 0x80000000 else v
                self.isp_log.append(f"{name}({sv})")
                return 0
            return fn

        def f_receive() -> int:
            msg = self.msg_queue.pop(0) if self.msg_queue else 0
            mu.mem_write(self._arg(1), struct.pack("<I", msg))
            return 0

        def f_res_open() -> int:
            nm = self._cstr(self._arg(0)).replace(".", "")
            return next((i for i, e in enumerate(self.pack) if e[0] == nm), 0xFFFF)

        def f_res_size() -> int:
            i = self._arg(0)
            if i >= len(self.pack):
                return 0
            end = self.pack[i + 1][1] if i + 1 < len(self.pack) else 0x169000
            return end - self.pack[i][1]

        def f_res_read() -> int:
            i, dst, n = self._arg(0), self._arg(1), self._arg(2)
            mu.mem_write(dst, self.rom_bytes[self.pack[i][1]:self.pack[i][1] + n])
            return 0

        def f_img_decode() -> int:
            out = zlib.decompressobj(-15).decompress(bytes(mu.mem_read(self._arg(0), 0x40000)))
            mu.mem_write(self._arg(1), out)
            return len(out)

        self._stubs = {
            A["FINDFIRST"]: f_findfirst,
            A["OPEN"]: f_open, A["READ"]: f_read, A["WRITE"]: f_write, A["CLOSE"]: lambda: 0,
            A["SPRINTF"]: f_sprintf, A["DELAY"]: lambda: 0, A["TICKS"]: f_ticks,
            A["MALLOC"]: f_malloc, A["FREE"]: lambda: 0,
            A["CDSP_COLOR_A"]: f_rec("cdsp_color_a"),
            A["CDSP_COLOR_B"]: f_rec("cdsp_color_b"),
            A["SET_EV"]: f_rec1("set_ev"),
            A["SET_WB"]: f_rec1("set_wb"),
            A["EDGE_HW"]: f_rec1("edge_hw"),
            A["EDGE_UPDATE"]: f_edge_update,
            A["GAMMA_LOAD"]: f_gamma,
            A["RECEIVE"]: f_receive,
            A["RES_OPEN"]: f_res_open, A["RES_SIZE"]: f_res_size, A["RES_READ"]: f_res_read,
            A["IMG_DECODE"]: f_img_decode,
        }

        def on_code(uc: Uc, addr: int, size: int, _: Any) -> None:
            if addr in self._allowed:
                return
            if addr in self._stubs:
                uc.reg_write(UC_ARM_REG_R0, self._stubs[addr]() & 0xFFFFFFFF)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            else:
                self.stray.append(addr)
                uc.emu_stop()

        mu.hook_add(UC_HOOK_CODE, on_code, begin=0, end=0x1FFFFF)

    def _call(self, addr: int, r0: int = 0, r1: int = 0, r2: int = 0, r3: int = 0, max_ins: int = 200_000_000) -> int:
        self.stray.clear()
        self._allowed = {addr}
        self.mu.reg_write(UC_ARM_REG_R0, r0 & 0xFFFFFFFF)
        self.mu.reg_write(UC_ARM_REG_R1, r1 & 0xFFFFFFFF)
        self.mu.reg_write(UC_ARM_REG_R2, r2 & 0xFFFFFFFF)
        self.mu.reg_write(UC_ARM_REG_R3, r3 & 0xFFFFFFFF)
        self.mu.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x100)
        self.mu.reg_write(UC_ARM_REG_LR, STOP_ADDR)
        self.mu.emu_start(addr, STOP_ADDR, count=max_ins)
        if self.stray:
            raise RuntimeError(f"Unstubbed firmware call at 0x{self.stray[0]:06X}")
        if self.mu.reg_read(UC_ARM_REG_PC) != STOP_ADDR:
            raise RuntimeError(f"Function 0x{addr:06X} did not return (pc=0x{self.mu.reg_read(UC_ARM_REG_PC):06X})")
        return self.mu.reg_read(UC_ARM_REG_R0)

    def boot(self) -> Dict[str, Any]:
        """Run HACK.BIN entry main(PAYLOAD_BASE) and return patch diff + HACKLOG.TXT."""
        ret = self._call(PAYLOAD_BASE, r0=PAYLOAD_BASE, max_ins=5_000_000)
        after = bytes(self.mu.mem_read(0, RAM_SIZE))
        patches = []
        for a in range(0, RAM_SIZE, 4):
            if after[a:a + 4] != self.ram_before[a:a + 4]:
                patches.append({
                    "addr": f"0x{a:05x}",
                    "before_hex": self.ram_before[a:a + 4].hex(),
                    "after_hex": after[a:a + 4].hex(),
                    "before": _disasm_word(self.md, self.ram_before[a:a + 4], a),
                    "after": _disasm_word(self.md, after[a:a + 4], a),
                })
        return {
            "return_r0": ret,
            "patch_count": len(patches),
            "patches": patches,
            "hacklog": self.get_hacklog(),
            "isp_log": list(self.isp_log),
        }

    def get_hacklog(self) -> str:
        return self.written_files.get("C:\\HACKLOG.TXT", b"").decode("latin-1", errors="replace")

    def call_symbol(self, name: str, r0: int = 0, r1: int = 0, r2: int = 0, r3: int = 0) -> int:
        if name not in self.syms:
            raise KeyError(f"Symbol {name!r} not in HACK.map")
        return self._call(self.syms[name], r0=r0, r1=r1, r2=r2, r3=r3)

    def read_cstr(self, addr: int) -> str:
        return self._cstr(addr)

    def render_preview_png(self) -> bytes:
        """Render the live 160x80 RGB565 preview through film_preview_dispatch()."""
        self.mu.mem_write(FRAME_ADDR, _image_to_rgb565(self.test_image, 160, 80))
        if "film_preview_dispatch" in self.syms:
            self.call_symbol("film_preview_dispatch", r0=FRAME_ADDR)
        return _rgb565_to_png(bytes(self.mu.mem_read(FRAME_ADDR, 160 * 80 * 2)), 160, 80)

    def press_button(self, button: str) -> Dict[str, Any]:
        btn_map = {
            "SHUTTER": MSG_SHUTTER,
            "UP": MSG_UP,
            "DOWN": MSG_DOWN,
            "PLAY": MSG_PLAY,
            "POWER": MSG_POWER,
        }
        msg_id = btn_map.get(button.upper())
        if msg_id is None:
            raise ValueError(f"Unknown button: {button!r}")
        if "ux_keys_receive" in self.syms:
            self.msg_queue.append(msg_id)
            self.call_symbol("ux_keys_receive", r0=0, r1=FRAME_ADDR + 0x9000, r2=0, r3=0)
        return {
            "button": button.upper(),
            "lcd_png": self.render_preview_png(),
            "menu_open": bool(self.call_symbol("menu_osd_is_open")) if "menu_osd_is_open" in self.syms else False,
            "film_mode": self.call_symbol("film_current_mode") if "film_current_mode" in self.syms else 0,
            "film_name": self._cstr(self.call_symbol("film_current_name")) if "film_current_name" in self.syms else "",
            "kodak_frame_idx": self.call_symbol("kodak_frame_index") if "kodak_frame_index" in self.syms else 0,
            "pixel_mode": self.call_symbol("pixel_mode") if "pixel_mode" in self.syms else 0,
            "isp_log": list(self.isp_log[-10:]),
        }

    def simulate_capture(self, width: int = 800, height: int = 600, img: Optional[Image.Image] = None) -> Dict[str, Any]:
        """Run a full GP420 capture through film_capture_dispatch() with guard canaries."""
        src_img = img if img is not None else self.test_image
        gp420, _ = rgba_image_to_gp420(src_img.convert("RGBA"), width, height)
        total_len = len(gp420)
        map_len = (total_len + len(CANARY_BYTES) * 2 + 0xFFFF) & ~0xFFFF

        # Map fresh capture region with guard canaries
        cap_base = GP420_BASE + (self.capture_count * 0x200000)
        self.mu.mem_map(cap_base, map_len)
        buf_addr = cap_base + len(CANARY_BYTES)
        self.mu.mem_write(cap_base, CANARY_BYTES)
        self.mu.mem_write(buf_addr, gp420)
        self.mu.mem_write(buf_addr + total_len, CANARY_BYTES)

        self.capture_count += 1
        self.tick += 37 * self.capture_count  # simulate human shutter timing jitter

        ret = self.call_symbol("film_capture_dispatch", r0=buf_addr, r1=width, r2=height)

        # Verify guard canaries untouched (zero out-of-bounds buffer writes)
        pre_ok = bytes(self.mu.mem_read(cap_base, len(CANARY_BYTES))) == CANARY_BYTES
        post_ok = bytes(self.mu.mem_read(buf_addr + total_len, len(CANARY_BYTES))) == CANARY_BYTES
        after_gp = bytes(self.mu.mem_read(buf_addr, total_len))
        out_img = gp420_to_rgba_image(after_gp, width, height, key_luma=None).convert("RGB")
        png = image_to_png_bytes(out_img)
        self.last_capture_png = png

        last_num = self.call_symbol("kodak_last_number") if "kodak_last_number" in self.syms else 0
        last_batch = self.call_symbol("kodak_last_batch") if "kodak_last_batch" in self.syms else 0
        last_lbl = self._cstr(self.call_symbol("kodak_last_label")) if "kodak_last_label" in self.syms else ""

        return {
            "return_r0": ret,
            "width": width,
            "height": height,
            "canary_pre_ok": pre_ok,
            "canary_post_ok": post_ok,
            "stamped_number": last_num,
            "stamped_batch": last_batch,
            "stamped_label": last_lbl,
            "png_bytes": png,
        }
