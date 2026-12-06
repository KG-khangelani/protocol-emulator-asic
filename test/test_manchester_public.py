# SPDX-License-Identifier: Apache-2.0
"""Public-pin qualification of self-clocking Manchester TX, CDR RX, and TX->RX loopback on v0.1.0."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import sys

import cocotb
from cocotb.triggers import Timer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assembler import assemble, load_plan, program_bytes
from experiments.manchester.oracles import (
    NOMINAL_HALF,
    assess_manchester_rx,
    build_manchester_waveform,
    decode_manchester_tx,
)
from test import edge, initialise

PACK = ROOT / 'experiments/manchester'
BUILT = Path(os.environ['MANCHESTER_BUILD'])
OUT = Path(os.environ['MANCHESTER_RECORDS'])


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


async def read_runtime_rx(dut) -> tuple[int, int]:
    """Read completed RX byte (0x62) and raw_valid (0x63) combinationally via uo_out."""
    dut.ui_in.value = 0x62
    await Timer(1, unit='ps')
    rx_byte = int(dut.uo_out.value)
    dut.ui_in.value = 0x63
    await Timer(1, unit='ps')
    rx_valid = int(dut.uo_out.value) & 1
    dut.ui_in.value = 0x00
    await Timer(1, unit='ps')
    return rx_byte, rx_valid


def record_case(name: str, suite: str, program: dict, expected_accepted: bool,
                assessment: dict, rows: list[dict], loader_steps: int, **extra) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    trace_raw = (json.dumps({'rows': rows}, sort_keys=True, separators=(',', ':')) + '\n').encode()
    trace_sha = hashlib.sha256(trace_raw).hexdigest()
    gz_path = OUT / f'{name}.json.gz'
    assert not gz_path.exists(), f'duplicate case record: {name}'
    gz_path.write_bytes(gzip.compress(trace_raw, mtime=0))
    summary = {
        'name': name,
        'suite': suite,
        'expected_acceptance': expected_accepted,
        'accepted': bool(assessment['accepted']),
        'errors': assessment.get('errors', []),
        'binary_sha256': program['binary_sha256'],
        'loader_steps': loader_steps,
        'runtime_edges': len(rows),
        'trace_sha256': trace_sha,
        **extra,
    }
    with (OUT / 'records.jsonl').open('a', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(summary, sort_keys=True) + '\n')
    assert summary['accepted'] == expected_accepted, (name, assessment)
    return summary


async def run_tx_capture(dut, prog: dict, tx0: int, *,
                         override_pad_window: tuple[int, int] | None = None) -> tuple[list[dict], int, int]:
    """Load and execute manchester_tx with bidirectional pad feedback (uio_in[0] = uio_out[0] while oe[0]=1)."""
    loader_steps = await public_load(dut, prog, payloads={'TX0': tx0, 'TX1': 0x00}, idle_inputs=0)
    rows: list[dict] = []
    dut.ui_in.value = 0x00
    pad_in = 0
    halted_seen = 0
    first_halt_edge = None
    for n in range(1, 700):
        dut.uio_in.value = pad_in
        await edge(dut, rst_n=1, ena=1)
        out_v = int(dut.uio_out.value)
        oe_v = int(dut.uio_oe.value)
        st_v = int(dut.uo_out.value)
        rows.append({'edge': n, 'in': pad_in, 'out': out_v, 'oe': oe_v, 'status': st_v})
        # Standard bidirectional CMOS pad: input buffer senses driven output when oe[0]==1.
        pad_bit = (out_v & 1) if (oe_v & 1) else 0
        if override_pad_window is not None and override_pad_window[0] <= n <= override_pad_window[1]:
            # Adversarial external bus contention opposing the driven pin!
            pad_bit ^= 1
        pad_in = pad_bit
        if (st_v >> 5) == 0b101:
            if first_halt_edge is None:
                first_halt_edge = n
            halted_seen += 1
            if halted_seen >= 4:
                break
    return rows, loader_steps, first_halt_edge


async def run_rx_capture(dut, prog: dict, wire_seq: list[int], *, max_tail: int = 300) -> tuple[list[dict], int, int, int]:
    """Load and execute manchester_rx on a single-wire level stream fed into uio_in[1]."""
    loader_steps = await public_load(dut, prog, payloads={'TX0': 0xFF, 'TX1': 0xFF}, idle_inputs=0)
    rows: list[dict] = []
    dut.ui_in.value = 0x00
    halted_seen = 0
    for n in range(1, len(wire_seq) + max_tail + 1):
        bit = wire_seq[n - 1] if n <= len(wire_seq) else 0
        raw_in = (bit & 1) << 1
        dut.uio_in.value = raw_in
        await edge(dut, rst_n=1, ena=1)
        out_v = int(dut.uio_out.value)
        oe_v = int(dut.uio_oe.value)
        st_v = int(dut.uo_out.value)
        rows.append({'edge': n, 'in': raw_in, 'out': out_v, 'oe': oe_v, 'status': st_v})
        if (st_v >> 5) == 0b101:
            halted_seen += 1
            if halted_seen >= 4:
                break
    rx_byte, rx_valid = await read_runtime_rx(dut)
    return rows, loader_steps, rx_byte, rx_valid


# ---------------------------------------------------------------------------
# 1. Self-clocking Manchester TX suite (8 cases: 5 positive + 3 negative)
# ---------------------------------------------------------------------------
@cocotb.test()
async def manchester_tx_public_suite(dut):
    tx_prog = load_assembled('manchester_tx')
    # 5 arbitrary payloads spanning all transition-density & run-length extremes
    for name, payload in (
        ('manchester-tx-a5', 0xA5),
        ('manchester-tx-5a', 0x5A),
        ('manchester-tx-00', 0x00),
        ('manchester-tx-ff', 0xFF),
        ('manchester-tx-81', 0x81),
    ):
        rows, loader_steps, halt_edge = await run_tx_capture(dut, tx_prog, payload)
        # Constant-time execution check: every payload must halt on the exact same edge (539).
        assert halt_edge == 539, (name, halt_edge)
        res = decode_manchester_tx(rows, payload)
        record_case(name, 'manchester_tx', tx_prog, True, res, rows, loader_steps,
                    tx0=payload, decoded_byte=res['decoded_byte'], halt_edge=halt_edge,
                    sync_widths=res['sync_widths'], half_bit_widths=res['half_bit_widths'])

    # Negative control 1: external bus contention overriding uio_in[0] during bit 5 self-read
    rows, loader_steps, halt_edge = await run_tx_capture(dut, tx_prog, 0xA5, override_pad_window=(212, 260))
    res = decode_manchester_tx(rows, 0xA5)
    assert any(e['kind'] == 'manchester_coding_violation' for e in res['errors']), res
    record_case('manchester-tx-contention-fault', 'manchester_tx', tx_prog, False, res, rows,
                loader_steps, tx0=0xA5, fault='external_pad_contention')

    # Negative control 2: mutated WAIT introduces asymmetric half-bit skew on bit 7
    skew_prog = load_assembled(
        'manchester_tx',
        mutate=lambda s: s.replace('    WAIT cycles=H-4\n    WAIT_PIN pin=0',
                                   '    WAIT cycles=H-6\n    WAIT_PIN pin=0', 1),
    )
    rows, loader_steps, halt_edge = await run_tx_capture(dut, skew_prog, 0xA5)
    res = decode_manchester_tx(rows, 0xA5)
    assert any(e['kind'] == 'non_uniform_first_half' for e in res['errors']), res
    record_case('manchester-tx-asymmetric-skew-fault', 'manchester_tx', skew_prog, False, res, rows,
                loader_steps, tx0=0xA5, fault='asymmetric_half_bit_skew')

    # Negative control 3: corrupt program byte caught during public readback before commit
    try:
        await public_load(dut, tx_prog, payloads={'TX0': 0xA5, 'TX1': 0x00}, idle_inputs=0, corrupt_byte_index=40)
    except LoadMismatch as err:
        dut.ui_in.value = 0x00
        await Timer(1, unit='ps')
        assert not (int(dut.uo_out.value) & 0x20), 'corrupt TX image must not become ready'
        record_case('manchester-tx-loader-corrupt-readback', 'manchester_tx', tx_prog, False,
                    {'accepted': False, 'errors': [{'kind': 'readback_mismatch', 'step': err.steps}]},
                    [], err.steps, rejected_before_commit=True)
    else:
        raise AssertionError('corrupt Manchester TX byte was not rejected during readback')


# ---------------------------------------------------------------------------
# 2. Single-wire per-bit CDR Manchester RX suite (12 cases: 7 positive + 5 negative)
# ---------------------------------------------------------------------------
@cocotb.test()
async def manchester_rx_cdr_public_suite(dut):
    rx_prog = load_assembled('manchester_rx')
    cases = [
        # 5 nominal 1.000 Mbit/s (H=25 clocks) payloads
        ('manchester-rx-nom-a5', 0xA5, {'half_clocks': NOMINAL_HALF}, True),
        ('manchester-rx-nom-5a', 0x5A, {'half_clocks': NOMINAL_HALF}, True),
        ('manchester-rx-nom-00', 0x00, {'half_clocks': NOMINAL_HALF}, True),
        ('manchester-rx-nom-ff', 0xFF, {'half_clocks': NOMINAL_HALF}, True),
        ('manchester-rx-nom-3c', 0x3C, {'half_clocks': NOMINAL_HALF}, True),
        # 2 extreme clock-drift CDR proofs (+19.0% fast H=21 -> 1.190 Mbit/s, -13.8% slow H=29 -> 0.862 Mbit/s)
        ('manchester-rx-cdr-fast-p19pct', 0xA5, {'half_clocks': 21}, True),
        ('manchester-rx-cdr-slow-m14pct', 0x5A, {'half_clocks': 29}, True),
        # 4 negative wire controls: mid-frame coding violation, final-bit coding violation, missing SFD, excessive slow drift
        ('manchester-rx-coding-violation-bit3', 0xA5, {'half_clocks': NOMINAL_HALF, 'violate_bit': 3}, False),
        ('manchester-rx-coding-violation-bit7', 0x3C, {'half_clocks': NOMINAL_HALF, 'violate_bit': 7}, False),
        ('manchester-rx-missing-sfd', 0xA5, {'half_clocks': NOMINAL_HALF, 'omit_sfd': True}, False),
        ('manchester-rx-excessive-slow-drift', 0xA5, {'half_clocks': 36}, False),
    ]
    for name, payload, opts, expect_ok in cases:
        wf = build_manchester_waveform(payload, **opts)
        rows, loader_steps, rx_byte, rx_valid = await run_rx_capture(dut, rx_prog, wf)
        res = assess_manchester_rx(rows, expected_byte=payload, expect_ok=expect_ok,
                                   rx_byte=rx_byte, rx_valid=rx_valid)
        if name == 'manchester-rx-coding-violation-bit7':
            # Explicitly prove raw rx_valid=1 is NOT sufficient: FRAME_ERR must reject!
            assert rx_valid == 1 and res['frame_err'] and not res['host_accepted'], res
        record_case(name, 'manchester_rx', rx_prog, True, res, rows, loader_steps,
                    expected_byte=payload, half_clocks=opts['half_clocks'], expect_ok=expect_ok,
                    frame_ok=res['frame_ok'], frame_err=res['frame_err'],
                    rx_byte=rx_byte, rx_valid=rx_valid, host_accepted=res['host_accepted'])

    # 12th RX case: loader corrupt-byte readback rejection before commit
    try:
        await public_load(dut, rx_prog, payloads={'TX0': 0xFF, 'TX1': 0xFF}, idle_inputs=0, corrupt_byte_index=24)
    except LoadMismatch as err:
        dut.ui_in.value = 0x00
        await Timer(1, unit='ps')
        assert not (int(dut.uo_out.value) & 0x20), 'corrupt RX image must not become ready'
        record_case('manchester-rx-loader-corrupt-readback', 'manchester_rx', rx_prog, False,
                    {'accepted': False, 'errors': [{'kind': 'readback_mismatch', 'step': err.steps}]},
                    [], err.steps, rejected_before_commit=True)
    else:
        raise AssertionError('corrupt Manchester RX byte was not rejected during readback')


# ---------------------------------------------------------------------------
# 3. End-to-end chip-to-chip self-loopback suite (4 cases: TX output -> RX input)
# ---------------------------------------------------------------------------
@cocotb.test()
async def manchester_loopback_public_suite(dut):
    tx_prog = load_assembled('manchester_tx')
    rx_prog = load_assembled('manchester_rx')
    for payload in (0x00, 0xFF, 0xA5, 0x3C):
        tx_rows, tx_steps, halt_edge = await run_tx_capture(dut, tx_prog, payload)
        tx_res = decode_manchester_tx(tx_rows, payload)
        assert tx_res['accepted'] and halt_edge == 539, (hex(payload), tx_res)
        # Feed the exact raw single-wire waveform emitted by TX directly into RX (no clock wire!).
        wire_from_tx = [0] * 16 + tx_res['wire_levels'] + [0] * 24
        rx_rows, rx_steps, rx_byte, rx_valid = await run_rx_capture(dut, rx_prog, wire_from_tx)
        rx_res = assess_manchester_rx(rx_rows, expected_byte=payload, expect_ok=True,
                                      rx_byte=rx_byte, rx_valid=rx_valid)
        combined = {
            'accepted': tx_res['accepted'] and rx_res['accepted'],
            'errors': tx_res['errors'] + rx_res['errors'],
        }
        record_case(f'manchester-loopback-{payload:02x}', 'manchester_loopback', rx_prog, True,
                    combined, rx_rows, tx_steps + rx_steps,
                    tx0=payload, tx_halt_edge=halt_edge, rx_byte=rx_byte, rx_valid=rx_valid,
                    frame_ok=rx_res['frame_ok'], frame_err=rx_res['frame_err'])
