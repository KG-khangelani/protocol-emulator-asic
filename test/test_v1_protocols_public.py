# SPDX-License-Identifier: Apache-2.0
"""E0082 Public-pin qualification of Philips I2S Stereo Digital Audio & ANSI E1.11 DMX512-A
on unchanged frozen v0.1.0 RTL and submitted CMOS5L gate-level netlist."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import sys

import cocotb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assembler import assemble, load_plan, program_bytes  # noqa: E402
from experiments.v1_protocols.oracles import decode_dmx512, decode_i2s_stereo  # noqa: E402
from test import edge, initialise  # noqa: E402

PACK = ROOT / 'experiments/v1_protocols'
BUILT = Path(os.environ['V1_PROTOCOLS_BUILD'])
OUT = Path(os.environ['V1_PROTOCOLS_RECORDS'])


class LoadMismatch(ValueError):
    def __init__(self, message: str, steps: int):
        super().__init__(message)
        self.steps = steps


def load_assembled(name: str, mutate=None) -> dict:
    src = (PACK / f'{name}.asm').read_text(encoding='utf-8')
    if mutate is None:
        img = json.loads((BUILT / name / 'program.json').read_bytes())
        assert img == assemble(src)
        assert program_bytes(img) == (BUILT / name / 'program.bin').read_bytes()
        return img
    return assemble(mutate(src))


async def public_load(dut, program: dict, *, payloads: dict | None = None,
                      idle_inputs: int | None = None, corrupt_byte_index: int | None = None) -> int:
    assert not hasattr(dut, 'engine_instruction'), 'must exercise public top-level pins only'
    initialise(dut)
    plan = load_plan(program, payloads=payloads, idle_inputs=idle_inputs)
    write_idx = 0
    for step_idx, step in enumerate(plan['steps']):
        raw = step['uio_in']
        if step['action'] == 'write_byte':
            if corrupt_byte_index is not None and write_idx == corrupt_byte_index:
                raw ^= 1
            write_idx += 1
        dut.ui_in.value = step['ui_in']
        dut.uio_in.value = raw
        await edge(dut, rst_n=step['rst_n'], ena=step['ena'])
        actual = {port: int(getattr(dut, port).value) for port in step['expected']}
        if actual != step['expected']:
            raise LoadMismatch(f'readback mismatch at step {step_idx}', step_idx + 1)
        if step['host_drives_uio'] and int(dut.uio_oe.value):
            raise LoadMismatch(f'bus contention at step {step_idx}', step_idx + 1)
    assert write_idx == len(program['words']) * 4
    return len(plan['steps'])


def record_case(name: str, protocol: str, program: dict, expected_accepted: bool,
                assessment: dict, rows: list[dict], loader_steps: int, **extra) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    trace_raw = (json.dumps({'rows': rows}, sort_keys=True, separators=(',', ':')) + '\n').encode()
    trace_sha = hashlib.sha256(trace_raw).hexdigest()
    gz_path = OUT / f'{name}.json.gz'
    assert not gz_path.exists(), f'duplicate case record: {name}'
    gz_path.write_bytes(gzip.compress(trace_raw, mtime=0))
    summary = {
        'name': name,
        'protocol': protocol,
        'expected_acceptance': expected_accepted,
        'accepted': bool(assessment.get('ok')),
        'words': len(program['words']),
        'program_sha256': program['binary_sha256'],
        'loader_steps': loader_steps,
        'edges': len(rows),
        'trace_sha256': trace_sha,
        'assessment': assessment,
        **extra,
    }
    with (OUT / 'records.jsonl').open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(summary, sort_keys=True) + '\n')
    assert summary['accepted'] == expected_accepted, f'{name}: expected {expected_accepted}, got {assessment}'
    return summary


async def run_tx_program(dut, program: dict, *, payloads: dict, idle_uio: int, max_edges: int,
                         corrupt_byte_index: int | None = None) -> tuple[list[dict], int, str | None]:
    try:
        steps = await public_load(dut, program, payloads=payloads, idle_inputs=idle_uio,
                                  corrupt_byte_index=corrupt_byte_index)
    except LoadMismatch as exc:
        return [], exc.steps, str(exc)
    rows: list[dict] = []
    dut.ui_in.value = 0x00
    dut.uio_in.value = idle_uio
    for _ in range(max_edges):
        await edge(dut, rst_n=1, ena=1)
        uo = int(dut.uo_out.value)
        rows.append({
            'uo_out': uo,
            'uio_out': int(dut.uio_out.value),
            'uio_oe': int(dut.uio_oe.value),
        })
        state = (uo >> 6) & 3
        if state in (2, 3):
            break
    return rows, steps, None


@cocotb.test()
async def i2s_stereo_public_suite(dut):
    """5 arbitrary (Left, Right) Philips I2S stereo audio pairs + 3 negative controls."""
    prog = load_assembled('i2s_stereo_tx')
    pairs = [
        ('i2s_a5_3c', 0xA5, 0x3C),
        ('i2s_00_ff', 0x00, 0xFF),
        ('i2s_ff_00', 0xFF, 0x00),
        ('i2s_81_7e', 0x81, 0x7E),
        ('i2s_5a_c3', 0x5A, 0xC3),
    ]
    for name, left, right in pairs:
        rows, steps, err = await run_tx_program(dut, prog, payloads={'TX0': left, 'TX1': right},
                                                idle_uio=0x00, max_edges=1100)
        assert err is None
        res = decode_i2s_stereo(rows)
        ok = res['ok'] and res['left_byte'] == left and res['right_byte'] == right and ((rows[-1]['uo_out'] >> 6) == 2)
        res['ok'] = ok
        record_case(name, 'i2s_stereo', prog, True, res, rows, steps, tx0=left, tx1=right)

    # Negative control 1: Missing Philips 1-BCLK delay slot (delay slot SD forced HIGH instead of 0)
    bad_delay = load_assembled('i2s_stereo_tx', mutate=lambda s: s.replace(
        'SET mask=0x0d value=0x00 oe=0x0d\n    WAIT cycles=HALF-2\n    SET mask=CTRL_MASK value=PIN_BCLK',
        'SET mask=0x0d value=0x01 oe=0x0d\n    WAIT cycles=HALF-2\n    SET mask=CTRL_MASK value=PIN_BCLK',
    ))
    rows, steps, err = await run_tx_program(dut, bad_delay, payloads={'TX0': 0xA5, 'TX1': 0x3C},
                                            idle_uio=0x00, max_edges=1100)
    assert err is None
    record_case('i2s_neg_bad_delay_slot', 'i2s_stereo', bad_delay, False, decode_i2s_stereo(rows), rows, steps)

    # Negative control 2: Broken BCLK symmetry (injected half-period jitter +4 clocks)
    bad_jitter = load_assembled('i2s_stereo_tx', mutate=lambda s: s.replace(
        'DRIVE tx=0 rx=1 order=msb mask=CTRL_MASK value=0x00 payload=TX0\n    WAIT cycles=HALF-2',
        'DRIVE tx=0 rx=1 order=msb mask=CTRL_MASK value=0x00 payload=TX0\n    WAIT cycles=HALF+2',
    ))
    rows, steps, err = await run_tx_program(dut, bad_jitter, payloads={'TX0': 0xA5, 'TX1': 0x3C},
                                            idle_uio=0x00, max_edges=1200)
    assert err is None
    record_case('i2s_neg_bclk_jitter', 'i2s_stereo', bad_jitter, False, decode_i2s_stereo(rows), rows, steps)

    # Negative control 3: Corrupted program load byte rejected by public readback
    rows, steps, err = await run_tx_program(dut, prog, payloads={'TX0': 0xA5, 'TX1': 0x3C},
                                            idle_uio=0x00, max_edges=1100, corrupt_byte_index=7)
    record_case('i2s_neg_corrupt_load', 'i2s_stereo', prog, False,
                {'ok': err is None, 'error': err}, rows, steps)


@cocotb.test()
async def dmx512_public_suite(dut):
    """5 arbitrary (Dimmer1, Dimmer2) ANSI E1.11 DMX512-A frames + 3 negative controls."""
    prog = load_assembled('dmx512_tx')
    pairs = [
        ('dmx_c8_40', 0xC8, 0x40),
        ('dmx_00_ff', 0x00, 0xFF),
        ('dmx_ff_00', 0xFF, 0x00),
        ('dmx_55_aa', 0x55, 0xAA),
        ('dmx_12_ed', 0x12, 0xED),
    ]
    for name, d1, d2 in pairs:
        rows, steps, err = await run_tx_program(dut, prog, payloads={'TX0': d1, 'TX1': d2},
                                                idle_uio=0x01, max_edges=13000)
        assert err is None
        res = decode_dmx512(rows)
        ok = res['ok'] and res['dimmer_slots'] == [d1, d2] and ((rows[-1]['uo_out'] >> 6) == 2)
        res['ok'] = ok
        record_case(name, 'dmx512', prog, True, res, rows, steps, tx0=d1, tx1=d2)

    # Negative control 1: Short BREAK (60 us < 92 us ANSI E1.11 minimum) rejected
    short_brk = load_assembled('dmx512_tx', mutate=lambda s: s.replace('.const BREAK_CLKS 4600', '.const BREAK_CLKS 3000'))
    rows, steps, err = await run_tx_program(dut, short_brk, payloads={'TX0': 0xC8, 'TX1': 0x40},
                                            idle_uio=0x01, max_edges=13000)
    assert err is None
    record_case('dmx_neg_short_break', 'dmx512', short_brk, False, decode_dmx512(rows), rows, steps)

    # Negative control 2: Truncated 8N1 stop bit (only 1 stop bit instead of required 8N2) rejected
    bad_stop = load_assembled('dmx512_tx', mutate=lambda s: s.replace('.const STOP2_CLKS 400', '.const STOP2_CLKS 200'))
    rows, steps, err = await run_tx_program(dut, bad_stop, payloads={'TX0': 0xC8, 'TX1': 0x40},
                                            idle_uio=0x01, max_edges=13000)
    assert err is None
    record_case('dmx_neg_8n1_stop', 'dmx512', bad_stop, False, decode_dmx512(rows), rows, steps)

    # Negative control 3: Corrupted load byte rejected by public readback
    rows, steps, err = await run_tx_program(dut, prog, payloads={'TX0': 0xC8, 'TX1': 0x40},
                                            idle_uio=0x01, max_edges=13000, corrupt_byte_index=5)
    record_case('dmx_neg_corrupt_load', 'dmx512', prog, False,
                {'ok': err is None, 'error': err}, rows, steps)
