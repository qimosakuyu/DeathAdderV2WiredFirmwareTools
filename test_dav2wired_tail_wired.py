#!/usr/bin/env python3
"""
test_dav2wired_tail_wired.py
----------------------------
Offline Unicorn Cortex-M0+ verification suite for Razer DeathAdder V2 Wired (0084)
USB0 SOF + EP1_IN adaptive late-read / phase-lock patch.
"""
from __future__ import annotations

import struct
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

import test_dav2wired_dispatch as td
import build_dav2wired_tail_wired as tw

USB0_BASE = 0x40084000
USB0_INTSTAT = 0x40084020
CTIMER0_BASE = 0x40008000
CTIMER0_TC = 0x40008008
SRAMX_BASE = 0x04000000
SRAMX_SIZE = 0x8000
SENSOR_MODE_ADDR = 0x040003F5
POLL_DIV_ADDR = 0x04000AFB
MS_CNT_ADDR = 0x040004FF
STATE_VA = tw.STATE_VA
STOCK_USB_ISR = 0x20005250
STOCK_MOTION_TASK = 0x20009408
SENTINEL_LR = 0x2000FFFC


def make_emu(fw: bytes):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    mu.mem_map(0x20000000, 0x10000)
    mu.mem_map(SRAMX_BASE, SRAMX_SIZE)
    mu.mem_map(USB0_BASE, 0x1000)
    mu.mem_map(CTIMER0_BASE, 0x1000)
    mu.mem_write(0x20000000, fw)

    calls = {"usb_isr": 0, "motion_task": 0, "usb_arg": 0}

    def hook_code(uc, addr, size, user_data):
        if addr == STOCK_USB_ISR:
            calls["usb_isr"] += 1
            calls["usb_arg"] = uc.reg_read(UC_ARM_REG_R0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR) | 1)
        elif addr == STOCK_MOTION_TASK:
            calls["motion_task"] += 1
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR) | 1)

    mu.hook_add(UC_HOOK_CODE, hook_code)
    return mu, calls


def call_fn(mu: Uc, fn_va: int, r0: int = 0):
    mu.reg_write(UC_ARM_REG_SP, 0x04007F00)
    mu.reg_write(UC_ARM_REG_LR, SENTINEL_LR | 1)
    mu.reg_write(UC_ARM_REG_R0, r0)
    mu.emu_start(fn_va | 1, SENTINEL_LR)


def read_state(mu: Uc):
    raw = mu.mem_read(STATE_VA, 44)
    (magic, last_sof, phase, sof_seq, ep1_seq, fires,
     last_seen_sof_seq, last_poll_tc, wraps_since_sof, sof_loss_recoveries,
     sof_seen, ep1_seen, polled, _) = struct.unpack('<IIIIIIIIIIBBBB', raw)
    return {
        'magic': magic, 'last_sof_tc': last_sof, 'ep1in_phase_ticks': phase,
        'sof_seq': sof_seq, 'ep1in_seq': ep1_seq, 'lateread_fires': fires,
        'last_seen_sof_seq': last_seen_sof_seq, 'last_poll_tc': last_poll_tc,
        'wraps_since_sof': wraps_since_sof, 'sof_loss_recoveries': sof_loss_recoveries,
        'sof_seen': sof_seen, 'ep1in_seen': ep1_seen, 'polled_this_sof': polled,
    }


def run_tests() -> None:
    td.OFFICIAL_EXE = tw.DEFAULT_OFFICIAL_EXE
    stock_fw = td.load_stock_image()
    patched_fw, meta = tw.build_tail_wired_image(stock_fw)
    usb_hook = int(meta["usb0_isr_hook"], 16)
    mot_hook = int(meta["motion_poll_hook"], 16)

    # T1: Pre-SOF failsafe -> immediate passthrough to stock motion task
    mu, calls = make_emu(patched_fw)
    mu.mem_write(SENSOR_MODE_ADDR, bytes([0]))
    mu.mem_write(POLL_DIV_ADDR, bytes([1]))
    call_fn(mu, mot_hook)
    assert calls["motion_task"] == 1, f"T1 failed: {calls}"
    print("[PASS] T1: Pre-SOF failsafe passes directly through to stock motion task")

    # T2: USB0 FRAME_INT captures CTIMER0->TC and forwards handle to stock USB ISR
    mu.mem_write(USB0_INTSTAT, struct.pack("<I", 1 << 30))
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 12000))
    call_fn(mu, usb_hook, r0=0x040008E0)
    st = read_state(mu)
    assert calls["usb_isr"] == 1 and calls["usb_arg"] == 0x040008E0
    assert st["sof_seen"] == 1 and st["last_sof_tc"] == 12000 and st["sof_seq"] == 1
    print("[PASS] T2: USB0 FRAME_INT captures CTIMER0->TC & forwards stock USB ISR")

    # T3: Default 700 us late-read gate holds off before 67200 ticks, fires once per SOF
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 12000 + 48000))  # 500 us
    call_fn(mu, mot_hook)
    assert calls["motion_task"] == 1, "T3a should hold off before 700 us"
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 12000 + 67200))  # 700 us
    call_fn(mu, mot_hook)
    assert calls["motion_task"] == 2, "T3b should fire at 700 us"
    assert mu.mem_read(MS_CNT_ADDR, 1)[0] == 1, "T3b should arm stock ms counter"
    # Duplicate call in same SOF suppressed
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 12000 + 75000))
    call_fn(mu, mot_hook)
    assert calls["motion_task"] == 2, "T3c must suppress duplicate read in same SOF"
    print("[PASS] T3: Default 700 us late-read gate + single-fire per SOF")

    # T4: EP1_IN phase lock adapts target across CTIMER0 96000-tick wraparound
    mu.mem_write(USB0_INTSTAT, struct.pack("<I", 1 << 30))
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 84000))
    call_fn(mu, usb_hook, r0=0x040008E0)
    # EP1_IN arrives 550 us (52800 ticks) after SOF -> TC = (84000+52800)%96000 = 40800
    mu.mem_write(USB0_INTSTAT, struct.pack("<I", 1 << 3))
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 40800))
    call_fn(mu, usb_hook, r0=0x040008E0)
    st = read_state(mu)
    assert st["ep1in_seen"] == 1 and st["ep1in_phase_ticks"] == 52800, f"T4a phase={st}"
    # Next SOF at TC=84000 -> target = 52800 - 15360 = 37440 ticks (390 us)
    mu.mem_write(USB0_INTSTAT, struct.pack("<I", 1 << 30))
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 84000))
    call_fn(mu, usb_hook, r0=0x040008E0)
    # At +35000 ticks -> TC = 23000 -> hold off
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 23000))
    call_fn(mu, mot_hook)
    assert calls["motion_task"] == 2, "T4b should hold off before adapted 390 us target"
    # At +38000 ticks -> TC = 26000 -> fire!
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 26000))
    call_fn(mu, mot_hook)
    assert calls["motion_task"] == 3, "T4c should fire at adapted 390 us target across wrap"
    print("[PASS] T4: EP1_IN phase lock + 96000-tick wraparound + 160 us SPI margin")

    # T5: Calibration mode (SENSOR_MODE_BYTE == 4) bypasses late-read gate
    mu.mem_write(SENSOR_MODE_ADDR, bytes([4]))
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 85000))
    call_fn(mu, mot_hook)
    assert calls["motion_task"] == 4, "T5 failed: calibration mode must bypass"
    print("[PASS] T5: Surface calibration mode (mode=4) bypasses cleanly to stock")

    # T6: 500 Hz / 125 Hz (divider > 1) bypasses late-read gate
    mu.mem_write(SENSOR_MODE_ADDR, bytes([0]))
    mu.mem_write(POLL_DIV_ADDR, bytes([2]))
    call_fn(mu, mot_hook)
    assert calls["motion_task"] == 5, "T6 failed: divider=2 must bypass"
    print("[PASS] T6: Non-1000 Hz polling rate (500/125 Hz) bypasses directly to stock")

    # T7: 950 us safety failsafe releases motion poll
    mu.mem_write(POLL_DIV_ADDR, bytes([1]))
    mu.mem_write(USB0_INTSTAT, struct.pack("<I", 1 << 30))
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 0))
    call_fn(mu, usb_hook, r0=0x040008E0)
    mu.mem_write(CTIMER0_TC, struct.pack("<I", 92000))
    call_fn(mu, mot_hook)
    assert calls["motion_task"] == 6, "T7 failed: 950 us failsafe must release"
    print("[PASS] T7: 950 us safety failsafe releases motion poll")

    # T8: Existing 0B:86 hook inside init cave @ 0x200024F0 untouched
    unlocked_fw = td.build_patched_image(stock_fw)
    cave_off = 0x24F0
    assert patched_fw[cave_off : cave_off + 0x21C] == unlocked_fw[cave_off : cave_off + 0x21C]
    print("[PASS] T8: Existing 0B:86 hook inside init cave @ 0x200024F0 is byte-for-byte untouched")

    print("\nALL 8/8 DAV2 0084 WIRED LATE-READ TESTS PASSED!")


if __name__ == "__main__":
    run_tests()
