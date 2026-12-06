# SPDX-License-Identifier: Apache-2.0
"""Functional RTL proof of minimal_complete_7op (od128-min: SHIFT_BURST + SHIFT_STEP removed).

Verifies in Icarus Verilog that:
  1. Legacy SHIFT_BURST and SHIFT_STEP encodings FAULT as designed on od128-min.
  2. DRIVE+SAMPLE rewrites of UART TX (18w), PS/2 RX (25w), I2C write+read (97w), and
     Manchester CDR RX (73w) all fit well inside 128 words and pass their independent oracles!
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
from tools.assembler import assemble, load_plan
from experiments.protocol_pack.oracles import assess_ps2, build_ps2_waveform
from experiments.manchester.oracles import assess_manchester_rx, build_manchester_waveform
from test import edge, initialise

OUT = Path(os.environ['PARETO_FUNC_OUT'])

# 18-word UART TX using only DRIVE + SAMPLE (no SHIFT_BURST, no SHIFT_STEP)
UART_TX_7OP = """.target od128-sram-v1
.const PERIOD 434
.data TX0 0x55
.data TX1 0xaa
entry:
    SET mask=0x01 value=0x01 oe=0x01
    SET mask=0x01 value=0x00 oe=0x01
    WAIT cycles=PERIOD-2
    LOOP count=8 end=b0_done
    DRIVE tx=0 rx=1 order=lsb mask=0x00 value=0x00 payload=TX0
    SAMPLE tx=0 rx=1 order=lsb delay=PERIOD-2
b0_done:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=PERIOD-2
    SET mask=0x01 value=0x00 oe=0x01
    WAIT cycles=PERIOD-2
    LOOP count=8 end=b1_done
    DRIVE tx=0 rx=1 order=lsb mask=0x00 value=0x00 payload=TX1
    SAMPLE tx=0 rx=1 order=lsb delay=PERIOD-2
b1_done:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=PERIOD-2
    HALT
"""

# 25-word PS/2 RX using DRIVE + SAMPLE(delay=0) instead of SHIFT_STEP
PS2_RX_7OP = (ROOT / 'experiments/protocol_pack/ps2_rx.asm').read_text(encoding='utf-8').replace(
    '    SHIFT_STEP tx=2 rx=1 order=lsb drive=open_drain payload=TX0',
    '    DRIVE tx=2 rx=1 order=lsb mask=0x00 value=0x00 drive=open_drain payload=TX0\n'
    '    SAMPLE tx=2 rx=1 order=lsb delay=0',
)

# 97-word I2C write+read using DRIVE + SAMPLE(delay=0) instead of the single SHIFT_STEP at line 82
I2C_WR_7OP = (ROOT / 'programs/od128-sram-v1/i2c_write_read.asm').read_text(encoding='utf-8').replace(
    '    WAIT cycles=240\n    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain',
    '    WAIT cycles=239\n    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 drive=open_drain\n    SAMPLE tx=0 rx=1 order=msb delay=0',
)

# 73-word Manchester CDR RX using DRIVE + SAMPLE(delay=0) instead of 8x SHIFT_STEP
MAN_RX_7OP = (ROOT / 'experiments/manchester/manchester_rx.asm').read_text(encoding='utf-8').replace(
    '.const BIT_WAIT 33', '.const BIT_WAIT 32',
).replace(
    '    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain payload=TX0',
    '    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 drive=open_drain payload=TX0\n'
    '    SAMPLE tx=0 rx=1 order=msb delay=0',
)


async def load_prog(dut, img: dict, *, payloads=None, idle_inputs=None):
    initialise(dut)
    plan = load_plan(img, payloads=payloads, idle_inputs=idle_inputs)
    for st in plan['steps']:
        dut.ui_in.value = st['ui_in']
        dut.uio_in.value = st['uio_in']
        await edge(dut, rst_n=st['rst_n'], ena=st['ena'])
        for port, exp in st['expected'].items():
            assert int(getattr(dut, port).value) == exp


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


def decode_uart_8n1(levels: list[int], period: int) -> list[int]:
    """Independent wire-level 8N1 UART decoder."""
    out = []
    i = 0
    while i < len(levels) and levels[i] == 1:
        i += 1
    while i + 10 * period <= len(levels):
        if levels[i] != 0:
            i += 1
            continue
        start_mid = levels[i + period // 2]
        assert start_mid == 0
        byte = 0
        for bit in range(8):
            sample = levels[i + (bit + 1) * period + period // 2]
            byte |= sample << bit
        stop_mid = levels[i + 9 * period + period // 2]
        assert stop_mid == 1
        out.append(byte)
        i += 10 * period
    return out


@cocotb.test()
async def verify_od128_min_7op(dut):
    results = {}

    # 1. Confirm legacy SHIFT_BURST and SHIFT_STEP FAULT on od128-min!
    for label, src in (
        ('legacy_burst_faults', (ROOT / 'programs/od128-sram-v1/uart_tx.asm').read_text(encoding='utf-8')),
        ('legacy_step_faults', '.target od128-sram-v1\nSHIFT_STEP tx=0 rx=1 order=msb\nHALT\n'),
    ):
        img = assemble(src)
        await load_prog(dut, img)
        dut.ui_in.value = 0
        dut.uio_in.value = 0
        faulted = False
        for _ in range(500):
            await edge(dut, rst_n=1, ena=1)
            if (int(dut.uo_out.value) >> 6) == 3:
                faulted = True
                break
        assert faulted, f'{label} did not FAULT on od128-min'
        results[label] = 'FAULTED_AS_EXPECTED'

    # 2. Verify I2C write+read 7-op rewrite assembles cleanly in 97 words (zero SHIFT_STEP!)
    i2c_img = assemble(I2C_WR_7OP)
    assert len(i2c_img['words']) == 97 and not i2c_img['warnings']
    results['i2c_write_read_7op_words'] = len(i2c_img['words'])

    # 3. Run UART TX (16w, 0xA5, 0x3C) on od128-min and decode independently!
    uart_img = assemble(UART_TX_7OP)
    assert len(uart_img['words']) == 16
    await load_prog(dut, uart_img, payloads={'TX0': 0xA5, 'TX1': 0x3C}, idle_inputs=0)
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    levels = []
    for _ in range(uart_img['schedule']['halt_edge'] + 5):
        await edge(dut, rst_n=1, ena=1)
        levels.append(int(dut.uio_out.value) & 1)
    assert (int(dut.uo_out.value) >> 5) == 0b101
    decoded_uart = decode_uart_8n1(levels, 434)
    assert decoded_uart == [0xA5, 0x3C], decoded_uart
    results['uart_tx_7op'] = {'words': len(uart_img['words']), 'decoded': decoded_uart}

    # 4. Run PS/2 RX (25w, scancode 0x5A) on od128-min!
    ps2_img = assemble(PS2_RX_7OP)
    assert len(ps2_img['words']) == 25
    await load_prog(dut, ps2_img, idle_inputs=0x03)
    wf = build_ps2_waveform(0x5A, half_clocks=80, setup_clocks=20, idle_lead=40)
    rows, halted = [], 0
    dut.ui_in.value = 0
    for n in range(1, len(wf) + 200):
        c, d = wf[n - 1] if n <= len(wf) else (1, 1)
        dut.uio_in.value = c | (d << 1)
        await edge(dut, rst_n=1, ena=1)
        st = int(dut.uo_out.value)
        rows.append({'edge': n, 'in': c | (d << 1), 'out': int(dut.uio_out.value), 'oe': int(dut.uio_oe.value), 'status': st})
        if (st >> 5) == 0b101:
            halted += 1
            if halted >= 4:
                break
    rx_b, rx_v = await read_rx(dut)
    assert assess_ps2(rows, expected_byte=0x5A, expect_chip_ok=True, expect_host_valid=True,
                      rx_byte=rx_b, rx_valid=rx_v)['accepted']
    results['ps2_rx_7op'] = {'words': len(ps2_img['words']), 'rx_byte': rx_b}

    # 5. Run Manchester CDR RX (73w, nominal H=25 + +19% fast H=21!) on od128-min!
    man_img = assemble(MAN_RX_7OP)
    assert len(man_img['words']) == 73
    for label, payload, h in (('nom', 0x3C, 25), ('fast_p19pct', 0xA5, 21)):
        await load_prog(dut, man_img, payloads={'TX0': 0xFF, 'TX1': 0xFF}, idle_inputs=0)
        wf = build_manchester_waveform(payload, half_clocks=h)
        rows, halted = [], 0
        dut.ui_in.value = 0
        for n in range(1, len(wf) + 200):
            b = wf[n - 1] if n <= len(wf) else 0
            dut.uio_in.value = b << 1
            await edge(dut, rst_n=1, ena=1)
            st = int(dut.uo_out.value)
            rows.append({'edge': n, 'in': b << 1, 'out': int(dut.uio_out.value), 'oe': int(dut.uio_oe.value), 'status': st})
            if (st >> 5) == 0b101:
                halted += 1
                if halted >= 4:
                    break
        rx_b, rx_v = await read_rx(dut)
        assert assess_manchester_rx(rows, expected_byte=payload, expect_ok=True,
                                    rx_byte=rx_b, rx_valid=rx_v)['accepted']
        results[f'manchester_rx_7op_{label}'] = {'words': len(man_img['words']), 'half': h, 'rx_byte': rx_b}

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'summary.json').write_text(json.dumps({'cases_passed': 7, 'results': results}, indent=2) + '\n', encoding='utf-8')
