# SPDX-License-Identifier: Apache-2.0
"""Public-pin qualification of Path 1 protocols (WS2812B, JTAG TAP, PS/2 RX) on v0.1.0."""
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
from experiments.protocol_pack.oracles import (
    JtagTapTarget,
    assess_jtag,
    assess_ps2,
    build_ps2_waveform,
    decode_ws2812b,
    odd_parity_bit,
)
from test import edge, initialise

PACK = ROOT / 'experiments/protocol_pack'
BUILT = Path(os.environ['PROTOCOL_PACK_BUILD'])
OUT = Path(os.environ['PROTOCOL_PACK_RECORDS'])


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


# ---------------------------------------------------------------------------
# 1. WS2812B pulse-width-encoded NZR suite (7 cases: 5 positive + 2 negative)
# ---------------------------------------------------------------------------
@cocotb.test()
async def ws2812b_public_suite(dut):
    cases = [
        ('ws2812b-a5-3c', (0xA5, 0x3C), None, True),
        ('ws2812b-00-00', (0x00, 0x00), None, True),
        ('ws2812b-ff-ff', (0xFF, 0xFF), None, True),
        ('ws2812b-55-aa', (0x55, 0xAA), None, True),
        ('ws2812b-81-01', (0x81, 0x01), None, True),
        ('ws2812b-short-t0h-fault', (0xA5, 0x3C),
         lambda s: s.replace('.const T0H_WAIT 18', '.const T0H_WAIT 6'), False),
        ('ws2812b-short-reset-fault', (0xA5, 0x3C),
         lambda s: s.replace('.const RESET_WAIT 2599', '.const RESET_WAIT 100'), False),
    ]
    for name, (tx0, tx1), mutate, expect_ok in cases:
        prog = load_assembled('ws2812b_tx', mutate=mutate)
        loader_steps = await public_load(dut, prog, payloads={'TX0': tx0, 'TX1': tx1}, idle_inputs=0)
        halt_edge = prog['schedule']['halt_edge']
        rows = []
        dut.ui_in.value = 0x00
        dut.uio_in.value = 0x00
        for n in range(1, halt_edge + 5):
            await edge(dut, rst_n=1, ena=1)
            rows.append({'edge': n, 'out': int(dut.uio_out.value), 'oe': int(dut.uio_oe.value),
                         'status': int(dut.uo_out.value)})
        res = decode_ws2812b(rows, (tx0, tx1))
        record_case(name, 'ws2812b', prog, expect_ok, res, rows, loader_steps,
                    payloads=[tx0, tx1], decoded_bytes=res['decoded_bytes'],
                    reset_low_clocks=res['reset_low_clocks'])


# ---------------------------------------------------------------------------
# 2. IEEE 1149.1 JTAG TAP suite (5 cases: 4 positive + 1 negative)
# ---------------------------------------------------------------------------
@cocotb.test()
async def jtag_tap_public_suite(dut):
    # Persistent TAP target across sequential IDCODE -> SCRATCH write -> SCRATCH readback!
    live_target = JtagTapTarget(idcode=0x5A, scratch=0xC3)
    def _mutate_jtag_missing_exit(src: str) -> str:
        old = (
            '    DRIVE tx=0 rx=1 order=lsb mask=CTRL_MASK value=PIN_TMS payload=TX1\n'
            '    WAIT cycles=HALF-2\n'
            '    SET mask=CTRL_MASK value=PIN_TMS|PIN_TCK oe=CTRL_MASK'
        )
        new = (
            '    DRIVE tx=0 rx=1 order=lsb mask=CTRL_MASK value=0x00 payload=TX1\n'
            '    WAIT cycles=HALF-2\n'
            '    SET mask=CTRL_MASK value=PIN_TCK oe=CTRL_MASK'
        )
        assert src.count(old) == 1
        return src.replace(old, new)

    cases = [
        ('jtag-idcode-read', 0x01, 0x00, 0x5A, live_target, None, True, None),
        ('jtag-scratch-write', 0x02, 0x9E, 0xC3, live_target, None, True, None),
        ('jtag-scratch-readback', 0x02, 0x47, 0x9E, live_target, None, True, None),
        ('jtag-bypass-zero', 0xFF, 0xA5, 0x00, live_target, None, True, None),
        ('jtag-tms-setup-fault', 0x01, 0x00, 0x5A, JtagTapTarget(idcode=0x5A, scratch=0xC3),
         lambda s: s.replace('DRIVE tx=0 rx=1 order=lsb mask=CTRL_MASK value=PIN_TMS payload=TX1',
                             'DRIVE tx=0 rx=1 order=lsb mask=CTRL_MASK value=0x00 payload=TX1'),
         False, 'tdi_tms_changed_on_rising_tck'),
        ('jtag-missing-exit-fault', 0x01, 0x00, 0x5A, JtagTapTarget(idcode=0x5A, scratch=0xC3),
         _mutate_jtag_missing_exit, False, 'missing_tap_transition'),
    ]
    for name, ir_val, dr_tx, expected_rx, target, mutate, expect_ok, expected_err in cases:
        prog = load_assembled('jtag_tap_scan', mutate=mutate)
        loader_steps = await public_load(dut, prog, payloads={'TX0': ir_val, 'TX1': dr_tx}, idle_inputs=0)
        halt_edge = prog['schedule']['halt_edge']
        rows = []
        dut.ui_in.value = 0x00
        tdo = 0
        for n in range(1, halt_edge + 5):
            dut.uio_in.value = (tdo << 1)
            await edge(dut, rst_n=1, ena=1)
            out_v = int(dut.uio_out.value)
            oe_v = int(dut.uio_oe.value)
            st_v = int(dut.uo_out.value)
            # Only driven lines carry controller levels to the external TAP target
            tdi = (out_v & 1) if (oe_v & 1) else 0
            tck = ((out_v >> 2) & 1) if (oe_v & 4) else 0
            tms = ((out_v >> 3) & 1) if (oe_v & 8) else 0
            tdo = target.step(n, tck, tms, tdi)
            rows.append({'edge': n, 'out': out_v, 'oe': oe_v, 'tdo': tdo, 'status': st_v})
        rx_byte, rx_valid = await read_runtime_rx(dut)
        res = assess_jtag(rows, target, expected_ir=ir_val, expected_dr_in=dr_tx,
                          expected_dr_out=expected_rx, rx_byte=rx_byte, rx_valid=rx_valid)
        if expected_err is not None:
            assert any(e['kind'] == expected_err for e in res['errors']), (name, res['errors'])
        # Clear per-transaction logs on the persistent target for the next transaction
        target.states_visited.clear()
        target.ir_updates.clear()
        target.dr_updates.clear()
        target.setup_errors.clear()
        record_case(name, 'jtag', prog, expect_ok, res, rows, loader_steps,
                    ir=ir_val, dr_tx=dr_tx, rx_byte=rx_byte, rx_valid=rx_valid,
                    final_tap_state=res['final_tap_state'])


# ---------------------------------------------------------------------------
# 3. PS/2 externally-clocked open-drain RX suite (11 cases: 6 positive + 5 negative)
# ---------------------------------------------------------------------------
@cocotb.test()
async def ps2_rx_public_suite(dut):
    prog = load_assembled('ps2_rx')
    # Real-time 12.5 kHz (half_clocks=2000 = 40 us at 50 MHz) tested on two scancodes
    # covering both parity polarities (0x1C -> parity 0, 0xF0 -> parity 1); faster
    # half_clocks=80 covers the remaining bit patterns & faults cleanly.
    cases = [
        ('ps2-12k5-scancode-1c', 0x1C, {'half_clocks': 2000, 'setup_clocks': 300, 'idle_lead': 80}, True, True),
        ('ps2-12k5-scancode-f0', 0xF0, {'half_clocks': 2000, 'setup_clocks': 300, 'idle_lead': 80}, True, True),
        ('ps2-scancode-00', 0x00, {'half_clocks': 80, 'setup_clocks': 20, 'idle_lead': 40}, True, True),
        ('ps2-scancode-ff', 0xFF, {'half_clocks': 80, 'setup_clocks': 20, 'idle_lead': 40}, True, True),
        ('ps2-scancode-5a', 0x5A, {'half_clocks': 80, 'setup_clocks': 20, 'idle_lead': 40}, True, True),
        ('ps2-scancode-29', 0x29, {'half_clocks': 80, 'setup_clocks': 20, 'idle_lead': 40}, True, True),
        # Deliberate negative controls:
        ('ps2-bad-parity', 0x1C, {'half_clocks': 80, 'setup_clocks': 20, 'idle_lead': 40,
                                  'parity': odd_parity_bit(0x1C) ^ 1}, True, False),
        ('ps2-bad-start', 0x1C, {'half_clocks': 80, 'setup_clocks': 20, 'idle_lead': 40,
                                 'start': 1}, False, False),
        ('ps2-bad-stop', 0xF0, {'half_clocks': 80, 'setup_clocks': 20, 'idle_lead': 40,
                                'stop': 0}, False, False),
        ('ps2-clock-stall', 0x5A, {'half_clocks': 80, 'setup_clocks': 20, 'idle_lead': 40,
                                   'stall_after_bits': 5}, False, False),
    ]
    for name, scancode, wf_opts, expect_chip_ok, expect_host_valid in cases:
        loader_steps = await public_load(dut, prog, idle_inputs=0x03)
        wf = build_ps2_waveform(scancode, **wf_opts)
        max_edges = len(wf) + (4200 if wf_opts.get('stall_after_bits') else 200)
        rows = []
        dut.ui_in.value = 0x00
        halted_seen = 0
        for n in range(1, max_edges + 1):
            clk_v, data_v = wf[n - 1] if n <= len(wf) else (1, 1)
            dut.uio_in.value = (clk_v & 1) | ((data_v & 1) << 1)
            await edge(dut, rst_n=1, ena=1)
            out_v = int(dut.uio_out.value)
            oe_v = int(dut.uio_oe.value)
            st_v = int(dut.uo_out.value)
            rows.append({'edge': n, 'in': (clk_v & 1) | ((data_v & 1) << 1),
                         'out': out_v, 'oe': oe_v, 'status': st_v})
            if (st_v >> 5) == 0b101:
                halted_seen += 1
                if halted_seen >= 4:
                    break
        rx_byte, rx_valid = await read_runtime_rx(dut)
        res = assess_ps2(rows, expected_byte=scancode, expect_chip_ok=expect_chip_ok,
                         expect_host_valid=expect_host_valid, rx_byte=rx_byte, rx_valid=rx_valid)
        record_case(name, 'ps2', prog, True, res, rows, loader_steps,
                    scancode=scancode, expect_chip_ok=expect_chip_ok,
                    expect_host_valid=expect_host_valid, host_valid=res['host_valid'],
                    parity_pin=res['parity_pin'], rx_byte=rx_byte, rx_valid=rx_valid)

    # 11th PS/2 case: loader corrupt-byte readback rejection before commit
    try:
        await public_load(dut, prog, idle_inputs=0x03, corrupt_byte_index=12)
    except LoadMismatch as err:
        dut.ui_in.value = 0x00
        await Timer(1, unit='ps')
        assert not (int(dut.uo_out.value) & 0x20), 'corrupt image must not become ready'
        record_case('ps2-loader-corrupt-readback', 'ps2', prog, False,
                    {'accepted': False, 'errors': [{'kind': 'readback_mismatch', 'step': err.steps}]},
                    [], err.steps, rejected_before_commit=True)
    else:
        raise AssertionError('corrupt PS/2 program byte was not rejected during readback')
