#!/usr/bin/env python3
"""
build_dav2wired_tail_wired.py
-----------------------------
Offline builder for Razer DeathAdder V2 Wired (PID 0084, LPC51U68 + PAW3399):
Preserves the existing 0B:86 unlock hook inside init cave @ 0x200024F0,
appends the Cortex-M0+ USB0 SOF + EP1_IN adaptive late-read payload @ 0x2000F260,
patches ONLY 2 BL instructions (0x20002F96 USB0 ISR & 0x2000D06E motion task),
and builds an offline preview SFX EXE (physical_flash_verified: false).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

import test_dav2wired_dispatch as td
import build_dav2wired_exe_offline as bd

HERE = Path(__file__).resolve().parent
BASE = 0x20000000
TAIL_VA = 0x2000F260
STATE_VA = 0x2000F4C0

USB0_ISR_BL_SITE = 0x20002F96
MOTION_TASK_BL_SITE = 0x2000D06E

DEFAULT_OFFICIAL_EXE = Path(os.environ.get("RAZER_OFFICIAL_DIR", ".")) / "DeathAdder V2_FirmwareUpdater_v1.04.01_r1.exe"
OUT_EXE_NAME = "DeathAdderV2_0084_v1.99.00_sync_lateread_preview.exe"


def _find_tool(name: str) -> str:
    p = shutil.which(name)
    if p:
        return p
    raise FileNotFoundError(f"Tool not found on PATH: {name}")


def encode_bl(src: int, dst: int) -> bytes:
    rel = dst - (src + 4)
    assert -(1 << 24) <= rel < (1 << 24) and (rel & 1) == 0
    s = (rel >> 24) & 1
    i1 = (rel >> 23) & 1
    i2 = (rel >> 22) & 1
    imm10 = (rel >> 12) & 0x3FF
    imm11 = (rel >> 1) & 0x7FF
    j1 = (~(i1 ^ s)) & 1
    j2 = (~(i2 ^ s)) & 1
    hw1 = 0xF000 | (s << 10) | imm10
    hw2 = 0xD000 | (j1 << 13) | (j2 << 11) | imm11
    return struct.pack("<HH", hw1, hw2)


def compile_tail_hook() -> tuple[bytes, dict[str, int]]:
    gcc = _find_tool("arm-none-eabi-gcc")
    objcopy = _find_tool("arm-none-eabi-objcopy")
    nm = _find_tool("arm-none-eabi-nm")

    src = HERE / "wired_lateread_dav2wired.c"
    ld = HERE / "wired_lateread_dav2wired.ld"
    with tempfile.TemporaryDirectory() as td_dir:
        elf = Path(td_dir) / "tail.elf"
        bin_path = Path(td_dir) / "tail.bin"
        subprocess.run(
            [
                gcc,
                "-mcpu=cortex-m0plus",
                "-mthumb",
                "-Os",
                "-ffreestanding",
                "-nostdlib",
                "-fno-builtin",
                "-Wl,--gc-sections",
                f"-T{ld}",
                str(src),
                "-o",
                str(elf),
            ],
            check=True,
        )
        subprocess.run([objcopy, "-O", "binary", str(elf), str(bin_path)], check=True)
        nm_out = subprocess.check_output([nm, "-n", str(elf)], text=True)
        syms: dict[str, int] = {}
        for line in nm_out.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[2] in ("usb0_isr_hook", "motion_poll_hook"):
                syms[parts[2]] = int(parts[0], 16)
        assert "usb0_isr_hook" in syms and "motion_poll_hook" in syms, f"Missing syms: {syms}"
        raw = bin_path.read_bytes()
    assert len(raw) <= (STATE_VA - TAIL_VA), f"Tail payload too large: {len(raw)} B"
    return raw, syms


def build_tail_wired_image(stock_fw: bytes) -> tuple[bytes, dict]:
    unlocked_fw = bytearray(td.build_patched_image(stock_fw))
    ver_off = bd.INTERNAL_VER_VA - BASE
    assert bytes(unlocked_fw[ver_off : ver_off + 3]) == bd.INTERNAL_VER_STOCK
    unlocked_fw[ver_off : ver_off + 3] = bd.INTERNAL_VER_PATCHED

    tail_bin, syms = compile_tail_hook()
    tail_off = TAIL_VA - BASE
    assert len(unlocked_fw) <= tail_off
    unlocked_fw.extend(b"\xFF" * (tail_off - len(unlocked_fw)))
    unlocked_fw.extend(tail_bin)
    if len(unlocked_fw) % 4:
        unlocked_fw.extend(b"\xFF" * (4 - (len(unlocked_fw) % 4)))

    orig_usb_bl = bytes(unlocked_fw[USB0_ISR_BL_SITE - BASE : USB0_ISR_BL_SITE - BASE + 4])
    exp_usb_bl = encode_bl(USB0_ISR_BL_SITE, 0x20005250)
    assert orig_usb_bl == exp_usb_bl, f"Unexpected USB0 BL @ 0x{USB0_ISR_BL_SITE:X}: {orig_usb_bl.hex()}"

    orig_mot_bl = bytes(unlocked_fw[MOTION_TASK_BL_SITE - BASE : MOTION_TASK_BL_SITE - BASE + 4])
    exp_mot_bl = encode_bl(MOTION_TASK_BL_SITE, 0x20009408)
    assert orig_mot_bl == exp_mot_bl, f"Unexpected motion BL @ 0x{MOTION_TASK_BL_SITE:X}: {orig_mot_bl.hex()}"

    unlocked_fw[USB0_ISR_BL_SITE - BASE : USB0_ISR_BL_SITE - BASE + 4] = encode_bl(
        USB0_ISR_BL_SITE, syms["usb0_isr_hook"]
    )
    unlocked_fw[MOTION_TASK_BL_SITE - BASE : MOTION_TASK_BL_SITE - BASE + 4] = encode_bl(
        MOTION_TASK_BL_SITE, syms["motion_poll_hook"]
    )

    meta = {
        "model": "Razer DeathAdder V2 Wired (0084, LPC51U68 + PAW3399)",
        "orig_size": len(stock_fw),
        "tail_va": hex(TAIL_VA),
        "tail_size": len(tail_bin),
        "state_va": hex(STATE_VA),
        "usb0_isr_hook": hex(syms["usb0_isr_hook"]),
        "motion_poll_hook": hex(syms["motion_poll_hook"]),
        "final_size": len(unlocked_fw),
        "final_sha256": hashlib.sha256(unlocked_fw).hexdigest(),
        "physical_flash_verified": False,
    }
    return bytes(unlocked_fw), meta


def encode_ihex_lines(fw: bytes, base_va: int = BASE, start_rec: str | None = None) -> list[str]:
    def rec(addr: int, kind: int, payload: bytes) -> str:
        raw = bytes([len(payload), (addr >> 8) & 0xFF, addr & 0xFF, kind]) + payload
        cs = (-sum(raw)) & 0xFF
        return ":" + raw.hex().upper() + f"{cs:02X}"

    lines: list[str] = []
    cur_hi: int | None = None
    for off in range(0, len(fw), 16):
        va = base_va + off
        hi = (va >> 16) & 0xFFFF
        if hi != cur_hi:
            lines.append(rec(0, 4, struct.pack(">H", hi)))
            cur_hi = hi
        chunk = fw[off : off + 16]
        lines.append(rec(va & 0xFFFF, 0, chunk))
    if start_rec:
        lines.append(start_rec)
    lines.append(":00000001FF")
    return lines


def rebuild_dotnet_resources(orig_res: bytes, new_ver: str, new_lines: list[str]) -> bytes:
    with tempfile.TemporaryDirectory() as td_dir:
        in_p = Path(td_dir) / "in.resources"
        out_p = Path(td_dir) / "out.resources"
        lines_p = Path(td_dir) / "lines.json"
        in_p.write_bytes(orig_res)
        lines_p.write_text(json.dumps(new_lines), encoding="utf-8")

        ps = r"""
$ErrorActionPreference = 'Stop'
$rr = New-Object System.Resources.ResourceReader($env:DAV2_IN)
$rw = New-Object System.Resources.ResourceWriter($env:DAV2_OUT)
$arr = ConvertFrom-Json (Get-Content -Raw -Encoding UTF8 $env:DAV2_LINES)
$e = $rr.GetEnumerator()
while ($e.MoveNext()) {
    $k = [string]$e.Key
    $v = $e.Value
    if ($k -match '^DevFWLine\d+$') { continue }
    if ($k -eq 'DevFWVer') { $v = $env:DAV2_VER }
    if ($k -eq 'DevFWLineNum') { $v = [string]$arr.Length }
    $rw.AddResource($k, $v)
}
for ($i = 0; $i -lt $arr.Length; $i++) {
    $rw.AddResource(('DevFWLine' + $i), [string]$arr[$i])
}
$rr.Close()
$rw.Generate()
$rw.Close()
"""
        env = os.environ.copy()
        env["DAV2_IN"] = str(in_p)
        env["DAV2_OUT"] = str(out_p)
        env["DAV2_VER"] = new_ver
        env["DAV2_LINES"] = str(lines_p)
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, check=True)
        return out_p.read_bytes()



def decode_ihex_any(entries: dict) -> bytes:
    chunks = {}
    hi = 0
    for k, v in sorted(entries.items(), key=lambda kv: int(kv[0][9:]) if kv[0].startswith("DevFWLine") and kv[0][9:].isdigit() else -1):
        if not (k.startswith("DevFWLine") and k[9:].isdigit()):
            continue
        s = v["val"].strip()
        if not s.startswith(":"):
            continue
        b = bytes.fromhex(s[1:])
        cnt, addr, typ = b[0], (b[1] << 8) | b[2], b[3]
        data = b[4 : 4 + cnt]
        if typ == 4:
            hi = (data[0] << 8) | data[1]
        elif typ == 0:
            base = (hi << 16) | addr
            for i, bv in enumerate(data):
                chunks[base + i] = bv
    lo = min(chunks)
    end = max(chunks) + 1
    assert lo == BASE
    out = bytearray(b"\xFF" * (end - lo))
    for a, bv in chunks.items():
        out[a - lo] = bv
    return bytes(out)

def build_sfx(official_exe: Path, output_exe: Path, fw_target: bytes, gate_ver: str) -> dict:
    raw = official_exe.read_bytes()
    old_zip = zipfile.ZipFile(io.BytesIO(raw[bd.ZIP_START_OFFSET:]), "r")
    res_bytes = old_zip.read("DeviceUpdater.resources")
    entries = bd.parse_dotnet_resources(res_bytes)

    start_rec = None
    for k, v in entries.items():
        if k.startswith("DevFWLine") and k[9:].isdigit():
            s = v["val"].strip()
            if len(s) >= 9 and s[7:9].upper() == "05":
                start_rec = s
                break

    new_lines = encode_ihex_lines(fw_target, BASE, start_rec=start_rec)
    new_res = rebuild_dotnet_resources(res_bytes, gate_ver, new_lines)

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as nz:
        for info in old_zip.infolist():
            data = new_res if info.filename == "DeviceUpdater.resources" else old_zip.read(info.filename)
            zi = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            nz.writestr(zi, data, compress_type=info.compress_type)
    zip_bytes = zbuf.getvalue()

    sfx_mut = bytearray(raw[: bd.ZIP_START_OFFSET])
    pe_off = struct.unpack_from("<I", sfx_mut, 0x3C)[0]
    opt_magic = struct.unpack_from("<H", sfx_mut, pe_off + 24)[0]
    dd_off = pe_off + 24 + (96 if opt_magic == 0x10B else 112)
    # Clear Authenticode signature directory
    struct.pack_into("<II", sfx_mut, dd_off + 32, 0, 0)
    if hasattr(bd, "ZIP_LEN_OFFSET") and bd.ZIP_LEN_OFFSET:
        struct.pack_into("<I", sfx_mut, bd.ZIP_LEN_OFFSET, len(zip_bytes))
    final_exe = bytearray(sfx_mut) + zip_bytes
    csum_off = pe_off + 24 + 64
    struct.pack_into("<I", final_exe, csum_off, 0)
    struct.pack_into("<I", final_exe, csum_off, bd.calc_pe_checksum(final_exe))

    output_exe.write_bytes(bytes(final_exe))

    # Full readback verification
    rb = output_exe.read_bytes()
    assert bd.calc_pe_checksum(rb) == struct.unpack_from("<I", rb, csum_off)[0]
    rb_zip = zipfile.ZipFile(io.BytesIO(rb[bd.ZIP_START_OFFSET:]), "r")
    assert rb_zip.testzip() is None
    rb_ent = bd.parse_dotnet_resources(rb_zip.read("DeviceUpdater.resources"))
    assert rb_ent["DevFWVer"]["val"] == gate_ver
    rb_fw = decode_ihex_any(rb_ent)
    assert rb_fw == fw_target

    return {
        "new_ihex_lines": len(new_lines),
        "orig_res_len": len(res_bytes),
        "new_res_len": len(new_res),
        "fw_len": len(rb_fw),
        "fw_sha256": hashlib.sha256(rb_fw).hexdigest(),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--official-exe", type=Path, default=DEFAULT_OFFICIAL_EXE)
    ap.add_argument("--out", type=Path, default=HERE / OUT_EXE_NAME)
    args = ap.parse_args()

    td.OFFICIAL_EXE = args.official_exe
    stock_fw = td.load_stock_image()
    patched_fw, meta = build_tail_wired_image(stock_fw)
    sfx_meta = build_sfx(args.official_exe, args.out, patched_fw, bd.UPGRADE_GATE_VER)
    meta["sfx"] = {
        "output_exe": str(args.out),
        "size": args.out.stat().st_size,
        "sha256": hashlib.sha256(args.out.read_bytes()).hexdigest(),
        "gate_ver": bd.UPGRADE_GATE_VER,
        "details": sfx_meta,
    }
    print(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
