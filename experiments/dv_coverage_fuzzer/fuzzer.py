# SPDX-License-Identifier: Apache-2.0
"""Deterministic, seeded Constrained-Random Adversarial Bus/Peer & Full-ISA Fuzzer.

Generates a reproducible public-pin stimulus corpus covering:
  1. Adversarial protocol peer stress on frozen v1.0.0 .asm programs:
     - I2C controller (short/medium/near-timeout stretches, timeout expiry, ACK/NACK)
     - SPI host (all 8 Mode 0..3 x MSB/LSB variants) & SPI target watchdog (CS aborts + stall)
     - UART TX & bounded RX (phase jitter + bad stop bit)
     - Manchester TX & per-bit CDR RX (fast/slow drift H=21..29 + coding violation)
     - Additional frozen v1.0.0 protocols: WS2812B, JTAG TAP, PS/2 RX (+ clk stall),
       I2S stereo audio, DMX512-A, and G8 optical witness trigger
  2. Targeted architectural boundary closure across all 5 src/*.v modules
  3. 240 seeded constrained-random full-ISA programs spanning all 9 opcodes,
     illegal/reserved encodings, all 16 SRAM banks, ena=0 stalls, warm rearms,
     and mid-flight resets.

Every clock edge is executed on tools/od128_sim.py, tracked in covergroups.py,
and optionally written to a compact 8-byte/edge binary trace for 1:1 edge-exact
Verilator --coverage replay.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import random
import struct
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.dv_coverage_fuzzer.covergroups import FunctionalCoverageTracker
from experiments.manchester.oracles import assess_manchester_rx, build_manchester_waveform, decode_manchester_tx
from experiments.protocol_pack.oracles import (
    JtagTapTarget,
    assess_jtag,
    assess_ps2,
    build_ps2_waveform,
    decode_ws2812b,
)
from tools.assembler import assemble, load_plan
from tools.od128_sim import FAULTED, HALTED, RUN, WAITING, Od128Chip

DEFAULT_SEED = 0x20261207
EDGE_STRUCT = struct.Struct('<BBBBBBBB')  # rst_n, ena, ui_in, uio_in, exp_uo, exp_uio, exp_oe, flags


def _spi_abort_is_clean(uio_oe: int, state: int) -> bool:
    """Require released MISO and a live engine state before recording abort coverage."""
    return (uio_oe & 0x08) == 0 and state in (RUN, WAITING)


class TraceRecorder:
    """Drives Od128Chip edge-by-edge, tracks functional covergroups, and emits binary traces."""

    def __init__(self, trace_path: Path | None = None) -> None:
        self.chip = Od128Chip()
        self.cov = FunctionalCoverageTracker()
        self.hasher = hashlib.sha256()
        self.total_edges = 0
        self._buf = bytearray()
        self._trace_path = trace_path
        self._fh = None
        if trace_path is not None:
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = trace_path.open('wb')

    def close(self) -> None:
        if self._fh is not None:
            if self._buf:
                self._fh.write(self._buf)
                self._buf.clear()
            self._fh.close()
            self._fh = None

    def flush(self) -> None:
        if self._fh is not None and self._buf:
            self._fh.write(self._buf)
            self._buf.clear()

    def reset_chip_session(self) -> None:
        """Reset DUT via public rst_n=0 edge (preserving continuous SRAM model state like real hardware)."""
        self.step(rst_n=0, ena=0, ui_in=0x00, uio_in=0x00)

    def step(
        self,
        *,
        rst_n: int = 1,
        ena: int = 1,
        ui_in: int = 0,
        uio_in: int = 0,
        flags: int = 0,
    ) -> dict[str, int]:
        chip = self.chip
        pre_inst, pre_valid = chip._current_fetch()
        pre_state = chip.state
        pre_pc = chip.pc
        pre_wait_left = chip.wait_left
        pre_wait_is_input = chip.wait_is_input
        pre_wait_level = chip.wait_level
        pre_wait_pin = chip.wait_pin
        pre_wait_timeout_skip = chip.wait_timeout_skip
        pre_wait_timeout_jump = chip.wait_timeout_jump
        pre_loop_active = chip.loop_active
        pre_loop_end = chip.loop_end
        pre_loop_remaining = chip.loop_remaining
        pre_shift_active = chip.shift_active
        pre_shift_bits_done = chip.shift_bits_done
        pre_shift_period = chip.shift_period
        pre_phase_active = chip.phase_active
        pre_phase_prepared = chip.phase_prepared
        pre_program_ready = chip.program_ready
        pre_program_bank = chip.program_bank
        pre_sampled_inputs = chip.sampled_inputs

        out = chip.tick(rst_n=rst_n, ena=ena, ui_in=ui_in, uio_in=uio_in)

        self.cov.observe_tick(
            pre_state=pre_state,
            pre_pc=pre_pc,
            pre_wait_left=pre_wait_left,
            pre_wait_is_input=pre_wait_is_input,
            pre_wait_level=pre_wait_level,
            pre_wait_pin=pre_wait_pin,
            pre_wait_timeout_skip=pre_wait_timeout_skip,
            pre_wait_timeout_jump=pre_wait_timeout_jump,
            pre_loop_active=pre_loop_active,
            pre_loop_end=pre_loop_end,
            pre_loop_remaining=pre_loop_remaining,
            pre_shift_active=pre_shift_active,
            pre_shift_bits_done=pre_shift_bits_done,
            pre_shift_period=pre_shift_period,
            pre_phase_active=pre_phase_active,
            pre_phase_prepared=pre_phase_prepared,
            pre_program_ready=pre_program_ready,
            pre_program_bank=pre_program_bank,
            pre_sampled_inputs=pre_sampled_inputs,
            pre_instruction=pre_inst,
            pre_instruction_valid=pre_valid,
            post_chip=chip,
            rst_n=rst_n,
            ena=ena,
            ui_in=ui_in,
            uio_in=uio_in,
        )

        rec = EDGE_STRUCT.pack(
            1 if rst_n else 0,
            1 if ena else 0,
            ui_in & 0xFF,
            uio_in & 0xFF,
            out['uo_out'] & 0xFF,
            out['uio_out'] & 0xFF,
            out['uio_oe'] & 0xFF,
            flags & 0xFF,
        )
        self.hasher.update(rec)
        if self._fh is not None:
            self._buf.extend(rec)
            if len(self._buf) >= 65536:
                self.flush()
        self.total_edges += 1
        return out

    def load_image(
        self,
        image: dict[str, Any],
        *,
        payloads: dict[str, int] | None = None,
        idle_inputs: int | None = None,
    ) -> int:
        plan = load_plan(image, payloads=payloads, idle_inputs=idle_inputs)
        for idx, st in enumerate(plan['steps']):
            out = self.step(
                rst_n=st['rst_n'],
                ena=st['ena'],
                ui_in=st['ui_in'],
                uio_in=st['uio_in'],
            )
            actual = {k: out[k] for k in st['expected']}
            if actual != st['expected']:
                raise RuntimeError(f'load step {idx} ({st["action"]}): expected {st["expected"]}, got {actual}')
        return len(plan['steps'])

    def load_raw_words(
        self,
        words: list[int],
        *,
        tx0: int = 0,
        tx1: int = 0,
        idle: int = 0,
        commit_length: int | None = None,
        readback_stride: int = 1,
    ) -> None:
        self.step(rst_n=0, ena=0, ui_in=0x00, uio_in=0x00)
        binary = b''.join((w & 0xFFFFFFFF).to_bytes(4, 'little') for w in words)
        for offset, byte in enumerate(binary):
            if offset % 32 == 0:
                self.step(rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32)
            self.step(rst_n=1, ena=1, ui_in=0xC0 | (offset % 32), uio_in=byte)
        if readback_stride > 0 and binary:
            for offset in range(0, len(binary), readback_stride):
                self.step(rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32)
                out = self.step(rst_n=1, ena=0, ui_in=0x80 | (offset % 32), uio_in=0x00)
                if out['uio_out'] != binary[offset] or out['uio_oe'] != 0xFF:
                    raise RuntimeError(f'readback mismatch at offset {offset}')
        clen = len(words) if commit_length is None else commit_length
        self.step(rst_n=1, ena=1, ui_in=0xE0, uio_in=clen & 0xFF)
        self.step(rst_n=1, ena=1, ui_in=0xE1, uio_in=tx0 & 0xFF)
        self.step(rst_n=1, ena=1, ui_in=0xE4, uio_in=tx1 & 0xFF)
        self.step(rst_n=1, ena=0, ui_in=0x00, uio_in=idle & 0xFF)
        self.step(rst_n=1, ena=0, ui_in=0x00, uio_in=idle & 0xFF)

    def read_runtime_regs(self, *, uio_in: int = 0) -> dict[int, int]:
        """Sample runtime registers 1..7 on-edge with ena=0 (zero side effects on engine)."""
        vals = {}
        for reg in (1, 2, 3, 4, 5, 6, 7):
            out = self.step(rst_n=1, ena=0, ui_in=0x60 | reg, uio_in=uio_in)
            vals[reg] = out['uo_out']
        return vals


# ---------------------------------------------------------------------------
# Protocol peer responders
# ---------------------------------------------------------------------------
@dataclass
class I2cAdversarialTarget:
    """Open-drain I2C target responder with configurable ACK/NACK and SCL clock stretching."""

    address_7bit: int
    rx_byte: int
    nack_at: str | None = None  # None, 'address', 'data', 'read_address'
    stretches: dict[int, int | None] = field(default_factory=dict)  # 1-based SCL release -> stretch clocks (None=forever)
    response_delay: int = 2

    target_oe: int = 0  # bit 0 = SCL pull-low, bit 1 = SDA pull-low
    releases: int = 0
    segment: int = -1
    active: bool = False
    mode: str = 'boundary'
    cell: int = 0
    received: int = 0
    reject: bool = False
    address_read: bool = False
    prev_bus: int = 3
    prev_ctrl_oe: int = 0
    events: list[tuple[int, int, int]] = field(default_factory=list)  # (edge, mask, oe_val)
    decoded: list[dict[str, Any]] = field(default_factory=list)

    def bus_level(self, ctrl_oe: int, ctrl_out: int) -> int:
        ctrl_pull = ctrl_oe & (~ctrl_out & 0xFF) & 0x03
        return (~(ctrl_pull | (self.target_oe & 0x03))) & 0x03

    def step(self, edge: int, ctrl_oe: int, ctrl_out: int) -> int:
        # Apply scheduled target open-drain events at this edge
        remaining = []
        for ev_edge, mask, val in self.events:
            if ev_edge <= edge:
                self.target_oe = (self.target_oe & ~mask) | (val & mask)
            else:
                remaining.append((ev_edge, mask, val))
        self.events = remaining

        # Detect controller releasing SCL (bit 0)
        if (self.prev_ctrl_oe & 1) and not (ctrl_oe & 1):
            self.releases += 1
            delay = self.stretches.get(self.releases, 0)
            if delay is not None and delay > 0:
                self.events.append((edge + delay, 1, 0))
        self.prev_ctrl_oe = ctrl_oe

        cur_bus = self.bus_level(ctrl_oe, ctrl_out)
        scl0, scl1 = self.prev_bus & 1, cur_bus & 1
        sda0, sda1 = (self.prev_bus >> 1) & 1, (cur_bus >> 1) & 1

        # START / STOP detection
        if scl0 and scl1 and sda0 != sda1:
            if not sda1:
                self.active = True
                self.segment += 1
                self.mode = 'address'
                self.cell = 0
                self.received = 0
                self.reject = False
            else:
                self.active = False
                self.mode = 'boundary'

        if self.active:
            if not scl0 and scl1 and self.mode != 'boundary':
                if self.cell < 8 and self.mode in ('address', 'write'):
                    self.received = (self.received << 1) | sda1
                    if self.cell == 7:
                        self.decoded.append({'segment': self.segment, 'kind': self.mode, 'byte': self.received})
                        if self.mode == 'address':
                            self.address_read = bool(self.received & 1)
                            loc = 'address' if self.segment == 0 else 'read_address'
                            self.reject = (self.received >> 1) != self.address_7bit or self.nack_at == loc
                        else:
                            self.reject = self.nack_at == 'data'
                self.cell += 1
            elif scl0 and not scl1:
                if self.cell == 9:
                    if self.mode == 'address' and not self.reject:
                        self.mode = 'read' if self.address_read else 'write'
                    else:
                        self.mode = 'boundary'
                    self.cell = 0
                    self.received = 0
                low_sda = 0
                if self.mode == 'read' and self.cell < 8:
                    low_sda = 2 * (1 - ((self.rx_byte >> (7 - self.cell)) & 1))
                elif self.mode in ('address', 'write') and self.cell == 8:
                    low_sda = 0 if self.reject else 2
                self.events.append((edge + self.response_delay, 2, low_sda))
                if self.stretches.get(self.releases + 1, 0) != 0:
                    # Pull SCL low while controller already holds SCL low (glitches avoided)
                    self.events.append((edge + 1, 1, 1))

        self.prev_bus = cur_bus
        return cur_bus


@dataclass
class SpiTargetResponder:
    """SPI Mode 0..3 responder for programs/od128-sram-v1/spi_mode*_{msb,lsb}.asm."""

    mode: int
    msb_first: bool
    reply_byte: int
    prev_sck: int = 0
    prev_cs: int = 1
    bit_idx: int = 0
    captured: int = 0
    miso: int = 1

    def __post_init__(self) -> None:
        self.prev_sck = 1 if self.mode in (2, 3) else 0
        self.miso = self._reply_bit(0)

    def _reply_bit(self, idx: int) -> int:
        if idx >= 8:
            return 0
        shift = (7 - idx) if self.msb_first else idx
        return (self.reply_byte >> shift) & 1

    def step(self, out: int, oe: int) -> int:
        cs = (out >> 3) & 1 if (oe & 0x08) else 1
        sck = (out >> 2) & 1 if (oe & 0x04) else (1 if self.mode in (2, 3) else 0)
        mosi = out & 1 if (oe & 0x01) else 0
        cpol = 1 if self.mode in (2, 3) else 0
        cpha = 1 if self.mode in (1, 3) else 0

        if cs == 1:
            self.bit_idx = 0
            self.miso = self._reply_bit(0)
        else:
            rising = self.prev_sck == 0 and sck == 1
            falling = self.prev_sck == 1 and sck == 0
            leading = falling if cpol else rising
            trailing = rising if cpol else falling
            sample_edge = trailing if cpha else leading
            drive_edge = leading if cpha else trailing

            if self.prev_cs == 1 and cs == 0 and not cpha:
                self.miso = self._reply_bit(0)
            if sample_edge and self.bit_idx < 8:
                if self.msb_first:
                    self.captured = ((self.captured << 1) | mosi) & 0xFF
                else:
                    self.captured = ((mosi << 7) | (self.captured >> 1)) & 0xFF
                self.bit_idx += 1
            if drive_edge:
                self.miso = self._reply_bit(self.bit_idx)

        self.prev_cs = cs
        self.prev_sck = sck
        return (self.miso & 1) << 1


# ---------------------------------------------------------------------------
# Section A: Adversarial protocol peer stress
# ---------------------------------------------------------------------------
def _run_i2c_adversarial(rec: TraceRecorder, rng: random.Random, manifest: list[dict[str, Any]]) -> None:
    img_wr = assemble((ROOT / 'programs/od128-sram-v1/i2c_write_read.asm').read_text(encoding='utf-8'))
    img_rd = assemble((ROOT / 'programs/od128-sram-v1/i2c_read.asm').read_text(encoding='utf-8'))

    cases = [
        {
            'name': 'i2c_wr_short_stretch_pass',
            'image': img_wr,
            'tx0': 0xA4,  # addr 0x52 W
            'tx1': rng.randrange(256),
            'rx_byte': rng.randrange(256),
            'nack_at': None,
            'stretches': {2: rng.randint(15, 60), 11: rng.randint(25, 80), 25: rng.randint(15, 70)},
            'expect_status': 0x04,
            'max_edges': 30000,
        },
        {
            'name': 'i2c_wr_medium_stretch_nack_data',
            'image': img_wr,
            'tx0': 0xA4,
            'tx1': rng.randrange(256),
            'rx_byte': 0x00,
            'nack_at': 'data',
            'stretches': {4: rng.randint(250, 500), 14: rng.randint(300, 600)},
            'expect_status': 0x08,
            'max_edges': 30000,
        },
        {
            'name': 'i2c_rd_near_timeout_stretch_pass',
            'image': img_rd,
            'tx0': 0xA5,  # addr 0x52 R
            'tx1': 0x00,
            'rx_byte': rng.randrange(256),
            'nack_at': None,
            'stretches': {3: 49990},  # CLOCK_TIMEOUT=49999 -> passes near deadline!
            'expect_status': 0x04,
            'max_edges': 70000,
        },
        {
            'name': 'i2c_rd_timeout_expiry',
            'image': img_rd,
            'tx0': 0xA5,
            'tx1': 0x00,
            'rx_byte': 0x5A,
            'nack_at': None,
            'stretches': {2: None},  # permanent SCL hold -> triggers CLOCK_TIMEOUT!
            'expect_status': 0x0C,
            'max_edges': 60000,
        },
    ]

    for case in cases:
        start_edges = rec.total_edges
        rec.load_image(case['image'], payloads={'TX0': case['tx0'], 'TX1': case['tx1']})
        target = I2cAdversarialTarget(
            address_7bit=case['tx0'] >> 1,
            rx_byte=case['rx_byte'],
            nack_at=case['nack_at'],
            stretches=case['stretches'],
        )
        bus = 0x03
        halted = False
        last_out = None
        for edge in range(1, case['max_edges'] + 1):
            out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=bus)
            last_out = out
            if (out['uio_oe'] & out['uio_out'] & 0x03) != 0:
                raise AssertionError(f"{case['name']}: active-high I2C contention at edge {edge}")
            bus = target.step(edge, out['uio_oe'], out['uio_out'])
            if rec.chip.state == HALTED:
                halted = True
                break
        if not halted or last_out is None:
            raise AssertionError(f"{case['name']}: did not HALT cleanly")
        status_bits = last_out['uio_out'] & 0x1C
        if status_bits != case['expect_status']:
            raise AssertionError(
                f"{case['name']}: expected status {case['expect_status']:#04x}, got {status_bits:#04x}"
            )
        regs = rec.read_runtime_regs(uio_in=bus)
        if case['expect_status'] == 0x04:
            if regs[3] != 1 or regs[2] != case['rx_byte']:
                raise AssertionError(
                    f"{case['name']}: expected rx={case['rx_byte']:#04x} valid=1, got {regs[2]:#04x} valid={regs[3]}"
                )
            rec.cov.record_bus_event('i2c_stretch_pass')
        elif case['expect_status'] == 0x0C:
            rec.cov.record_bus_event('i2c_stretch_timeout')
        manifest.append({
            'section': 'adversarial_bus',
            'name': case['name'],
            'edges': rec.total_edges - start_edges,
            'tx0': case['tx0'],
            'tx1': case['tx1'],
            'rx_byte': case['rx_byte'],
            'status': status_bits,
        })


def _run_spi_host_and_target(rec: TraceRecorder, rng: random.Random, manifest: list[dict[str, Any]]) -> None:
    # 1. All 8 SPI host modes (Modes 0..3 x MSB/LSB)
    for mode in range(4):
        for order in ('msb', 'lsb'):
            path = ROOT / f'programs/od128-sram-v1/spi_mode{mode}_{order}.asm'
            img = assemble(path.read_text(encoding='utf-8'))
            tx0 = rng.randrange(256)
            miso_byte = rng.randrange(256)
            start_edges = rec.total_edges
            rec.load_image(img, payloads={'TX0': tx0, 'TX1': 0x00})
            target = SpiTargetResponder(mode=mode, msb_first=(order == 'msb'), reply_byte=miso_byte)
            uio_in = img['idle_inputs']
            for _ in range(600):
                out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=uio_in)
                uio_in = target.step(out['uio_out'], out['uio_oe'])
                if rec.chip.state == HALTED:
                    break
            if rec.chip.state != HALTED:
                raise AssertionError(f'spi_mode{mode}_{order}: did not HALT')
            regs = rec.read_runtime_regs(uio_in=uio_in)
            if regs[3] != 1 or regs[2] != miso_byte or target.captured != tx0:
                raise AssertionError(
                    f'spi_mode{mode}_{order}: tx={tx0:#04x} cap={target.captured:#04x}, '
                    f'miso={miso_byte:#04x} rx={regs[2]:#04x} valid={regs[3]}'
                )
            manifest.append({
                'section': 'v1_protocols',
                'name': f'spi_mode{mode}_{order}',
                'edges': rec.total_edges - start_edges,
                'tx0': tx0,
                'miso_byte': miso_byte,
            })
    rec.cov.record_protocol_event('spi_host_modes_0_3')

    # 2. SPI Target Watchdog (valid A4/A5, randomized mid-bit CS aborts, and stalled SCK watchdog)
    target_img = assemble((ROOT / 'experiments/spi_target/watchdog/target.asm').read_text(encoding='utf-8'))

    def drive_spi_target_cmd(
        cmd_byte: int,
        *,
        half: int = 12,
        abort_after_reply_bits: int | None = None,
        stall_after_reply_bits: int | None = None,
    ) -> tuple[int, int, bool]:
        """Drive Mode-0 host signals into target.asm (pin0=SCK, pin1=MOSI, pin2=CS_N, pin3=MISO feedback)."""
        captured_miso = 0
        cs_aborted_cleanly = False
        cur_miso_fb = 0

        def tick_bus(sck: int, mosi: int, cs: int) -> dict[str, int]:
            nonlocal cur_miso_fb
            uio_in = (sck & 1) | ((mosi & 1) << 1) | ((cs & 1) << 2) | ((cur_miso_fb & 1) << 3)
            out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=uio_in)
            cur_miso_fb = (out['uio_out'] >> 3) & 1 if (out['uio_oe'] & 0x08) else 0
            return out

        # Idle CS=1 for 4 cycles, then drop CS=0 with SCK=0
        for _ in range(4):
            tick_bus(0, 0, 1)
        for _ in range(half):
            tick_bus(0, (cmd_byte >> 7) & 1, 0)
        # Shift 8 command bits MSB-first
        for bit_i in range(8):
            b = (cmd_byte >> (7 - bit_i)) & 1
            for _ in range(half):
                tick_bus(1, b, 0)
            nxt_b = (cmd_byte >> (6 - bit_i)) & 1 if bit_i < 7 else 0
            for _ in range(half):
                tick_bus(0, nxt_b, 0)
        # Extra settling half-period so target drives bit 0 before first reply rising edge
        for _ in range(4):
            tick_bus(0, 0, 0)

        # Shift 8 reply bits (or abort / stall mid-transaction!)
        for bit_i in range(8):
            if abort_after_reply_bits is not None and bit_i == abort_after_reply_bits:
                # Mid-bit CS abort! Pull CS high -> target must release MISO (oe[3]==0) and rearm
                for _ in range(12):
                    out = tick_bus(0, 0, 1)
                cs_aborted_cleanly = _spi_abort_is_clean(out['uio_oe'], rec.chip.state)
                return captured_miso, out['uio_out'] & 0x30, cs_aborted_cleanly
            if stall_after_reply_bits is not None and bit_i == stall_after_reply_bits:
                # Freeze SCK low while CS stays active -> watchdog must expire and drive 0x30 + HALT!
                out = None
                for _ in range(250):
                    out = tick_bus(0, 0, 0)
                    if rec.chip.state == HALTED:
                        break
                assert out is not None
                return captured_miso, out['uio_out'] & 0x30, False

            out = None
            for k in range(half):
                out = tick_bus(1, 0, 0)
                if k == half // 2:
                    miso_bit = (out['uio_out'] >> 3) & 1 if (out['uio_oe'] & 0x08) else 0
                    captured_miso = ((captured_miso << 1) | miso_bit) & 0xFF
            for _ in range(half):
                tick_bus(0, 0, 0)

        # Deassert CS=1 and wait for HALT
        out = None
        for _ in range(30):
            out = tick_bus(0, 0, 1)
            if rec.chip.state == HALTED:
                break
        assert out is not None
        return captured_miso, out['uio_out'] & 0x30, False

    # 2a. Valid A4 (0x3c) and A5 (0xa7)
    for cmd, expected_reply in ((0xA4, 0x3C), (0xA5, 0xA7)):
        start_edges = rec.total_edges
        rec.load_image(target_img)
        cap, marker, _ = drive_spi_target_cmd(cmd)
        if rec.chip.state != HALTED or marker != 0x10 or cap != expected_reply:
            raise AssertionError(
                f'spi_target cmd={cmd:#04x}: state={rec.chip.state} marker={marker:#04x} cap={cap:#04x}'
            )
        rec.cov.record_protocol_event('spi_target_watchdog_pass')
        manifest.append({
            'section': 'v1_protocols',
            'name': f'spi_target_pass_{cmd:02x}',
            'edges': rec.total_edges - start_edges,
            'captured': cap,
        })

    # 2b. Mid-transaction CS aborts at randomized bit boundaries followed by clean valid recovery
    for abort_bit in sorted({rng.randint(0, 2), rng.randint(3, 5), rng.randint(6, 7)}):
        start_edges = rec.total_edges
        rec.load_image(target_img)
        _, _, aborted_ok = drive_spi_target_cmd(0xA4, abort_after_reply_bits=abort_bit)
        if not aborted_ok:
            raise AssertionError(f'spi_target mid-bit CS abort at bit {abort_bit} did not rearm cleanly')
        # Immediately issue a fresh valid A5 command without reloading SRAM!
        cap, marker, _ = drive_spi_target_cmd(0xA5)
        if rec.chip.state != HALTED or marker != 0x10 or cap != 0xA7:
            raise AssertionError(f'spi_target post-abort recovery failed: marker={marker:#04x} cap={cap:#04x}')
        rec.cov.record_bus_event('spi_mid_bit_abort')
        manifest.append({
            'section': 'adversarial_bus',
            'name': f'spi_target_cs_abort_bit{abort_bit}',
            'edges': rec.total_edges - start_edges,
            'abort_bit': abort_bit,
            'recovery_captured': cap,
        })

    # 2c. Stalled-SCK watchdog expiry
    start_edges = rec.total_edges
    rec.load_image(target_img)
    _, marker, _ = drive_spi_target_cmd(0xA4, stall_after_reply_bits=rng.randint(1, 6))
    if rec.chip.state != HALTED or marker != 0x30:
        raise AssertionError(f'spi_target watchdog stall failed: state={rec.chip.state} marker={marker:#04x}')
    manifest.append({
        'section': 'adversarial_bus',
        'name': 'spi_target_sck_stall_watchdog',
        'edges': rec.total_edges - start_edges,
        'marker': marker,
    })


def _run_uart_adversarial(rec: TraceRecorder, rng: random.Random, manifest: list[dict[str, Any]]) -> None:
    period = 434
    # 1. UART TX (8N1) with randomized TX0/TX1
    img_tx = assemble((ROOT / 'programs/od128-sram-v1/uart_tx.asm').read_text(encoding='utf-8'))
    tx0, tx1 = rng.randrange(256), rng.randrange(256)
    start_edges = rec.total_edges
    rec.load_image(img_tx, payloads={'TX0': tx0, 'TX1': tx1})
    tx_wire = []
    for _ in range(10000):
        out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
        tx_wire.append(out['uio_out'] & 1 if (out['uio_oe'] & 1) else 1)
        if rec.chip.state == HALTED:
            break
    if rec.chip.state != HALTED:
        raise AssertionError('uart_tx did not HALT')
    # Decode two 8N1 bytes independently from tx_wire
    decoded = []
    idx = 0
    while idx < len(tx_wire) and len(decoded) < 2:
        if tx_wire[idx] == 0:
            val = 0
            for b in range(8):
                sample_i = idx + int((b + 1.5) * period)
                val |= (tx_wire[sample_i] & 1) << b
            stop_i = idx + int(9.5 * period)
            if tx_wire[stop_i] != 1:
                raise AssertionError('uart_tx bad stop bit')
            decoded.append(val)
            idx = idx + 10 * period - 5
        else:
            idx += 1
    if decoded != [tx0, tx1]:
        raise AssertionError(f'uart_tx decoded {decoded} != {[tx0, tx1]}')
    rec.cov.record_protocol_event('uart_tx_8n1')
    manifest.append({
        'section': 'v1_protocols',
        'name': 'uart_tx_random_pair',
        'edges': rec.total_edges - start_edges,
        'tx0': tx0,
        'tx1': tx1,
    })

    # 2. UART RX with randomized payload bytes + randomized start-edge phase jitter
    img_rx = assemble((ROOT / 'programs/od128-sram-v1/uart_rx.asm').read_text(encoding='utf-8'))
    for j_idx, jitter in enumerate((-14, +15)):
        b0, b1 = rng.randrange(256), rng.randrange(256)
        start_edges = rec.total_edges
        rec.load_image(img_rx)
        wire = [1] * (40 + abs(jitter))
        for frame_byte in (b0, b1):
            wire.extend([0] * (period + jitter))
            for bit_i in range(8):
                wire.extend([(frame_byte >> bit_i) & 1] * period)
            wire.extend([1] * (period + 60))
        for lvl in wire:
            rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(lvl << 1))
            if rec.chip.state in (HALTED, FAULTED):
                break
        if rec.chip.state != HALTED:
            raise AssertionError(f'uart_rx jitter={jitter}: state={rec.chip.state} != HALTED')
        regs = rec.read_runtime_regs(uio_in=0x02)
        if regs[3] != 1 or regs[2] != b1:
            raise AssertionError(f'uart_rx jitter={jitter}: expected {b1:#04x}, got {regs[2]:#04x} valid={regs[3]}')
        rec.cov.record_bus_event('uart_phase_jitter')
        manifest.append({
            'section': 'adversarial_bus',
            'name': f'uart_rx_jitter_{j_idx}',
            'edges': rec.total_edges - start_edges,
            'jitter': jitter,
            'bytes': [b0, b1],
        })

    # 3. UART RX injected bad stop bit (stop=0 -> FAULTED)
    b_bad = rng.randrange(256)
    start_edges = rec.total_edges
    rec.load_image(img_rx)
    wire = [1] * 30 + [0] * period
    for bit_i in range(8):
        wire.extend([(b_bad >> bit_i) & 1] * period)
    wire.extend([0] * (period + 40))  # Bad stop bit!
    for lvl in wire:
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(lvl << 1))
        if rec.chip.state == FAULTED:
            break
    if rec.chip.state != FAULTED:
        raise AssertionError(f'uart_rx bad stop did not FAULT (state={rec.chip.state})')
    rec.cov.record_bus_event('uart_bad_stop')
    manifest.append({
        'section': 'adversarial_bus',
        'name': 'uart_rx_bad_stop',
        'edges': rec.total_edges - start_edges,
        'byte': b_bad,
    })


def _run_manchester_adversarial(rec: TraceRecorder, rng: random.Random, manifest: list[dict[str, Any]]) -> None:
    img_tx = assemble((ROOT / 'experiments/manchester/manchester_tx.asm').read_text(encoding='utf-8'))
    img_rx = assemble((ROOT / 'experiments/manchester/manchester_rx.asm').read_text(encoding='utf-8'))

    # 1. Manchester TX (2 randomized payloads verified by independent decoder)
    for idx in range(2):
        tx0 = rng.randrange(256)
        start_edges = rec.total_edges
        rec.load_image(img_tx, payloads={'TX0': tx0, 'TX1': 0x00})
        rows = []
        pad_in = img_tx['idle_inputs']
        for edge in range(1, 800):
            out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=pad_in)
            rows.append({'edge': edge, 'in': pad_in, 'out': out['uio_out'], 'oe': out['uio_oe'], 'status': out['uo_out']})
            pad_in = out['uio_out'] & out['uio_oe']
            if rec.chip.state == HALTED:
                break
        dec = decode_manchester_tx(rows, tx0)
        if not dec['accepted']:
            raise AssertionError(f'manchester_tx failed: {dec}')
        rec.cov.record_protocol_event('manchester_tx')
        manifest.append({
            'section': 'v1_protocols',
            'name': f'manchester_tx_{idx}',
            'edges': rec.total_edges - start_edges,
            'tx0': tx0,
        })

    # 2. Manchester CDR RX across fast drift (H=21..24), nominal (25), slow drift (H=26..29) + violations
    drift_cases = [
        ('fast_21', 21, None, True, 'manchester_fast_drift'),
        ('fast_23', 23, None, True, 'manchester_fast_drift'),
        ('nom_25', 25, None, True, None),
        ('slow_27', 27, None, True, 'manchester_slow_drift'),
        ('slow_29', 29, None, True, 'manchester_slow_drift'),
        ('violation', 25, rng.randrange(8), False, 'manchester_violation'),
    ]
    for label, half_clks, vbit, expect_ok, bus_bin in drift_cases:
        payload = rng.randrange(256)
        start_edges = rec.total_edges
        rec.load_image(img_rx)
        wire = build_manchester_waveform(payload, half_clocks=half_clks, violate_bit=vbit)
        rows = []
        for edge, lvl in enumerate(wire, 1):
            out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(lvl << 1))
            rows.append({'edge': edge, 'in': lvl << 1, 'out': out['uio_out'], 'oe': out['uio_oe'], 'status': out['uo_out']})
            if rec.chip.state == HALTED:
                break
        # Continue up to 80 extra idle edges if needed for timeout detection
        while rec.chip.state != HALTED and len(rows) < len(wire) + 120:
            edge = len(rows) + 1
            out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
            rows.append({'edge': edge, 'in': 0, 'out': out['uio_out'], 'oe': out['uio_oe'], 'status': out['uo_out']})
        regs = rec.read_runtime_regs(uio_in=0x00)
        res = assess_manchester_rx(rows, expected_byte=payload, expect_ok=expect_ok, rx_byte=regs[2], rx_valid=regs[3])
        if not res['accepted']:
            raise AssertionError(f'manchester_rx {label} failed: {res}')
        if bus_bin is not None:
            rec.cov.record_bus_event(bus_bin)
        manifest.append({
            'section': 'adversarial_bus',
            'name': f'manchester_rx_{label}',
            'edges': rec.total_edges - start_edges,
            'half_clocks': half_clks,
            'payload': payload,
            'violate_bit': vbit,
        })


def _run_additional_v1_protocols(rec: TraceRecorder, rng: random.Random, manifest: list[dict[str, Any]]) -> None:
    # 1. WS2812B TX
    img_ws = assemble((ROOT / 'experiments/protocol_pack/ws2812b_tx.asm').read_text(encoding='utf-8'))
    tx0, tx1 = rng.randrange(256), rng.randrange(256)
    start_edges = rec.total_edges
    rec.load_image(img_ws, payloads={'TX0': tx0, 'TX1': tx1})
    rows = []
    for edge in range(1, 5000):
        out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
        rows.append({'edge': edge, 'out': out['uio_out'], 'oe': out['uio_oe'], 'status': out['uo_out']})
        if rec.chip.state == HALTED:
            break
    dec = decode_ws2812b(rows, (tx0, tx1))
    if not dec['accepted']:
        raise AssertionError(f'ws2812b_tx failed: {dec}')
    rec.cov.record_protocol_event('ws2812b_tx')
    manifest.append({'section': 'v1_protocols', 'name': 'ws2812b_tx', 'edges': rec.total_edges - start_edges, 'tx': [tx0, tx1]})

    # 2. JTAG TAP Scan
    img_jtag = assemble((ROOT / 'experiments/protocol_pack/jtag_tap_scan.asm').read_text(encoding='utf-8'))
    scratch_init = rng.randrange(256)
    dr_in = rng.randrange(256)
    start_edges = rec.total_edges
    rec.load_image(img_jtag, payloads={'TX0': 0x02, 'TX1': dr_in})
    tap = JtagTapTarget(scratch=scratch_init)
    tdo_in = 0
    rows = []
    for edge in range(1, 4000):
        out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(tdo_in << 1))
        rows.append({'edge': edge, 'out': out['uio_out'], 'oe': out['uio_oe'], 'status': out['uo_out']})
        tck = (out['uio_out'] >> 2) & 1 if (out['uio_oe'] & 0x04) else 0
        tms = (out['uio_out'] >> 3) & 1 if (out['uio_oe'] & 0x08) else 0
        tdi = out['uio_out'] & 1 if (out['uio_oe'] & 0x01) else 0
        tdo_in = tap.step(edge, tck, tms, tdi)
        if rec.chip.state == HALTED:
            break
    regs = rec.read_runtime_regs(uio_in=0x00)
    res = assess_jtag(rows, tap, expected_ir=0x02, expected_dr_in=dr_in, expected_dr_out=scratch_init,
                      rx_byte=regs[2], rx_valid=regs[3])
    if not res['accepted']:
        raise AssertionError(f'jtag_tap_scan failed: {res}')
    rec.cov.record_protocol_event('jtag_tap_scan')
    manifest.append({'section': 'v1_protocols', 'name': 'jtag_tap_scan', 'edges': rec.total_edges - start_edges, 'dr_in': dr_in, 'dr_out': scratch_init})

    # 3. PS/2 RX (valid parity=0, valid parity=1, AND clock-stall timeout!)
    img_ps2 = assemble((ROOT / 'experiments/protocol_pack/ps2_rx.asm').read_text(encoding='utf-8'))
    ps2_cases = [
        ('ps2_valid_even_pop', 0x5A, None, True, True),   # popcount=4 -> parity=1
        ('ps2_valid_odd_pop', 0x1C, None, True, True),    # popcount=3 -> parity=0
        ('ps2_clk_stall_timeout', rng.randrange(256), 4, False, False),
    ]
    for label, scancode, stall_bits, exp_chip_ok, exp_host_ok in ps2_cases:
        start_edges = rec.total_edges
        rec.load_image(img_ps2)
        seq = build_ps2_waveform(scancode, stall_after_bits=stall_bits)
        rows = []
        for edge, (clk_lvl, dat_lvl) in enumerate(seq, 1):
            pin_in = (clk_lvl & 1) | ((dat_lvl & 1) << 1)
            out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=pin_in)
            rows.append({'edge': edge, 'out': out['uio_out'], 'oe': out['uio_oe'], 'status': out['uo_out']})
            if rec.chip.state == HALTED:
                break
        # If stalled, keep clock idle HIGH past CLK_TIMEOUT=4000
        while rec.chip.state != HALTED and len(rows) < len(seq) + 4200:
            edge = len(rows) + 1
            out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x03)
            rows.append({'edge': edge, 'out': out['uio_out'], 'oe': out['uio_oe'], 'status': out['uo_out']})
        regs = rec.read_runtime_regs(uio_in=0x03)
        res = assess_ps2(rows, expected_byte=scancode, expect_chip_ok=exp_chip_ok,
                         expect_host_valid=exp_host_ok, rx_byte=regs[2], rx_valid=regs[3])
        if not res['accepted']:
            raise AssertionError(f'{label} failed: {res}')
        if stall_bits is not None:
            rec.cov.record_bus_event('ps2_clk_stall')
        manifest.append({'section': 'adversarial_bus' if stall_bits else 'v1_protocols',
                         'name': label, 'edges': rec.total_edges - start_edges, 'scancode': scancode})

    # 4. I2S Stereo Audio TX
    img_i2s = assemble((ROOT / 'experiments/v1_protocols/i2s_stereo_tx.asm').read_text(encoding='utf-8'))
    left, right = rng.randrange(256), rng.randrange(256)
    start_edges = rec.total_edges
    rec.load_image(img_i2s, payloads={'TX0': left, 'TX1': right})
    for _ in range(1200):
        out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
        if rec.chip.state == HALTED:
            break
    if rec.chip.state != HALTED or out['uio_oe'] != 0:
        raise AssertionError('i2s_stereo_tx did not HALT cleanly')
    rec.cov.record_protocol_event('i2s_stereo_tx')
    manifest.append({'section': 'v1_protocols', 'name': 'i2s_stereo_tx', 'edges': rec.total_edges - start_edges, 'tx': [left, right]})

    # 5. DMX512-A Lighting Frame TX
    img_dmx = assemble((ROOT / 'experiments/v1_protocols/dmx512_tx.asm').read_text(encoding='utf-8'))
    slot1, slot2 = rng.randrange(256), rng.randrange(256)
    start_edges = rec.total_edges
    rec.load_image(img_dmx, payloads={'TX0': slot1, 'TX1': slot2})
    for _ in range(13000):
        out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)
        if rec.chip.state == HALTED:
            break
    if rec.chip.state != HALTED or out['uio_oe'] != 0:
        raise AssertionError('dmx512_tx did not HALT cleanly')
    rec.cov.record_protocol_event('dmx512_tx')
    manifest.append({'section': 'v1_protocols', 'name': 'dmx512_tx', 'edges': rec.total_edges - start_edges, 'tx': [slot1, slot2]})

    # 6. G8 Optical Witness Trigger (pass + PPS timeout + Shutter timeout)
    img_opt = assemble((ROOT / 'experiments/astronomy_timestamp/optical_witness_trigger.asm').read_text(encoding='utf-8'))
    for mode in ('pass', 'pps_timeout', 'shutter_timeout'):
        start_edges = rec.total_edges
        tag = rng.randrange(256)
        rec.load_image(img_opt, payloads={'TX0': tag, 'TX1': 0x00})
        led_pulses = 0
        alarm_pulses = 0
        prev_led = 0
        prev_alarm = 0
        for edge in range(1, 300):
            if mode == 'pass':
                pin_in = (0x80 if edge >= 8 else 0) | (0x40 if edge >= 16 else 0)
            elif mode == 'pps_timeout':
                pin_in = 0x00
            else:
                pin_in = 0x80 if edge >= 8 else 0x00
            out = rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=pin_in)
            led = out['uio_out'] & 1 if (out['uio_oe'] & 1) else 0
            alarm = (out['uio_out'] >> 3) & 1 if (out['uio_oe'] & 0x08) else 0
            if led and not prev_led:
                led_pulses += 1
            if alarm and not prev_alarm:
                alarm_pulses += 1
            prev_led, prev_alarm = led, alarm
            if rec.chip.state == HALTED:
                break
        if rec.chip.state != HALTED:
            raise AssertionError(f'optical_witness_trigger {mode}: did not HALT')
        if mode == 'pass' and (led_pulses != 3 or alarm_pulses != 0):
            raise AssertionError(f'optical_witness_trigger pass: led={led_pulses} alarm={alarm_pulses}')
        if mode == 'pps_timeout' and (led_pulses != 0 or alarm_pulses != 1):
            raise AssertionError(f'optical_witness_trigger pps_timeout: led={led_pulses} alarm={alarm_pulses}')
        if mode == 'shutter_timeout' and (led_pulses != 0 or alarm_pulses != 2):
            raise AssertionError(f'optical_witness_trigger shutter_timeout: led={led_pulses} alarm={alarm_pulses}')
        manifest.append({'section': 'v1_protocols', 'name': f'optical_witness_{mode}', 'edges': rec.total_edges - start_edges, 'tag': tag})
    rec.cov.record_protocol_event('optical_witness_trigger')


# ---------------------------------------------------------------------------
# Section B: Targeted Architectural & Toggle/Branch Boundary Closure
# ---------------------------------------------------------------------------
def _run_targeted_architectural_closure(rec: TraceRecorder, manifest: list[dict[str, Any]]) -> None:
    """Systematically exercise every legal/illegal corner and bit-toggle boundary in src/*.v."""
    start_edges = rec.total_edges

    # B1. Full 128-word SRAM write across ALL 16 banks (0..15), overwrite word 0 & mid-word
    # across all 4 byte lanes with 0xFF/0x00/0x55/0xAA, readback unwritten/written words,
    # invalid bank >=16, invalid length 0 & 129 & 255, program write while ready=1,
    # execute all 128 words and fall off pc=127 -> pc=128 (toggles pc[7], prefetch_pc[7], memory_address[7]!).
    rec.step(rst_n=0, ena=0, ui_in=0x00, uio_in=0x00)
    # Read unwritten word (read_present == 0)
    rec.step(rst_n=1, ena=0, ui_in=0x80, uio_in=0x00)
    # Invalid bank write (data_in >= 16 -> bank=0)
    rec.step(rst_n=1, ena=1, ui_in=0xE5, uio_in=0x10)
    rec.step(rst_n=1, ena=1, ui_in=0xE5, uio_in=0xFF)
    # Invalid length 0, 129, 255
    for bad_len in (0, 129, 255):
        rec.step(rst_n=1, ena=1, ui_in=0xE0, uio_in=bad_len)
        rec.step(rst_n=1, ena=0, ui_in=0xA0, uio_in=0x00)

    # Toggle all 32 bits of word_zero & SRAM data via overwrite on bank 0 word 0 & word 1
    rec.step(rst_n=1, ena=1, ui_in=0xE5, uio_in=0x00)
    for pat in (0xFFFFFFFF, 0x00000000, 0xAAAAAAAA, 0x55555555):
        for w_idx in (0, 1):
            for lane in range(4):
                rec.step(rst_n=1, ena=1, ui_in=0xC0 | (w_idx * 4 + lane), uio_in=(pat >> (8 * lane)) & 0xFF)
            for lane in range(4):
                rec.step(rst_n=1, ena=0, ui_in=0x80 | (w_idx * 4 + lane), uio_in=0x00)

    # Write 128 valid SET instructions across banks 0..15, toggling gpio_value & gpio_oe bits
    words_128 = []
    for pc in range(128):
        val = 0xFF if (pc % 2 == 0) else 0x00
        oe = 0xAA if (pc % 3 == 0) else 0x55 if (pc % 3 == 1) else 0xFF
        words_128.append((0xFF << 16) | (oe << 8) | val)
    binary_128 = b''.join(w.to_bytes(4, 'little') for w in words_128)
    for offset, byte in enumerate(binary_128):
        if offset % 32 == 0:
            rec.step(rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32)
        rec.step(rst_n=1, ena=1, ui_in=0xC0 | (offset % 32), uio_in=byte)
    # Read back lane 0..3 from bank 0 and bank 15
    for bank in (0, 7, 15):
        rec.step(rst_n=1, ena=1, ui_in=0xE5, uio_in=bank)
        for lane in range(4):
            rec.step(rst_n=1, ena=0, ui_in=0x80 | lane, uio_in=0x00)
    # Commit length 128 (toggles program_length[7]!) then write a byte while program_ready=1 (clears ready)
    rec.step(rst_n=1, ena=1, ui_in=0xE0, uio_in=128)
    rec.step(rst_n=1, ena=0, ui_in=0xA0, uio_in=0x00)
    rec.step(rst_n=1, ena=1, ui_in=0xC0, uio_in=binary_128[0])  # clears program_ready!
    # Re-commit length 128, flush, and run all 128 words -> falls off at pc=128 into FAULTED!
    rec.step(rst_n=1, ena=1, ui_in=0xE0, uio_in=128)
    # Also exercise loader register reads across addr 0..31 (default + 1..7)
    for addr in (0, 1, 2, 3, 4, 5, 6, 7, 8, 16, 24, 31):
        rec.step(rst_n=1, ena=0, ui_in=0xA0 | addr, uio_in=0x00)
    # Write TX0/TX1 with 0xFF and 0x00 and test ena=0 ignored writes + non-1/4 register writes
    for reg_addr in (1, 4, 2, 3, 7, 31):
        rec.step(rst_n=1, ena=0, ui_in=0xE0 | reg_addr, uio_in=0xFF)  # ena=0 -> ignored
        rec.step(rst_n=1, ena=1, ui_in=0xE0 | reg_addr, uio_in=0xFF)
    rec.step(rst_n=1, ena=1, ui_in=0xE1, uio_in=0x00)
    rec.step(rst_n=1, ena=1, ui_in=0xE4, uio_in=0x00)
    rec.step(rst_n=1, ena=1, ui_in=0xE1, uio_in=0xA5)
    rec.step(rst_n=1, ena=1, ui_in=0xE4, uio_in=0x5A)
    rec.step(rst_n=1, ena=0, ui_in=0x00, uio_in=0x00)
    rec.step(rst_n=1, ena=0, ui_in=0x00, uio_in=0xFF)
    for cyc in range(132):
        # Exercise runtime register read on every address bit too
        ui = (0x60 | (cyc & 0x1F)) if cyc in (5, 10, 15, 20, 31, 63, 127, 130) else 0x00
        rec.step(rst_n=1, ena=1, ui_in=ui, uio_in=(0xFF if (cyc & 1) else 0x00))
    if rec.chip.state != FAULTED or rec.chip.pc != 128:
        raise AssertionError(f'B1 128-word fallthrough expected FAULTED@128, got state={rec.chip.state} pc={rec.chip.pc}')
    # Exercise FAULT_ena0 and FAULT_ena1 + warm rearm via load_mode=1!
    rec.step(rst_n=1, ena=0, ui_in=0x00, uio_in=0x00)
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
    rec.step(rst_n=1, ena=1, ui_in=0xE1, uio_in=0x3C)  # warm rearm (load_mode=1 while program_ready=1!)
    rec.step(rst_n=1, ena=0, ui_in=0x00, uio_in=0x00)
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)  # resumes from pc=0!

    # B1b. Place LOOP count=1 body=1 at pc=127 (top word of bank 15):
    # loop_start = 128 (0x80) and loop_end = 129 (0x81), toggling bit 7 of loop_start/loop_end,
    # then faulting cleanly on pc=128 (!instruction_valid) and clearing on reset.
    w_top_loop = [0x00000000] * 128
    w_top_loop[0] = 0x60000000 | (31 << 24) | 0   # 0 -> 32
    w_top_loop[32] = 0x60000000 | (31 << 24) | 0  # 32 -> 64
    w_top_loop[64] = 0x60000000 | (31 << 24) | 0  # 64 -> 96
    w_top_loop[96] = 0x60000000 | (30 << 24) | 0  # 96 -> 127
    w_top_loop[127] = 0x60000000 | (1 << 24) | 1  # pc=127: loop_start=128, loop_end=129!
    rec.load_raw_words(w_top_loop, readback_stride=0)
    for _ in range(8):
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
        if rec.chip.state == FAULTED:
            break
    if rec.chip.state != FAULTED or rec.chip.loop_start != 128 or rec.chip.loop_end != 129:
        raise AssertionError(
            f'B1b top-bank loop boundary failed: state={rec.chip.state} '
            f'loop_start={rec.chip.loop_start} loop_end={rec.chip.loop_end}'
        )
    rec.step(rst_n=0, ena=0, ui_in=0x00, uio_in=0x00)

    # B2. Exact WAIT_PIN boundary trio (timeout-1, exact-final-edge, timeout+1) across fault/skip/jump
    #     + LOOP count=0, count=1, count=255 + nested LOOP fault + HALT in LOOP fault + WAIT_PIN aborting LOOP!
    # Subcase B2a: WAIT_PIN exact_final_edge_match (timeout=3, input matches on wait_left==1!)
    w_exact = [
        0xC0000000 | (0 << 27) | (1 << 26) | 3,  # WAIT_PIN pin=0 level=1 timeout=3 on_timeout=fault
        0x00FF_FF_A5,                            # SET value=0xA5 oe=0xFF
        0x80000000,                              # HALT
    ]
    rec.load_raw_words(w_exact, idle=0x00)
    # Remember 2-stage synchronizer! Driving uio_in=1 on edge k makes sampled_inputs[0]=1 on edge k+2!
    # Edge 1: RUN decodes WAIT_PIN (sampled=0) -> WAITING wait_left=3
    # Edge 2: WAITING wait_left=3 (sampled=0) -> wait_left=2  (drive uio_in=1 here so sampled=1 at edge 4!)
    # Edge 3: WAITING wait_left=2 (sampled=0) -> wait_left=1
    # Edge 4: WAITING wait_left=1 (sampled=1 == level!) -> EXACT FINAL EDGE MATCH -> RUN pc=1!
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)  # edge 1
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # edge 2 (metastability captures 1)
    rec.step(rst_n=1, ena=0, ui_in=0x00, uio_in=0x01)  # WAIT_ena0 stall! (sync still shifts 1 -> sampled=1!)
    # Wait: sync runs on clk regardless of ena! Let's re-align without ena=0 for exact_final_edge_match:
    rec.load_raw_words(w_exact, idle=0x00)
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)  # edge 1: decode -> WAITING wait_left=3
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # edge 2: wait_left=3->2; meta<=1, samp<=0
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # edge 3: wait_left=2->1; meta<=1, samp<=1
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # edge 4: wait_left==1 & samp==1 -> exact_final_edge_match!
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # edge 5: SET
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # edge 6: HALT
    if rec.chip.state != HALTED or rec.chip.gpio_value != 0xA5:
        raise AssertionError(f'B2a exact final edge failed: state={rec.chip.state} gpio={rec.chip.gpio_value:#04x}')
    rec.step(rst_n=1, ena=0, ui_in=0x00, uio_in=0x01)  # HALT_ena0
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # HALT_ena1

    # Subcase B2b: timeout-1 (matches at wait_left==2) and timeout+1 (faults at wait_left==1)
    rec.load_raw_words(w_exact, idle=0x00)
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # edge 1: decode -> wait_left=3; meta<=1
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # edge 2: wait_left=3->2; samp<=1
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # edge 3: wait_left=2 & samp==1 -> wait_match!
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # SET
    rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x01)  # HALT
    if rec.chip.state != HALTED:
        raise AssertionError('B2b wait_match failed')

    rec.load_raw_words(w_exact, idle=0x00)
    for _ in range(5):
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
    if rec.chip.state != FAULTED:
        raise AssertionError('B2b timeout_fault failed')

    # Subcase B2c: WAIT_PIN timeout_skip (both timeout=0 and timeout>0) + WAIT_PIN skip inside LOOP -> FAULT!
    w_skip = [
        0xC0000000 | (2 << 27) | (1 << 26) | (1 << 25) | 0,  # pc0: timeout=0 skip -> pc2
        0x80000000,                                          # pc1: skipped
        0xC0000000 | (3 << 27) | (1 << 26) | (1 << 25) | 2,  # pc2: timeout=2 skip -> pc4
        0x80000000,                                          # pc3: skipped
        0x60000000 | (1 << 24) | 2,                          # pc4: LOOP body=1 count=2 end=6
        0xC0000000 | (4 << 27) | (1 << 26) | (1 << 25) | 1,  # pc5: timeout=1 skip inside LOOP -> FAULT!
        0x80000000,
    ]
    rec.load_raw_words(w_skip, idle=0x00)
    for _ in range(10):
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
    if rec.chip.state != FAULTED:
        raise AssertionError('B2c skip-in-loop fault failed')

    # Subcase B2d: LOOP count=0, count=1, count=255 (toggles all loop_remaining bits!), WAIT cycles=0 & cycles=1,
    # WAIT_PIN jump aborting LOOP, plus nested LOOP fault & HALT-in-LOOP fault!
    w_loops = [
        0x60000000 | (1 << 24) | 0,                          # pc0: LOOP count=0 body=1 -> jumps to pc2
        0x80000000,                                          # pc1: skipped
        0x60000000 | (1 << 24) | 1,                          # pc2: LOOP count=1 body=1 end=4
        0x40000000 | 0,                                      # pc3: WAIT cycles=0
        0x60000000 | (1 << 24) | 255,                        # pc4: LOOP count=255 body=1 end=6
        0x0001_01_01,                                        # pc5: SET
        0x40000000 | 1,                                      # pc6: WAIT cycles=1 (wait_left==1 immediate exit)
        0x60000000 | (2 << 24) | 3,                          # pc7: LOOP count=3 body=2 end=10
        0xC0000000 | (5 << 27) | (1 << 26) | (1 << 24) | (11 << 16) | 2,  # pc8: WAIT_PIN jump->11 (aborts LOOP!)
        0x0001_01_00,                                        # pc9
        0x80000000,                                          # pc10
        0x80000000,                                          # pc11: HALT after abort
    ]
    rec.load_raw_words(w_loops, idle=0x00)
    for _ in range(280):
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
        if rec.chip.state == HALTED:
            break
    if rec.chip.state != HALTED or rec.chip.pc != 11:
        raise AssertionError(f'B2d loop/abort failed: state={rec.chip.state} pc={rec.chip.pc}')

    # Nested LOOP fault + HALT-in-LOOP fault + WAIT_PIN timeout=0 skip-in-loop fault
    for bad_body in (
        [0x60000000 | (2 << 24) | 2, 0x60000000 | (1 << 24) | 1, 0x00000000, 0x80000000],  # nested loop
        [0x60000000 | (1 << 24) | 2, 0x80000000, 0x80000000],                                # HALT in loop
        [0x60000000 | (1 << 24) | 2, 0xC0000000 | (1 << 26) | (1 << 25), 0x80000000],        # skip(tmo=0) in loop
        [0x60000000 | (0 << 24) | 2, 0x80000000],                                            # body=0 illegal loop
        [0x60000100 | (1 << 24) | 2, 0x80000000],                                            # reserved bits illegal loop
        [0x40010000, 0x80000000],                                                            # illegal WAIT
        [0x01000000, 0x80000000],                                                            # illegal SET
        [0x80000001],                                                                        # illegal HALT
        [0xC3000000],                                                                        # illegal WAIT_PIN (jump+skip)
        [0xC0010000],                                                                        # illegal WAIT_PIN (dest!=0 no jump)
        [0xA0200041],                                                                        # illegal SHIFT_BURST bit[0]=1 (open-drain rejected!)
        [0xA0200020],                                                                        # illegal SHIFT_BURST period=1
        [0xA0000000],                                                                        # illegal SHIFT_STEP tx==rx
        [0xA0000004],                                                                        # illegal SHIFT_STEP reserved bit
    ):
        rec.load_raw_words(bad_body, idle=0x00, readback_stride=0)
        for _ in range(5):
            rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
            if rec.chip.state == FAULTED:
                break
        if rec.chip.state != FAULTED:
            raise AssertionError(f'Expected FAULTED for illegal word {bad_body[0]:#010x}')

    # B3. All shift modes + consecutive SHIFT_BURST (toggles shift_tx_slot 0->1->0!)
    #     + DRIVE/SAMPLE delay=0 & delay=1 & delay>1 + all 8 TX/RX pins + open-drain 0/1 + HALT in shift fault!
    # Consecutive SHIFT_BURST (MSB and LSB)
    w_burst = [
        0xA0000000 | (1 << 28) | (7 << 25) | (6 << 22) | (1 << 21) | (2 << 5),  # MSB burst tx=7 rx=6 p=2 (slot 0->1)
        0xA0000000 | (0 << 28) | (5 << 25) | (4 << 22) | (1 << 21) | (3 << 5),  # LSB burst tx=5 rx=4 p=3 (slot 1->0)
        0x80000000,
    ]
    rec.load_raw_words(w_burst, tx0=0xA5, tx1=0x5A, idle=0xFF)
    for cyc in range(60):
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(0xFF if (cyc & 1) else 0x00))
        if rec.chip.state == HALTED:
            break
    if rec.chip.state != HALTED:
        raise AssertionError('B3 consecutive SHIFT_BURST did not HALT')

    # Full 8-step SHIFT_STEP in LSB & MSB, both push-pull and open-drain, toggling all rx_result & tx bits
    for order_bit, tx_p, rx_p, od, tx_val in (
        (0, 0, 1, 0, 0xAA),
        (1, 2, 3, 1, 0x55),
        (0, 4, 5, 1, 0xFF),
        (1, 6, 7, 0, 0x00),
    ):
        step_word = 0xA0000000 | (order_bit << 28) | (tx_p << 25) | (rx_p << 22) | (od & 1)
        rec.load_raw_words([step_word] * 8 + [0x80000000], tx0=tx_val, tx1=~tx_val & 0xFF, idle=0x55)
        for cyc in range(15):
            rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(0xFF if (cyc % 2 == 0) else 0x00))
            if rec.chip.state == HALTED:
                break
        if rec.chip.state != HALTED:
            raise AssertionError('B3 SHIFT_STEP chain did not HALT')

    # DRIVE -> SAMPLE with delay=0 (immediate capture_phase_sample on all 8 bits, LSB & MSB!)
    for order_bit, tx_p, rx_p, od, pay in ((1, 3, 2, 0, 0), (0, 1, 0, 1, 1)):
        aux_mask = 0xFF & ~((1 << tx_p) | (1 << rx_p))
        drv = 0xA0000000 | (order_bit << 28) | (tx_p << 25) | (rx_p << 22) | (1 << 19) | (aux_mask << 11) | (0xAA << 3) | (pay << 1) | od
        smp = 0xA0000000 | (order_bit << 28) | (tx_p << 25) | (rx_p << 22) | (2 << 19) | (0 << 3)  # delay=0!
        prog = [0x60000000 | (2 << 24) | 8, drv, smp, 0x80000000]
        rec.load_raw_words(prog, tx0=0x5A, tx1=0xA5, idle=0xFF)
        for cyc in range(30):
            rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(0xFF if (cyc & 1) else 0x00))
            if rec.chip.state == HALTED:
                break
        if rec.chip.state != HALTED:
            raise AssertionError('B3 DRIVE/SAMPLE delay=0 failed')

    # DRIVE -> SAMPLE illegal sequences (double DRIVE, SAMPLE without DRIVE, config mismatch,
    # aux_mask collision, HALT during shift_active, SHIFT_STEP during phase_active, SHIFT_STEP config mismatch)
    drv_ok = 0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (1 << 19) | (0xFC << 11) | (0x54 << 3)
    smp_bad_cfg = 0xA0000000 | (0 << 28) | (0 << 25) | (1 << 22) | (2 << 19) | (0 << 3)
    step_ok = 0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22)
    step_bad_cfg = 0xA0000000 | (0 << 28) | (0 << 25) | (1 << 22)
    for bad_seq in (
        [drv_ok, drv_ok],                                                         # double DRIVE while phase_prepared
        [0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (2 << 19)],             # SAMPLE without DRIVE
        [drv_ok, smp_bad_cfg],                                                    # SAMPLE config mismatch
        [0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (1 << 19) | (0x01 << 11)],  # DRIVE aux collision
        [0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (1 << 19) | 0x04],      # DRIVE reserved bit[2]=1
        [drv_ok, 0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (2 << 19) | 1], # SAMPLE reserved bit[0]=1
        [drv_ok, step_ok],                                                        # SHIFT_STEP during phase_active
        [step_ok, drv_ok],                                                        # DRIVE during non-phase shift
        [step_ok, step_bad_cfg],                                                  # SHIFT_STEP config mismatch
        [step_ok, 0x80000000],                                                    # HALT during shift_active
    ):
        rec.load_raw_words(bad_seq, readback_stride=0)
        for _ in range(5):
            rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
            if rec.chip.state == FAULTED:
                break
        if rec.chip.state != FAULTED:
            raise AssertionError(f'B3 expected FAULTED for bad shift sequence {[hex(x) for x in bad_seq]}')

    # B4. Toggle all 16 bits of wait_left[15:0], shift_period[15:0], wait_failure_pc[7:0],
    #     wait_pin[2:0], wait_level, and wait_timeout_* using rapid early-match / reset / warm-rearm!
    for big_val in (0xFFFF, 0xAAAA, 0x5555, 0x0002):
        # Toggle wait_left via WAIT + reset
        rec.load_raw_words([0x40000000 | big_val, 0x80000000], readback_stride=0)
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
        rec.step(rst_n=1, ena=0, ui_in=0x00, uio_in=0x00)  # WAIT_ena0
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)  # WAIT_ena1
        rec.step(rst_n=0, ena=0, ui_in=0x00, uio_in=0x00)  # reset clears wait_left back to 0!

        # Toggle shift_period via SHIFT_BURST + reset
        rec.load_raw_words([0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (1 << 21) | (big_val << 5)], readback_stride=0)
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
        rec.step(rst_n=0, ena=0, ui_in=0x00, uio_in=0x00)

    # Toggle wait_failure_pc[7:0] across 0xFF, 0xAA, 0x55, 0x00 and wait_pin across 0..7 & both levels
    for pin_i in range(8):
        lvl = pin_i & 1
        dest = (0xFF, 0xAA, 0x55, 0x00, 0x0F, 0xF0, 0x33, 0xCC)[pin_i]
        w_wp = [0xC0000000 | (pin_i << 27) | (lvl << 26) | (1 << 24) | (dest << 16) | 1, 0x80000000]
        rec.load_raw_words(w_wp, idle=(0x00 if lvl else 0xFF), readback_stride=0)
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(0x00 if lvl else 0xFF))
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(0x00 if lvl else 0xFF))
        rec.step(rst_n=1, ena=1, ui_in=0x00, uio_in=(0x00 if lvl else 0xFF))

    manifest.append({
        'section': 'targeted_closure',
        'name': 'architectural_and_toggle_closure_suite',
        'edges': rec.total_edges - start_edges,
    })


# ---------------------------------------------------------------------------
# Section C: Constrained-Random Full-ISA Fuzzer (240+ seeded programs)
# ---------------------------------------------------------------------------
def gen_constrained_random_word(rng: random.Random, pc: int, length: int) -> int:
    """Generate a rich mix of valid full-ISA words and deliberate illegal/boundary words."""
    kind = rng.randrange(13)
    if kind == 0:  # SET
        return (rng.randrange(256) << 16) | (rng.randrange(256) << 8) | rng.randrange(256)
    if kind == 1:  # WAIT (0..8)
        return 0x40000000 | rng.randrange(9)
    if kind == 2:  # HALT
        return 0x80000000
    if kind == 3:  # LOOP (count 0, 1, 2, 3, 4)
        max_body = min(31, max(1, length - pc - 2))
        body = rng.randint(1, max_body) if pc + 2 < length else 1
        count = rng.choice([0, 0, 1, 2, 3, 4])
        return 0x60000000 | (body << 24) | count
    if kind == 4:  # WAIT_PIN fault/skip/jump
        pin = rng.randrange(8)
        lvl = rng.randrange(2)
        tmo = rng.randrange(6)
        mode = rng.randrange(3)
        w = 0xC0000000 | (pin << 27) | (lvl << 26) | tmo
        if mode == 1:
            w |= 1 << 25
        elif mode == 2:
            dest = rng.randrange(max(1, length))
            w |= (1 << 24) | (dest << 16)
        return w
    if kind == 5:  # SHIFT_STEP (MSB/LSB, push_pull/open_drain, TX0/TX1)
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
    if kind == 9:  # Canonical DRIVE on pin 0/1 (increases hit rate of multi-bit chains)
        aux_mask = rng.randrange(256) & ~0x03
        return 0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (1 << 19) | (aux_mask << 11) | (rng.randrange(256) << 3) | rng.randrange(4)
    if kind == 10:  # Canonical SAMPLE on pin 0/1
        return 0xA0000000 | (1 << 28) | (0 << 25) | (1 << 22) | (2 << 19) | (rng.randrange(4) << 3)
    if kind == 11:  # Canonical SHIFT_STEP on pin 2/3
        return 0xA0000000 | (0 << 28) | (2 << 25) | (3 << 22) | rng.randrange(4)
    # kind == 12: arbitrary 32-bit word (illegal/reserved fuzzing!)
    return rng.getrandbits(32)


def _run_random_isa_corpus(
    rec: TraceRecorder,
    master_rng: random.Random,
    *,
    num_programs: int,
    steps_per_program: int,
    manifest: list[dict[str, Any]],
) -> dict[str, Any]:
    start_edges = rec.total_edges
    seeds = []
    for prog_idx in range(num_programs):
        sub_seed = master_rng.getrandbits(32)
        seeds.append(sub_seed)
        rng = random.Random(sub_seed)
        if prog_idx < 16:
            # Force span across every single bank 0..15 (lengths 8..128)
            length = (prog_idx + 1) * 8
        elif prog_idx < 32:
            length = rng.choice([1, 2, 3, 7, 8, 9, 16, 31, 32, 33, 64, 96, 127, 128])
        else:
            length = rng.randint(2, 40)

        words = [gen_constrained_random_word(rng, pc, length) for pc in range(length)]
        commit_len = rng.choice([0, 129]) if (prog_idx % 40 == 39) else length
        tx0 = rng.randrange(256)
        tx1 = rng.randrange(256)
        idle = rng.randrange(256)
        rb_stride = max(1, (length * 4) // 8)
        rec.load_raw_words(words, tx0=tx0, tx1=tx1, idle=idle, commit_length=commit_len, readback_stride=rb_stride)

        for step_i in range(steps_per_program):
            if step_i == steps_per_program // 2 and (prog_idx % 5 == 0):
                # Warm rearm via load_mode=1 updating TX0/TX1 without reloading SRAM
                reg_sel = 0xE1 if (prog_idx & 1) else 0xE4
                rec.step(rst_n=1, ena=1, ui_in=reg_sel, uio_in=rng.randrange(256))
                continue
            if step_i == (steps_per_program * 4) // 5 and (prog_idx % 9 == 0):
                # Mid-flight synchronous reset abort
                rec.step(rst_n=0, ena=rng.randrange(2), ui_in=0x00, uio_in=rng.randrange(256))
                continue
            ena = 0 if rng.randrange(7) == 0 else 1
            ui_in = (0x60 | rng.choice([1, 2, 3, 4, 5, 6, 7])) if (step_i % 19 == 18) else 0x00
            rec.step(rst_n=1, ena=ena, ui_in=ui_in, uio_in=rng.randrange(256))

    summary = {
        'section': 'random_full_isa',
        'name': f'constrained_random_isa_{num_programs}_programs',
        'num_programs': num_programs,
        'steps_per_program': steps_per_program,
        'edges': rec.total_edges - start_edges,
        'seed_sha256': hashlib.sha256(json.dumps(seeds).encode('utf-8')).hexdigest(),
        'first_10_seeds': seeds[:10],
    }
    manifest.append(summary)
    return summary


# ---------------------------------------------------------------------------
# Public Entrypoint
# ---------------------------------------------------------------------------
def generate_corpus(
    *,
    seed: int = DEFAULT_SEED,
    num_random_programs: int = 240,
    steps_per_program: int = 90,
    trace_path: Path | None = None,
    require_full_covergroups: bool = True,
) -> dict[str, Any]:
    """Generate the full deterministic stimulus corpus on Od128Chip and track covergroups."""
    t0 = time.monotonic()
    rng = random.Random(seed)
    rec = TraceRecorder(trace_path=trace_path)
    manifest: list[dict[str, Any]] = []
    try:
        _run_i2c_adversarial(rec, rng, manifest)
        _run_spi_host_and_target(rec, rng, manifest)
        _run_uart_adversarial(rec, rng, manifest)
        _run_manchester_adversarial(rec, rng, manifest)
        _run_additional_v1_protocols(rec, rng, manifest)
        _run_targeted_architectural_closure(rec, manifest)
        random_info = _run_random_isa_corpus(
            rec,
            rng,
            num_programs=num_random_programs,
            steps_per_program=steps_per_program,
            manifest=manifest,
        )
    finally:
        rec.close()

    cov_report = rec.cov.assert_all_mandatory_hit() if require_full_covergroups else rec.cov.summary()
    elapsed = round(time.monotonic() - t0, 4)
    return {
        'schema': 'protocol-emulator-dv-fuzzer-corpus-v1',
        'master_seed': seed,
        'master_seed_hex': f'0x{seed:08x}',
        'num_random_programs': num_random_programs,
        'steps_per_program': steps_per_program,
        'total_edges': rec.total_edges,
        'trace_sha256': rec.hasher.hexdigest(),
        'elapsed_seconds': elapsed,
        'random_isa': random_info,
        'functional_coverage': cov_report,
        'scenario_count': len(manifest),
        'scenarios': manifest,
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=lambda s: int(s, 0), default=DEFAULT_SEED)
    parser.add_argument('--random-programs', type=int, default=240)
    parser.add_argument('--steps-per-program', type=int, default=90)
    parser.add_argument('--trace-out', type=Path, default=None)
    parser.add_argument('--summary-out', type=Path, default=None)
    args = parser.parse_args()

    res = generate_corpus(
        seed=args.seed,
        num_random_programs=args.random_programs,
        steps_per_program=args.steps_per_program,
        trace_path=args.trace_out,
    )
    if args.summary_out is not None:
        args.summary_out.parent.mkdir(parents=True, exist_ok=True)
        args.summary_out.write_text(json.dumps(res, indent=2, sort_keys=True) + '\n', encoding='utf-8', newline='\n')
    fc = res['functional_coverage']
    print(
        f"PASS_FUZZER_CORPUS edges={res['total_edges']} "
        f"bins={fc['total_bins_hit']}/{fc['total_bins']} ({fc['overall_coverage_pct']}%) "
        f"trace_sha256={res['trace_sha256'][:16]}... elapsed={res['elapsed_seconds']}s"
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
