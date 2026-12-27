"""Offline Unicorn test suite for DeathAdder V2 Wired (0084, v1.04.01_r1, PAW3399, Cortex-M0).
Strictly offline simulation. Never runs any updater EXE or touches hardware.
"""
from __future__ import annotations

import argparse
import io
import struct
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_SP,
)
from sfx_utils import ZIP_LEN_OFFSET, ZIP_START_OFFSET, parse_dotnet_resources, resolve_stock_exe

OFFICIAL_EXE = resolve_stock_exe("DAV2WIRED_STOCK", "DeathAdder V2_FirmwareUpdater_v1.04.01_r1.exe")
HOOK_THUMB = HERE / "hook_0b86_dav2wired.thumb"

BASE = 0x20000000
SIZE = 0xF254

DISPATCH_ENTRY = 0x2000BD74
REQ_FLAG = 0x040003F9
PKT_BUF = 0x04000BA4
HOOK_CALL_SITE = 0x2000BE02
STOCK_0B_HANDLER = 0x2000BF54

STOCK_SPI_READ = 0x2000DC24
STOCK_SPI_WRITE = 0x2000DCB8

INIT_START = 0x20002418
INIT_END = 0x2000270C
CAVE_ADDR = 0x200024F0
POST_INIT_REPLAY = 0x200026D8
PERSIST_RAM = 0x04006800


def encode_thumb_bl(src: int, dst: int) -> bytes:
    delta = dst - (src + 4)
    assert -(1 << 24) <= delta < (1 << 24) and (delta & 1) == 0
    s = (delta >> 24) & 1
    i1 = (delta >> 23) & 1
    i2 = (delta >> 22) & 1
    j1 = (~(i1 ^ s)) & 1
    j2 = (~(i2 ^ s)) & 1
    imm10 = (delta >> 12) & 0x3FF
    imm11 = (delta >> 1) & 0x7FF
    hw1 = 0xF000 | (s << 10) | imm10
    hw2 = 0xD000 | (j1 << 13) | (j2 << 11) | imm11
    return struct.pack("<HH", hw1, hw2)


def decode_ihex_devfw(entries: dict) -> bytes:
    items = sorted(
        (int(k[9:]), entries[k]["val"])
        for k in entries
        if k.startswith("DevFWLine") and k[9:].isdigit()
    )
    mem, upper = {}, 0
    for _, line in items:
        s = line.strip()
        assert s.startswith(":"), f"Invalid Intel HEX prefix: {s[:20]}"
        b = bytes.fromhex(s[1:])
        assert len(b) >= 5 and len(b) == 5 + b[0] and (sum(b) & 0xFF) == 0, f"Invalid Intel HEX record: {s[:20]}"
        cnt, addr, rt = b[0], (b[1] << 8) | b[2], b[3]
        if rt == 0:
            for i in range(cnt):
                mem[upper + addr + i] = b[4 + i]
        elif rt == 4:
            upper = ((b[4] << 8) | b[5]) << 16
        elif rt == 2:
            upper = ((b[4] << 8) | b[5]) << 4
    lo, hi = min(mem), max(mem) + 1
    assert lo == BASE and (hi - lo) == SIZE
    buf = bytearray(b"\xff" * SIZE)
    for k, v in mem.items():
        buf[k - lo] = v
    return bytes(buf)


def load_stock_image() -> bytes:
    raw = OFFICIAL_EXE.read_bytes()
    zlen, = struct.unpack_from("<Q", raw, ZIP_LEN_OFFSET)
    with zipfile.ZipFile(io.BytesIO(raw[ZIP_START_OFFSET : ZIP_START_OFFSET + zlen]), "r") as zf:
        ent = parse_dotnet_resources(zf.read("DeviceUpdater.resources"))
    return decode_ihex_devfw(ent)


def extract_init_pairs(img: bytes) -> list[tuple[int, int]]:
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    pairs = []
    r0 = r1 = None
    for ins in md.disasm(img[INIT_START - BASE : INIT_END - BASE], INIT_START):
        if ins.mnemonic == "movs":
            p = [x.strip() for x in ins.op_str.split(",")]
            if p[0] == "r0":
                r0 = int(p[1].lstrip("#"), 0)
            elif p[0] == "r1":
                r1 = int(p[1].lstrip("#"), 0)
        elif ins.mnemonic == "bl" and ins.op_str == f"#0x{STOCK_SPI_WRITE:x}":
            assert r0 is not None and r1 is not None
            pairs.append((r0, r1))
            r0 = r1 = None
    assert len(pairs) == 94, f"expected 94 init pairs, got {len(pairs)}"
    return pairs


def build_patched_image(stock: bytes) -> bytes:
    pairs = extract_init_pairs(stock)
    hook = HOOK_THUMB.read_bytes()
    assert len(hook) <= (INIT_END - CAVE_ADDR), f"hook too big: {len(hook)}"

    mut = bytearray(stock)
    # Compacted Cortex-M0 Thumb-1 INIT loop @ 0x20002418..0x20002434 (28 B) + table (188 B)
    loop = bytearray()
    loop += struct.pack("<H", 0xB570)  # push {r4, r5, r6, lr}
    loop += struct.pack("<H", 0xA406)  # adr r4, 0x20002434
    loop += struct.pack("<H", 0x255E)  # movs r5, #94
    loop += struct.pack("<H", 0x7820)  # ldrb r0, [r4, #0]
    loop += struct.pack("<H", 0x7861)  # ldrb r1, [r4, #1]
    loop += encode_thumb_bl(INIT_START + len(loop), STOCK_SPI_WRITE)
    loop += struct.pack("<H", 0x3402)  # adds r4, #2
    loop += struct.pack("<H", 0x3D01)  # subs r5, #1
    loop += struct.pack("<H", 0xD1F8)  # bne 0x2000241E
    loop += encode_thumb_bl(INIT_START + len(loop), POST_INIT_REPLAY)
    loop += struct.pack("<H", 0xBD70)  # pop {r4, r5, r6, pc}
    loop += struct.pack("<H", 0x46C0)  # nop (align table to 0x20002434)
    assert len(loop) == 28
    table = bytes(b for pair in pairs for b in pair)
    assert len(table) == 188
    assert INIT_START + len(loop) + len(table) == CAVE_ADDR

    # Fill INIT region with NOPs then place loop + table + hook
    for a in range(INIT_START, INIT_END, 2):
        mut[a - BASE : a - BASE + 2] = b"\xc0\x46"
    mut[INIT_START - BASE : INIT_START - BASE + 28] = loop
    mut[INIT_START + 28 - BASE : CAVE_ADDR - BASE] = table
    mut[CAVE_ADDR - BASE : CAVE_ADDR - BASE + len(hook)] = hook

    # Patch 0x0B dispatch call site -> overlay
    mut[HOOK_CALL_SITE - BASE : HOOK_CALL_SITE - BASE + 4] = encode_thumb_bl(HOOK_CALL_SITE, CAVE_ADDR)
    return bytes(mut)


def make_razer_pkt(cls: int, cmd: int, data: bytes) -> bytes:
    pkt = bytearray(90)
    pkt[0] = 0x00
    pkt[1] = 0x1F
    pkt[5] = len(data)
    pkt[6] = cls
    pkt[7] = cmd
    pkt[8 : 8 + len(data)] = data
    csum = 0
    for i in range(2, 88):
        csum ^= pkt[i]
    pkt[88] = csum
    return bytes(pkt)


def verify_checksum(pkt: bytes) -> bool:
    c = 0
    for i in range(2, 88):
        c ^= pkt[i]
    return c == pkt[88]


def run_sim(img: bytes):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    mu.mem_map(0x20000000, 0x20000)
    mu.mem_map(0x04000000, 0x10000)
    mu.mem_map(0xFFFFF000, 0x1000)
    mu.mem_write(BASE, img)

    spi_log: list[tuple[str, int, int]] = []
    cur_bank = [0]
    sensor_regs: dict[tuple[int, int], int] = {(0x0D, 0x48): 0xDD}
    readback_override: dict[tuple[int, int], int] = {}
    stock_0b_hits = [0]

    def hook_code(uc, addr, size, _ud):
        if addr == STOCK_SPI_WRITE:
            reg = uc.reg_read(UC_ARM_REG_R0) & 0xFF
            val = uc.reg_read(UC_ARM_REG_R1) & 0xFF
            spi_log.append(("W", reg, val))
            if reg == 0x7F:
                cur_bank[0] = val
            else:
                sensor_regs[(cur_bank[0], reg)] = val
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR) | 1)
        elif addr == STOCK_SPI_READ:
            reg = uc.reg_read(UC_ARM_REG_R0) & 0x7F
            val = readback_override.get((cur_bank[0], reg), sensor_regs.get((cur_bank[0], reg), 0x5A))
            spi_log.append(("R", reg, val))
            uc.reg_write(UC_ARM_REG_R0, val)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR) | 1)
        elif addr == STOCK_0B_HANDLER:
            stock_0b_hits[0] += 1
            uc.mem_write(PKT_BUF + 8, bytes([0x77]))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR) | 1)

    mu.hook_add(UC_HOOK_CODE, hook_code)
    SENTINEL = 0x2001FF00

    def call(fn_addr: int):
        mu.reg_write(UC_ARM_REG_SP, 0x04007F00)
        mu.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        mu.emu_start(fn_addr | 1, SENTINEL, count=200000)

    def send_pkt(pkt: bytes) -> bytes:
        mu.mem_write(PKT_BUF, pkt)
        mu.mem_write(REQ_FLAG, b"\x01")
        call(DISPATCH_ENTRY)
        assert mu.mem_read(REQ_FLAG, 1) == b"\x00", "REQ_FLAG not cleared"
        return bytes(mu.mem_read(PKT_BUF, 90))

    return mu, spi_log, sensor_regs, readback_override, stock_0b_hits, call, send_pkt


def main() -> None:
    global OFFICIAL_EXE
    ap = argparse.ArgumentParser(description="Offline Unicorn verification for DeathAdder V2 Wired 0B:86")
    ap.add_argument("--official", default=None, help="Path to stock DeathAdder V2 Wired updater EXE")
    args = ap.parse_args()
    if args.official:
        OFFICIAL_EXE = Path(args.official)
    stock = load_stock_image()
    patched = build_patched_image(stock)

    # 1. Stock INIT vs Patched INIT (clean RAM) identical 94 SPI writes
    _, log_s, _, _, _, call_s, _ = run_sim(stock)
    call_s(INIT_START)
    mu, log_p, regs, readback_override, stock_hits, call_p, send = run_sim(patched)
    call_p(INIT_START)
    assert log_s == log_p and len(log_p) == 94, f"INIT drift: {len(log_s)} vs {len(log_p)}"
    print("[PASS 1/11] INIT parity: 94/94 identical SPI_WRITE pairs")

    # 2. Non-0B:86 passthrough
    log_p.clear()
    rsp = send(make_razer_pkt(0x0B, 0x81, b"\x00\x00"))
    assert rsp[0] == 2 and rsp[8] == 0x77 and stock_hits[0] == 1 and verify_checksum(rsp)
    print("[PASS 2/11] Stock 0B:81 passthrough intact")

    # 3. 0B:86 op=1 write 0x0D:0x48 = 0xDC (Motion Sync OFF)
    log_p.clear()
    rsp = send(make_razer_pkt(0x0B, 0x86, bytes([1, 0x0D, 0x48, 0xDC])))
    assert rsp[0] == 2 and list(rsp[8:12]) == [0xAA, 0x0D, 0x48, 0xDC] and verify_checksum(rsp)
    assert log_p == [("W", 0x7F, 0x0D), ("W", 0x48, 0xDC), ("R", 0x48, 0xDC), ("W", 0x7F, 0x00)]
    print("[PASS 3/11] 0B:86 op=1 write 0x0D:0x48=0xDC + readback + bank restore")

    # 4. 0B:86 op=2 read 0x0D:0x48
    log_p.clear()
    rsp = send(make_razer_pkt(0x0B, 0x86, bytes([2, 0x0D, 0x48, 0x00])))
    assert rsp[0] == 2 and list(rsp[8:12]) == [0xAA, 0x0D, 0x48, 0xDC] and verify_checksum(rsp)
    assert log_p == [("W", 0x7F, 0x0D), ("R", 0x48, 0xDC), ("W", 0x7F, 0x00)]
    print("[PASS 4/11] 0B:86 op=2 read 0x0D:0x48 -> 0xDC")

    # 5. 0B:86 op=4 count == 1
    rsp = send(make_razer_pkt(0x0B, 0x86, bytes([4, 0, 0, 0])))
    assert rsp[0] == 2 and list(rsp[8:12]) == [0xAA, 0, 0, 1] and verify_checksum(rsp)
    print("[PASS 5/11] 0B:86 op=4 persist count == 1")

    # 6. 0B:86 op=1 write Bank 0 (0x00:0x40 = 0x12, no 0x7F bank switch)
    log_p.clear()
    rsp = send(make_razer_pkt(0x0B, 0x86, bytes([1, 0x00, 0x40, 0x12])))
    assert rsp[0] == 2 and list(rsp[8:12]) == [0xAA, 0x00, 0x40, 0x12]
    assert log_p == [("W", 0x40, 0x12), ("R", 0x40, 0x12)]
    print("[PASS 6/11] 0B:86 op=1 Bank 0 write skips 0x7F switch")

    # 7. In-place slot update does not duplicate count
    rsp = send(make_razer_pkt(0x0B, 0x86, bytes([1, 0x0D, 0x48, 0xDC])))
    rsp_cnt = send(make_razer_pkt(0x0B, 0x86, bytes([4, 0, 0, 0])))
    assert rsp[0] == 2 and rsp_cnt[11] == 2
    print("[PASS 7/11] In-place slot update keeps count == 2")

    # 8. INIT replay with 0x0D:0x48 bit-0 masked RMW (stock 0xDD -> 0xDC) + Bank 0 0x40=0x12
    regs[(0x0D, 0x48)] = 0xDD
    regs[(0x00, 0x40)] = 0x80
    log_p.clear()
    call_p(INIT_START)
    assert regs[(0x0D, 0x48)] == 0xDC and regs[(0x00, 0x40)] == 0x12
    assert log_p[-5:] == [
        ("W", 0x7F, 0x0D),
        ("R", 0x48, 0xDC),
        ("W", 0x48, 0xDC),
        ("W", 0x7F, 0x00),
        ("W", 0x40, 0x12),
    ]
    print("[PASS 8/11] Post-INIT replay preserves 0x0D:0x48 (bit-0 RMW) + 0x00:0x40")

    # 9. 0B:86 op=3 clear -> count == 0 and no replay
    rsp = send(make_razer_pkt(0x0B, 0x86, bytes([3, 0, 0, 0])))
    assert rsp[0] == 2 and list(rsp[8:12]) == [0xAA, 0, 0, 0]
    log_p.clear()
    call_p(INIT_START)
    assert len(log_p) == 94
    print("[PASS 9/11] 0B:86 op=3 clear resets persist table")

    # 10. Invalid arg guards (len!=4, op=5, bank=0x19, reg=0x7F)
    for bad in [
        make_razer_pkt(0x0B, 0x86, bytes([1, 0, 0x40])),
        make_razer_pkt(0x0B, 0x86, bytes([5, 0, 0x40, 0])),
        make_razer_pkt(0x0B, 0x86, bytes([1, 0x19, 0x40, 0])),
        make_razer_pkt(0x0B, 0x86, bytes([1, 0x00, 0x7F, 0])),
    ]:
        log_p.clear()
        rsp = send(bad)
        assert rsp[0] == 5 and len(log_p) == 0 and verify_checksum(rsp)
    print("[PASS 10/11] Invalid args rejected with status=5 and zero SPI traffic")
    # 11. 0B:86 op=0x1F auth fingerprint (modelId=0x41) + short-len rejection
    assert b"qimosakuyu" not in HOOK_THUMB.read_bytes()
    log_p.clear()
    rsp = send(make_razer_pkt(0x0B, 0x86, bytes([0x1F]) + bytes(16)))
    assert rsp[0] == 2 and rsp[8] == 0xAA and rsp[9:25] == b'SY\x01Aqimosakuyu\xf5F' and len(log_p) == 0 and verify_checksum(rsp)
    rsp_s = send(make_razer_pkt(0x0B, 0x86, bytes([0x1F, 0, 0, 0])))
    assert rsp_s[0] == 5 and len(log_p) == 0 and verify_checksum(rsp_s)
    print("[PASS 11/11] 0B:86 op=0x1F auth fingerprint (modelId=0x41) + short-len rejection + zero plaintext")
    # 12. 0xDD readback mismatch fails closed, restores Bank 0, leaves persist RAM untouched
    persist_before = bytes(mu.mem_read(PERSIST_RAM, 4 * (3 + 16)))
    readback_override[(0x0D, 0x48)] = 0xCC
    log_p.clear()
    rsp_dd = send(make_razer_pkt(0x0B, 0x86, bytes([1, 0x0D, 0x48, 0x55])))
    readback_override.clear()
    assert rsp_dd[0] == 3 and rsp_dd[8] == 0xDD and verify_checksum(rsp_dd)
    assert log_p == [("W", 0x7F, 0x0D), ("W", 0x48, 0x55), ("R", 0x48, 0xCC), ("W", 0x7F, 0x00)]
    assert bytes(mu.mem_read(PERSIST_RAM, 4 * (3 + 16))) == persist_before
    print("[PASS 12/13] 0xDD readback mismatch fails closed + Bank 0/persist intact")
    # 13. Bad XOR packet rejected by stock dispatch with zero SPI traffic
    bad_xor = bytearray(make_razer_pkt(0x0B, 0x86, bytes([1, 0x0D, 0x48, 0x55])))
    bad_xor[88] ^= 0xFF
    log_p.clear()
    rsp_xor = send(bytes(bad_xor))
    assert rsp_xor[0] == 3 and len(log_p) == 0
    print("[PASS 13/13] Bad XOR packet rejected (status=3, 0 SPI TX)")
    print("DAV2_WIRED_UNICORN_11_OF_11_PASS")
    print("DAV2_WIRED_UNICORN_13_OF_13_PASS")


if __name__ == "__main__":
    main()
