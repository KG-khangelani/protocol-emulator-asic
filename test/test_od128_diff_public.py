# SPDX-License-Identifier: Apache-2.0
"""Differential fuzzer: compares tools/od128_sim.py edge-for-edge against production v0.1.0 RTL/netlist."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import random
import sys

import cocotb
from cocotb.triggers import Timer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assembler import assemble, load_plan
from tools.od128_sim import Od128Chip
from test import edge, initialise

OUT = Path(os.environ['OD128_DIFF_OUT'])
IS_NETLIST = os.environ.get('OD128_DIFF_NETLIST', '') == '1'


def gen_random_word(rng: random.Random, pc: int, length: int) -> int:
    """Generate a rich mix of valid full-ISA words and deliberate illegal/boundary words."""
    kind = rng.randrange(12)
    if kind == 0:  # SET
        return (rng.randrange(256) << 16) | (rng.randrange(256) << 8) | rng.randrange(256)
    if kind == 1:  # WAIT (short 0..6)
        return 0x40000000 | rng.randrange(7)
    if kind == 2:  # HALT
        return 0x80000000
    if kind == 3:  # LOOP (count 0..4, valid forward body)
        max_body = min(31, max(1, length - pc - 2))
        body = rng.randint(1, max_body) if pc + 2 < length else 1
        count = rng.choice([0, 0, 1, 2, 3])
        return 0x60000000 | (body << 24) | count
    if kind == 4:  # WAIT_PIN fault/skip/jump
        pin = rng.randrange(8)
        lvl = rng.randrange(2)
        tmo = rng.randrange(5)
        mode = rng.randrange(3)
        w = 0xC0000000 | (pin << 27) | (lvl << 26) | tmo
        if mode == 1:
            w |= 1 << 25  # skip
        elif mode == 2:
            dest = rng.randrange(max(1, length))
            w |= (1 << 24) | (dest << 16)  # absolute jump/abort
        return w
    if kind == 5:  # SHIFT_STEP
        tx = rng.randrange(8)
        rx = (tx + rng.randint(1, 7)) % 8
        return 0xA0000000 | (rng.randrange(2) << 28) | (tx << 25) | (rx << 22) | (rng.randrange(2) << 1) | rng.randrange(2)
    if kind == 6:  # SHIFT_BURST (period 2..5)
        tx = rng.randrange(8)
        rx = (tx + rng.randint(1, 7)) % 8
        period = rng.randint(2, 5)
        return 0xA0000000 | (rng.randrange(2) << 28) | (tx << 25) | (rx << 22) | (1 << 21) | (period << 5)
    if kind == 7:  # DRIVE + aux
        tx = rng.randrange(8)
        rx = (tx + rng.randint(1, 7)) % 8
        aux_mask = rng.randrange(256) & ~((1 << tx) | (1 << rx))
        aux_val = rng.randrange(256)
        return (
            0xA0000000 | (rng.randrange(2) << 28) | (tx << 25) | (rx << 22)
            | (1 << 19) | (aux_mask << 11) | (aux_val << 3) | (rng.randrange(2) << 1) | rng.randrange(2)
        )
    if kind == 8:  # SAMPLE (delay 0..4)
        tx = rng.randrange(8)
        rx = (tx + rng.randint(1, 7)) % 8
        delay = rng.randrange(5)
        return 0xA0000000 | (rng.randrange(2) << 28) | (tx << 25) | (rx << 22) | (2 << 19) | (delay << 3)
    if kind == 9:  # Valid DRIVE -> SAMPLE matching pair helper (single DRIVE on pin 0/1)
        aux_mask = rng.randrange(256) & ~0x03
        return 0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (1 << 19) | (aux_mask << 11) | (rng.randrange(256) << 3) | rng.randrange(4)
    if kind == 10:  # Valid matching SAMPLE on pin 0/1
        return 0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (2 << 19) | (rng.randrange(4) << 3)
    # kind == 11: deliberate reserved/illegal encoding to stress FAULT transitions
    return rng.getrandbits(32)


async def step_both(dut, ref: Od128Chip, *, rst_n: int, ena: int, ui_in: int, uio_in: int,
                    ctx: str, check_comb_regs: bool = False) -> tuple[int, int, int]:
    dut.ui_in.value = ui_in
    dut.uio_in.value = uio_in
    await edge(dut, rst_n=rst_n, ena=ena)
    ref_out = ref.tick(rst_n=rst_n, ena=ena, ui_in=ui_in, uio_in=uio_in)
    dut_uo = int(dut.uo_out.value)
    dut_uio = int(dut.uio_out.value)
    dut_oe = int(dut.uio_oe.value)
    assert (dut_uo, dut_uio, dut_oe) == (ref_out['uo_out'], ref_out['uio_out'], ref_out['uio_oe']), (
        f'{ctx}: DUT=({dut_uo:#04x},{dut_uio:#04x},{dut_oe:#04x}) '
        f'REF=({ref_out["uo_out"]:#04x},{ref_out["uio_out"]:#04x},{ref_out["uio_oe"]:#04x}) '
        f'inputs=(rst_n={rst_n}, ena={ena}, ui_in={ui_in:#04x}, uio_in={uio_in:#04x})'
    )
    if check_comb_regs and rst_n and (ui_in & 0x80) == 0:
        for reg_sel in (0x61, 0x62, 0x63, 0x64, 0x65, 0x66, 0x67):
            dut.ui_in.value = reg_sel
            await Timer(1, unit='ps')
            d_reg = int(dut.uo_out.value)
            r_reg = ref.outputs(reg_sel)['uo_out']
            assert d_reg == r_reg, f'{ctx} comb reg {reg_sel:#04x}: DUT={d_reg:#04x} REF={r_reg:#04x}'
        dut.ui_in.value = ui_in
        await Timer(1, unit='ps')
    return dut_uo, dut_uio, dut_oe


@cocotb.test()
async def differential_full_isa_fuzzer(dut):
    assert not hasattr(dut, 'engine_instruction'), 'must test public pins only'
    rng = random.Random(0x20261206)
    num_programs = 20 if IS_NETLIST else 120
    total_edges = 0
    hasher = hashlib.sha256()

    for prog_idx in range(num_programs):
        initialise(dut)
        ref = Od128Chip()
        # Reset edge
        await step_both(dut, ref, rst_n=0, ena=0, ui_in=0, uio_in=0, ctx=f'p{prog_idx}/reset')
        total_edges += 1

        # Pick length across single and multi-bank programs (1..72 words -> up to 9 banks)
        length = rng.choice([1, 4, 8, 12, 16, 24, 33, 48, 72]) if prog_idx < 18 else rng.randint(2, 32)
        words = [gen_random_word(rng, pc, length) for pc in range(length)]
        binary = b''.join(w.to_bytes(4, 'little') for w in words)

        # Load via public pins across banks + byte-by-byte readback check
        for offset, byte in enumerate(binary):
            if offset % 32 == 0:
                await step_both(dut, ref, rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32, ctx=f'p{prog_idx}/wb{offset}')
                total_edges += 1
            await step_both(dut, ref, rst_n=1, ena=1, ui_in=0xC0 | (offset % 32), uio_in=byte, ctx=f'p{prog_idx}/w{offset}')
            total_edges += 1
        # Sampled readback across all banks
        for offset in range(0, len(binary), max(1, len(binary) // 16)):
            await step_both(dut, ref, rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32, ctx=f'p{prog_idx}/rb{offset}')
            await step_both(dut, ref, rst_n=1, ena=0, ui_in=0x80 | (offset % 32), uio_in=0, ctx=f'p{prog_idx}/r{offset}')
            total_edges += 2

        # Commit length + payloads TX0/TX1 + 2 idle flushes
        commit_len = rng.choice([0, 129]) if (prog_idx % 25 == 24) else length
        await step_both(dut, ref, rst_n=1, ena=1, ui_in=0xE0, uio_in=commit_len, ctx=f'p{prog_idx}/commit')
        await step_both(dut, ref, rst_n=1, ena=1, ui_in=0xE1, uio_in=rng.randrange(256), ctx=f'p{prog_idx}/tx0')
        await step_both(dut, ref, rst_n=1, ena=1, ui_in=0xE4, uio_in=rng.randrange(256), ctx=f'p{prog_idx}/tx1')
        await step_both(dut, ref, rst_n=1, ena=0, ui_in=0x00, uio_in=rng.randrange(256), ctx=f'p{prog_idx}/flush0')
        await step_both(dut, ref, rst_n=1, ena=0, ui_in=0x00, uio_in=rng.randrange(256), ctx=f'p{prog_idx}/flush1')
        total_edges += 5

        # Execute 100 runtime edges with random ena freezes, uio_in stimulus, warm rearm, and comb reg checks
        for step in range(100):
            if step == 60 and (prog_idx % 5 == 0):
                # Warm rearm: toggle load_mode=1 to update TX0 without reloading SRAM!
                out = await step_both(dut, ref, rst_n=1, ena=1, ui_in=0xE1, uio_in=rng.randrange(256),
                                      ctx=f'p{prog_idx}/warm_tx0')
                hasher.update(bytes(out))
                total_edges += 1
                continue
            if step == 85 and (prog_idx % 7 == 0):
                # Mid-flight synchronous reset
                out = await step_both(dut, ref, rst_n=0, ena=rng.randrange(2), ui_in=0x00, uio_in=rng.randrange(256),
                                      ctx=f'p{prog_idx}/mid_rst')
                hasher.update(bytes(out))
                total_edges += 1
                continue
            ena = 0 if rng.randrange(8) == 0 else 1
            uio_in = rng.randrange(256)
            out = await step_both(dut, ref, rst_n=1, ena=ena, ui_in=0x00, uio_in=uio_in,
                                  ctx=f'p{prog_idx}/run{step}', check_comb_regs=(step % 20 == 19))
            hasher.update(bytes(out))
            total_edges += 1

    # Also verify real protocol programs end-to-end (UART TX, SPI Mode 0/3, WS2812B, Manchester TX)
    real_programs = [
        ('programs/od128-sram-v1/uart_tx.asm', False, 400),
        ('programs/od128-sram-v1/spi_mode0_msb.asm', False, 450),
        ('programs/od128-sram-v1/spi_mode3_lsb.asm', False, 480),
        ('experiments/protocol_pack/ws2812b_tx.asm', False, 600),
        ('experiments/manchester/manchester_tx.asm', True, 550),
    ]
    real_edges = 0
    for rel, pad_fb, max_run in real_programs:
        img = assemble((ROOT / rel).read_text(encoding='utf-8'))
        plan = load_plan(img)
        initialise(dut)
        ref = Od128Chip()
        for idx, st in enumerate(plan['steps']):
            out = await step_both(dut, ref, rst_n=st['rst_n'], ena=st['ena'],
                                  ui_in=st['ui_in'], uio_in=st['uio_in'], ctx=f'{rel}/load{idx}')
            hasher.update(bytes(out))
            real_edges += 1
        pad_in = img['idle_inputs']
        for cyc in range(max_run):
            out = await step_both(dut, ref, rst_n=1, ena=1, ui_in=0x00, uio_in=pad_in,
                                  ctx=f'{rel}/run{cyc}', check_comb_regs=(cyc == max_run - 1))
            hasher.update(bytes(out))
            real_edges += 1
            if pad_fb:
                pad_in = (out[1] & out[2])

    OUT.mkdir(parents=True, exist_ok=True)
    summary = {
        'fuzzed_programs': num_programs,
        'fuzzed_edges': total_edges,
        'real_protocol_programs': len(real_programs),
        'real_protocol_edges': real_edges,
        'total_compared_edges': total_edges + real_edges,
        'mismatches': 0,
        'digest_sha256': hasher.hexdigest(),
    }
    (OUT / 'diff_summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
