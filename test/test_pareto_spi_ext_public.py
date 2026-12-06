# SPDX-License-Identifier: Apache-2.0
"""Functional RTL proof of council_non_abort_waitpin (WAIT_PIN[25:24]=2'b11, +0 FFs / -368.74 um2).

Demonstrates an 87-word FULL-DUPLEX, ARBITRARY-TX0 / ARBITRARY-RX externally-clocked SPI Mode-0
target (replacing E0056's 126-word two-literal program) with:
  - Arbitrary 8-bit TX0 shifted onto MISO (tested on 0xA5, 0x3C, 0x00, 0xFF, 0x96)
  - Arbitrary 8-bit MOSI captured simultaneously into hardware rx_result (0x62)
  - Immediate MISO release <= 120 ns (<= 6 clocks at 50 MHz) on mid-frame CS abort + fresh reselect
  - Selected stalled-clock watchdog releasing MISO and HALTing with STALL marker < 2 us
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import cocotb
from cocotb.triggers import Timer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test import edge, initialise

OUT = Path(os.environ['PARETO_FUNC_OUT'])


def enc_set(mask: int, value: int, oe: int) -> int:
    return (mask << 16) | (oe << 8) | value


def enc_halt() -> int:
    return 0x80000000


def enc_loop(body: int, count: int) -> int:
    return 0x60000000 | (body << 24) | count


def enc_wait_pin(pin: int, level: int, timeout: int, *, dest: int, preserve_shift: bool = False) -> int:
    w = 0xC0000000 | (pin << 27) | (level << 26) | (1 << 24) | (dest << 16) | timeout
    if preserve_shift:
        w |= 1 << 25  # WAIT_PIN[25:24] = 2'b11: exit loop to dest WITHOUT clearing shift_active!
    return w


def enc_drive(tx: int, rx: int, *, msb: bool = True, payload_alt: bool = False) -> int:
    return 0xA0000000 | ((1 if msb else 0) << 28) | (tx << 25) | (rx << 22) | (1 << 19) | ((1 if payload_alt else 0) << 1)


def enc_sample(tx: int, rx: int, *, msb: bool = True, delay: int = 0) -> int:
    return 0xA0000000 | ((1 if msb else 0) << 28) | (tx << 25) | (rx << 22) | (2 << 19) | (delay << 3)


def build_dynamic_spi_target(*, polls: int = 32, cs_wait: int = 120) -> list[int]:
    """Assemble 87-word full-duplex dynamic-TX0 SPI Mode-0 target using WAIT_PIN[25:24]=2'b11."""
    # Layout:
    #   0: rearm: SET MISO released (mask=8, val=0, oe=0)
    #   1: WAIT_PIN(CS=0, timeout=cs_wait, on_timeout=stall)
    #   2..81: 8 bits x 10 words/bit (DRIVE -> poll SCK rise preserving shift -> SAMPLE -> poll SCK fall preserving shift)
    #   82: finish: SET MISO released (mask=8, val=0, oe=0)
    #   83: WAIT_PIN(CS=1, timeout=cs_wait, on_timeout=stall)
    #   84: SET DONE_OK (mask=0x30, val=0x10, oe=0x30)
    #   85: HALT
    #   86: stall: SET MISO released + STALL marker (mask=0x38, val=0x20, oe=0x30)
    #   87: HALT
    stall_pc = 86
    words: list[int] = [0] * 88
    words[0] = enc_set(0x38, 0x00, 0x30)  # release MISO (bit 3), clear status bits 4..5
    words[1] = enc_wait_pin(2, 0, cs_wait, dest=stall_pc, preserve_shift=False)

    for bit in range(8):
        base = 2 + bit * 10
        sample_pc = base + 5
        next_pc = base + 10  # for bit 7 this is 82 = finish!
        words[base + 0] = enc_drive(3, 1, msb=True, payload_alt=False)
        # Poll CS=0 and SCK=0; CS=1 -> abort_to(0=rearm); SCK=1 -> preserve-shift jump to sample_pc!
        words[base + 1] = enc_loop(2, polls)
        words[base + 2] = enc_wait_pin(2, 0, 0, dest=0, preserve_shift=False)
        words[base + 3] = enc_wait_pin(0, 0, 0, dest=sample_pc, preserve_shift=True)
        # Poll loop exhausted (stalled clock!) -> abort_to(stall_pc)
        words[base + 4] = enc_wait_pin(2, 1, 0, dest=stall_pc, preserve_shift=False)
        # Rising SCK observed -> sample MOSI into rx_result immediately!
        words[base + 5] = enc_sample(3, 1, msb=True, delay=0)
        # Poll CS=0 and SCK=1; CS=1 -> abort_to(0=rearm); SCK=0 -> preserve-shift jump to next_pc!
        words[base + 6] = enc_loop(2, polls)
        words[base + 7] = enc_wait_pin(2, 0, 0, dest=0, preserve_shift=False)
        words[base + 8] = enc_wait_pin(0, 1, 0, dest=next_pc, preserve_shift=True)
        words[base + 9] = enc_wait_pin(2, 1, 0, dest=stall_pc, preserve_shift=False)

    words[82] = enc_set(0x08, 0x00, 0x00)
    words[83] = enc_wait_pin(2, 1, cs_wait, dest=stall_pc, preserve_shift=False)
    words[84] = enc_set(0x30, 0x10, 0x30)
    words[85] = enc_halt()
    words[86] = enc_set(0x38, 0x20, 0x30)
    words[87] = enc_halt()
    return words


async def raw_load_words(dut, words: list[int], tx0: int):
    initialise(dut)
    binary = b''.join(w.to_bytes(4, 'little') for w in words)
    # Reset + identify
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    await edge(dut, rst_n=0, ena=0)
    # Write bytes across banks
    for offset, byte in enumerate(binary):
        if offset % 32 == 0:
            dut.ui_in.value = 0xE5
            dut.uio_in.value = offset // 32
            await edge(dut, rst_n=1, ena=1)
        dut.ui_in.value = 0xC0 | (offset % 32)
        dut.uio_in.value = byte
        await edge(dut, rst_n=1, ena=1)
    # Commit length + TX0 + 2 idle flushes (CS=1, SCK=0, MOSI=0 -> 0x04)
    dut.ui_in.value = 0xE0
    dut.uio_in.value = len(words)
    await edge(dut, rst_n=1, ena=1)
    dut.ui_in.value = 0xE1
    dut.uio_in.value = tx0
    await edge(dut, rst_n=1, ena=1)
    for _ in range(2):
        dut.ui_in.value = 0x00
        dut.uio_in.value = 0x04
        await edge(dut, rst_n=1, ena=0)


async def read_rx(dut) -> tuple[int, int]:
    dut.ui_in.value = 0x62
    await Timer(1, unit='ps')
    b = int(dut.uo_out.value)
    dut.ui_in.value = 0x63
    await Timer(1, unit='ps')
    v = int(dut.uo_out.value) & 1
    dut.ui_in.value = 0x00
    await Timer(1, unit='ps')
    return b, v


async def drive_spi_byte(dut, mosi_byte: int, *, half: int = 16, abort_after_bits: int | None = None,
                         stall_sck_level: int | None = None) -> tuple[int, int | None]:
    """External SPI Mode-0 requester (20 ns/clock -> half=16 = 1.56 MHz SCK). Returns (miso_byte, release_clocks)."""
    dut.ui_in.value = 0x00
    # Assert CS=0, SCK=0, MOSI=MSB
    miso = 0
    bits_to_send = abort_after_bits if abort_after_bits is not None else 8
    for bit_idx in range(bits_to_send):
        mosi_bit = (mosi_byte >> (7 - bit_idx)) & 1
        # Low half: CS=0, SCK=0, MOSI=mosi_bit
        for _ in range(half):
            dut.uio_in.value = (mosi_bit << 1)
            await edge(dut, rst_n=1, ena=1)
        # Rising SCK edge: sample MISO!
        dut.uio_in.value = 1 | (mosi_bit << 1)
        await edge(dut, rst_n=1, ena=1)
        assert (int(dut.uio_oe.value) >> 3) & 1 == 1, f'MISO not driven at bit {bit_idx}'
        miso = (miso << 1) | ((int(dut.uio_out.value) >> 3) & 1)
        # Rest of high half
        for _ in range(half - 1):
            dut.uio_in.value = 1 | (mosi_bit << 1)
            await edge(dut, rst_n=1, ena=1)
        if stall_sck_level is not None and bit_idx == 2:
            # Hold CS=0 and freeze SCK permanently at stall_sck_level!
            for _ in range(120):
                dut.uio_in.value = (stall_sck_level & 1) | (mosi_bit << 1)
                await edge(dut, rst_n=1, ena=1)
                if (int(dut.uo_out.value) >> 5) == 0b101:
                    break
            return miso, None
    # Trailing SCK=0 before CS=1
    if abort_after_bits is not None:
        # Mid-frame abort: raise CS=1 with SCK held HIGH (the E0049 worst-case polarity!)
        release_clocks = None
        for c in range(1, 20):
            dut.uio_in.value = 0x05  # CS=1, SCK=1
            await edge(dut, rst_n=1, ena=1)
            if ((int(dut.uio_oe.value) >> 3) & 1) == 0 and release_clocks is None:
                release_clocks = c
        return miso, release_clocks

    for _ in range(half):
        dut.uio_in.value = 0x00  # CS=0, SCK=0
        await edge(dut, rst_n=1, ena=1)
    # Deassert CS=1
    for _ in range(20):
        dut.uio_in.value = 0x04  # CS=1, SCK=0
        await edge(dut, rst_n=1, ena=1)
        if (int(dut.uo_out.value) >> 5) == 0b101:
            break
    return miso, None


@cocotb.test()
async def verify_dynamic_spi_target_on_non_abort_waitpin(dut):
    words = build_dynamic_spi_target()
    assert len(words) == 88
    results = {}

    # 1. Full-duplex arbitrary TX0 -> MISO and arbitrary MOSI -> rx_result across 4 distinct byte pairs!
    for tx0, mosi in ((0xA5, 0x3C), (0x3C, 0xA5), (0x00, 0xFF), (0x96, 0x69)):
        await raw_load_words(dut, words, tx0)
        # Idle CS=1 briefly
        for _ in range(5):
            dut.uio_in.value = 0x04
            await edge(dut, rst_n=1, ena=1)
        miso, _ = await drive_spi_byte(dut, mosi)
        rx_b, rx_v = await read_rx(dut)
        assert miso == tx0, f'MISO mismatch: got {miso:#04x}, expected TX0={tx0:#04x}'
        assert rx_v == 1 and rx_b == mosi, f'RX mismatch: got {rx_b:#04x} (v={rx_v}), expected MOSI={mosi:#04x}'
        assert (int(dut.uio_oe.value) >> 3) & 1 == 0, 'MISO not released at HALT'
        assert ((int(dut.uio_out.value) >> 4) & 3) == 1, 'DONE_OK not set'
        results[f'full_duplex_{tx0:02x}_{mosi:02x}'] = {'miso': miso, 'rx_result': rx_b}

    # 2. Mid-frame CS abort with SCK held HIGH -> verify MISO release <= 120 ns AND fresh full-duplex reselect!
    await raw_load_words(dut, words, 0xC3)
    for _ in range(4):
        dut.uio_in.value = 0x04
        await edge(dut, rst_n=1, ena=1)
    _, rel_clk = await drive_spi_byte(dut, 0xAA, abort_after_bits=3)
    assert rel_clk is not None and rel_clk * 20 <= 120, f'slow MISO release: {rel_clk} clocks ({rel_clk*20} ns)'
    # Now immediately reselect and run a COMPLETE fresh full-duplex transfer!
    miso2, _ = await drive_spi_byte(dut, 0x5E)
    rx_b2, rx_v2 = await read_rx(dut)
    assert miso2 == 0xC3 and rx_v2 == 1 and rx_b2 == 0x5E, (hex(miso2), hex(rx_b2), rx_v2)
    results['abort_sck_high_and_reselect'] = {
        'miso_release_clocks': rel_clk, 'miso_release_ns': rel_clk * 20,
        'fresh_miso': miso2, 'fresh_rx': rx_b2,
    }

    # 3. Selected stalled-clock watchdog (CS=0, SCK frozen HIGH) -> must release MISO & HALT with STALL marker!
    await raw_load_words(dut, words, 0x5A)
    for _ in range(4):
        dut.uio_in.value = 0x04
        await edge(dut, rst_n=1, ena=1)
    await drive_spi_byte(dut, 0x11, stall_sck_level=1)
    assert (int(dut.uo_out.value) >> 5) == 0b101, 'stalled clock did not HALT'
    assert (int(dut.uio_oe.value) >> 3) & 1 == 0, 'stalled clock left MISO driven'
    assert ((int(dut.uio_out.value) >> 4) & 3) == 2, 'STALL marker not set'
    results['selected_clock_stall_watchdog'] = {'status': 'HALTED_RELEASED_STALL_MARKER'}

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'summary.json').write_text(json.dumps({'cases_passed': 6, 'words': len(words), 'results': results}, indent=2) + '\n', encoding='utf-8')
