# SPDX-License-Identifier: Apache-2.0
"""Independent wire-level protocol oracles and behavioral targets for Path 1.

None of these checkers inspect internal DUT PC, opcodes, or shift registers:
they evaluate only public pin trajectories (uio_in, uio_out, uio_oe, uo_out)
and public runtime-register readback.
"""
from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# 1. WS2812B / NeoPixel independent pulse-width decoder (50 MHz = 20 ns/clock)
# ---------------------------------------------------------------------------
# WS2812B datasheet nominal envelope (20 ns/clock at 50 MHz):
#   T0H = 400 ns +/- 150 ns -> 13..27 clocks (exact design target: 20 clocks)
#   T1H = 800 ns +/- 150 ns -> 33..47 clocks (exact design target: 40 clocks)
#   T_bit = 1,250 ns +/- 150 ns -> 55..70 clocks (62 clocks; 63 on byte boundary)
#   T_reset >= 50 us -> >= 2,500 clocks continuous driven LOW before release.
WS_T0H_MIN, WS_T0H_MAX = 13, 27
WS_T1H_MIN, WS_T1H_MAX = 33, 47
WS_BIT_MIN, WS_BIT_MAX = 55, 70
WS_RESET_MIN = 2500


def decode_ws2812b(rows: list[dict], expected_bytes: tuple[int, int]) -> dict:
    """Decode a WS2812B trace strictly from uio_out[0] and uio_oe[0]."""
    errors: list[dict] = []
    # Find driven HIGH pulses while uio_oe[0] == 1
    pulses: list[dict] = []
    in_high = False
    high_start = 0
    release_edge = None

    for idx, row in enumerate(rows):
        edge = row['edge']
        oe0 = row['oe'] & 1
        out0 = row['out'] & 1
        if row['oe'] & ~1:
            errors.append({'kind': 'unexpected_pin_drive', 'edge': edge, 'oe': row['oe']})
        if not in_high and oe0 and out0:
            in_high = True
            high_start = edge
        elif in_high and (not oe0 or not out0):
            pulses.append({'start': high_start, 'end': edge, 'high_clocks': edge - high_start})
            in_high = False
            if not oe0:
                errors.append({'kind': 'released_mid_pulse', 'edge': edge})
        if release_edge is None and pulses and not oe0:
            release_edge = edge

    if in_high:
        errors.append({'kind': 'unterminated_high_pulse', 'edge': rows[-1]['edge']})

    expected_bits = len(expected_bytes) * 8
    if len(pulses) != expected_bits:
        errors.append({'kind': 'pulse_count', 'expected': expected_bits, 'actual': len(pulses)})

    decoded_bits: list[int] = []
    for i, pulse in enumerate(pulses):
        hi = pulse['high_clocks']
        if WS_T0H_MIN <= hi <= WS_T0H_MAX:
            bit = 0
        elif WS_T1H_MIN <= hi <= WS_T1H_MAX:
            bit = 1
        else:
            bit = -1
            errors.append({'kind': 'high_width_out_of_spec', 'bit': i, 'clocks': hi, 'start': pulse['start']})
        decoded_bits.append(bit)
        if i + 1 < len(pulses):
            period = pulses[i + 1]['start'] - pulse['start']
            if not (WS_BIT_MIN <= period <= WS_BIT_MAX):
                errors.append({'kind': 'bit_period_out_of_spec', 'bit': i, 'clocks': period})

    # Verify continuous driven LOW latch >= 50 us after final falling edge before release
    reset_low_clocks = 0
    if pulses:
        last_fall = pulses[-1]['end']
        for row in rows:
            if row['edge'] < last_fall:
                continue
            if (row['oe'] & 1) and ((row['out'] & 1) == 0):
                reset_low_clocks += 1
            else:
                break
        if reset_low_clocks < WS_RESET_MIN:
            errors.append({'kind': 'reset_latch_too_short', 'clocks': reset_low_clocks, 'min_clocks': WS_RESET_MIN})

    # Verify final HALT status (0b10_1_xxxxx => state=Halted, ready=1) and released DIN
    last = rows[-1]
    if (last['status'] >> 5) != 0b101:
        errors.append({'kind': 'not_halted', 'status': last['status']})
    if last['oe'] != 0:
        errors.append({'kind': 'pin_not_released_at_halt', 'oe': last['oe']})

    decoded_bytes: list[int] = []
    if len(decoded_bits) == expected_bits and -1 not in decoded_bits:
        for b in range(len(expected_bytes)):
            val = 0
            for j in range(8):
                val = (val << 1) | decoded_bits[b * 8 + j]
            decoded_bytes.append(val)
        if tuple(decoded_bytes) != expected_bytes:
            errors.append({'kind': 'payload_mismatch', 'expected': list(expected_bytes), 'actual': decoded_bytes})

    return {
        'accepted': not errors,
        'errors': errors,
        'pulse_count': len(pulses),
        'decoded_bytes': decoded_bytes,
        'high_clocks': [p['high_clocks'] for p in pulses],
        'reset_low_clocks': reset_low_clocks,
    }


# ---------------------------------------------------------------------------
# 2. IEEE 1149.1 16-state JTAG TAP target model & wire-level oracle
# ---------------------------------------------------------------------------
TAP_NEXT = {
    'TEST_LOGIC_RESET': ('RUN_TEST_IDLE', 'TEST_LOGIC_RESET'),
    'RUN_TEST_IDLE': ('RUN_TEST_IDLE', 'SELECT_DR_SCAN'),
    'SELECT_DR_SCAN': ('CAPTURE_DR', 'SELECT_IR_SCAN'),
    'CAPTURE_DR': ('SHIFT_DR', 'EXIT1_DR'),
    'SHIFT_DR': ('SHIFT_DR', 'EXIT1_DR'),
    'EXIT1_DR': ('PAUSE_DR', 'UPDATE_DR'),
    'PAUSE_DR': ('PAUSE_DR', 'EXIT2_DR'),
    'EXIT2_DR': ('SHIFT_DR', 'UPDATE_DR'),
    'UPDATE_DR': ('RUN_TEST_IDLE', 'SELECT_DR_SCAN'),
    'SELECT_IR_SCAN': ('CAPTURE_IR', 'TEST_LOGIC_RESET'),
    'CAPTURE_IR': ('SHIFT_IR', 'EXIT1_IR'),
    'SHIFT_IR': ('SHIFT_IR', 'EXIT1_IR'),
    'EXIT1_IR': ('PAUSE_IR', 'UPDATE_IR'),
    'PAUSE_IR': ('PAUSE_IR', 'EXIT2_IR'),
    'EXIT2_IR': ('SHIFT_IR', 'UPDATE_IR'),
    'UPDATE_IR': ('RUN_TEST_IDLE', 'SELECT_DR_SCAN'),
}


@dataclass
class JtagTapTarget:
    """Independent IEEE 1149.1 16-state TAP target with 8-bit IR, IDCODE, SCRATCH, and BYPASS."""
    idcode: int = 0x5A
    scratch: int = 0xC3
    state: str = 'RUN_TEST_IDLE'  # Start deliberately non-TLR to verify 5x TMS=1 reset!
    ir: int = 0x01
    ir_shift: int = 0x01
    dr_shift: int = 0x00
    tdo: int = 0
    prev_tck: int = 0
    states_visited: list[str] = field(default_factory=list)
    ir_updates: list[int] = field(default_factory=list)
    dr_updates: list[tuple[int, int]] = field(default_factory=list)
    setup_errors: list[dict] = field(default_factory=list)
    prev_tdi: int = 0
    prev_tms: int = 0

    def _selected_dr_capture(self) -> int:
        if self.ir == 0x01:
            return self.idcode
        if self.ir == 0x02:
            return self.scratch
        return 0x00  # BYPASS / unknown

    def step(self, edge: int, tck: int, tms: int, tdi: int) -> int:
        """Advance TAP on observed pin levels; return driven TDO bit (0/1)."""
        # Rising TCK: sample TMS/TDI, update TAP state & internal shift registers; TDO holds!
        if self.prev_tck == 0 and tck == 1:
            if (tms != self.prev_tms) or (tdi != self.prev_tdi):
                self.setup_errors.append({'kind': 'tdi_tms_changed_on_rising_tck', 'edge': edge})
            cur = self.state
            if cur == 'CAPTURE_IR':
                self.ir_shift = 0x01  # IEEE 1149.1 mandatory LSB=01 capture
            elif cur == 'SHIFT_IR':
                self.ir_shift = ((tdi & 1) << 7) | (self.ir_shift >> 1)
            elif cur == 'CAPTURE_DR':
                self.dr_shift = self._selected_dr_capture()
            elif cur == 'SHIFT_DR':
                self.dr_shift = ((tdi & 1) << 7) | (self.dr_shift >> 1)
            nxt = TAP_NEXT[cur][tms & 1]
            self.state = nxt
            self.states_visited.append(nxt)
            if nxt == 'TEST_LOGIC_RESET':
                self.ir = 0x01
        # Falling TCK: update TDO and execute Update-IR / Update-DR latches (IEEE 1149.1)
        elif self.prev_tck == 1 and tck == 0:
            if self.state == 'UPDATE_IR':
                self.ir = self.ir_shift
                self.ir_updates.append(self.ir)
            elif self.state == 'UPDATE_DR':
                if self.ir == 0x02:
                    self.scratch = self.dr_shift
                self.dr_updates.append((self.ir, self.dr_shift))
            if self.state == 'SHIFT_IR':
                self.tdo = self.ir_shift & 1
            elif self.state == 'SHIFT_DR':
                self.tdo = self.dr_shift & 1
            else:
                self.tdo = 0

        self.prev_tck = tck
        self.prev_tms = tms
        self.prev_tdi = tdi
        return self.tdo


def assess_jtag(rows: list[dict], target: JtagTapTarget, *, expected_ir: int,
                expected_dr_in: int, expected_dr_out: int, rx_byte: int, rx_valid: int) -> dict:
    """Validate observed JTAG wire execution, TAP transitions, and captured TDO byte."""
    errors = list(target.setup_errors)
    # TDO (bit 1) must NEVER be driven by the ASIC
    for row in rows:
        if row['oe'] & 0x02:
            errors.append({'kind': 'tdo_pin_driven_by_controller', 'edge': row['edge'], 'oe': row['oe']})
            break
    required_sequence = [
        'TEST_LOGIC_RESET', 'RUN_TEST_IDLE', 'CAPTURE_IR', 'SHIFT_IR',
        'EXIT1_IR', 'UPDATE_IR', 'CAPTURE_DR', 'SHIFT_DR', 'EXIT1_DR', 'UPDATE_DR', 'RUN_TEST_IDLE',
    ]
    pos = 0
    for st in target.states_visited:
        if pos < len(required_sequence) and st == required_sequence[pos]:
            pos += 1
    if pos != len(required_sequence):
        errors.append({'kind': 'missing_tap_transition', 'reached': required_sequence[:pos],
                       'missing': required_sequence[pos:]})
    if target.ir_updates != [expected_ir]:
        errors.append({'kind': 'ir_mismatch', 'expected': [expected_ir], 'actual': target.ir_updates})
    if target.dr_updates != [(expected_ir, expected_dr_in)]:
        errors.append({'kind': 'dr_write_mismatch', 'expected': [(expected_ir, expected_dr_in)],
                       'actual': target.dr_updates})
    if rx_valid != 1 or rx_byte != expected_dr_out:
        errors.append({'kind': 'tdo_capture_mismatch', 'expected_rx': expected_dr_out,
                       'actual_rx': rx_byte, 'rx_valid': rx_valid})
    last = rows[-1]
    if (last['status'] >> 5) != 0b101:
        errors.append({'kind': 'not_halted', 'status': last['status']})
    if last['oe'] != 0:
        errors.append({'kind': 'pins_not_released_at_halt', 'oe': last['oe']})
    return {
        'accepted': not errors,
        'errors': errors,
        'ir_updates': target.ir_updates,
        'dr_updates': target.dr_updates,
        'rx_byte': rx_byte,
        'rx_valid': rx_valid,
        'final_tap_state': target.state,
    }


# ---------------------------------------------------------------------------
# 3. PS/2 device-to-host waveform generator & independent frame/parity oracle
# ---------------------------------------------------------------------------
def odd_parity_bit(byte: int) -> int:
    """Return PS/2 odd-parity bit so (popcount(byte) + parity) is odd."""
    return 0 if (bin(byte & 0xFF).count('1') % 2 == 1) else 1


def ps2_frame_bits(byte: int, *, start: int = 0, parity: int | None = None, stop: int = 1) -> list[int]:
    """Build 11-bit PS/2 frame: [start, d0..d7 (LSB-first), parity, stop]."""
    p = odd_parity_bit(byte) if parity is None else (parity & 1)
    return [start & 1, *((byte >> i) & 1 for i in range(8)), p, stop & 1]


def build_ps2_waveform(byte: int, *, start: int = 0, parity: int | None = None, stop: int = 1,
                       idle_lead: int = 40, half_clocks: int = 60, setup_clocks: int = 15,
                       stall_after_bits: int | None = None) -> list[tuple[int, int]]:
    """Return per-edge (clk, data) pairs for an externally clocked PS/2 device."""
    bits = ps2_frame_bits(byte, start=start, parity=parity, stop=stop)
    if stall_after_bits is not None:
        bits = bits[:stall_after_bits]
    seq: list[tuple[int, int]] = [(1, 1)] * idle_lead
    for bit in bits:
        # Device puts DATA on wire >= setup_clocks before pulling CLK low, holds across low phase.
        seq.extend([(1, bit)] * setup_clocks)
        seq.extend([(0, bit)] * half_clocks)
        seq.extend([(1, bit)] * max(1, half_clocks - setup_clocks))
    seq.extend([(1, 1)] * idle_lead)
    return seq


def assess_ps2(rows: list[dict], *, expected_byte: int, expect_chip_ok: bool,
               expect_host_valid: bool, rx_byte: int, rx_valid: int) -> dict:
    """Check PS/2 open-drain bus safety, chip status pins, and host odd-parity acceptance."""
    errors: list[dict] = []
    for row in rows:
        if row['oe'] & 0x07:
            errors.append({'kind': 'bus_pin_driven_during_rx', 'edge': row['edge'], 'oe': row['oe']})
            break
    last = rows[-1]
    if (last['status'] >> 5) != 0b101:
        errors.append({'kind': 'not_halted', 'status': last['status']})
    frame_ok = (last['out'] >> 3) & 1
    parity_pin = (last['out'] >> 4) & 1
    frame_err = (last['out'] >> 5) & 1

    if bool(frame_ok) != expect_chip_ok:
        errors.append({'kind': 'frame_ok_mismatch', 'expected': expect_chip_ok, 'actual': bool(frame_ok)})
    if bool(frame_err) != (not expect_chip_ok):
        errors.append({'kind': 'frame_err_mismatch', 'expected': not expect_chip_ok, 'actual': bool(frame_err)})

    host_valid = False
    if frame_ok and not frame_err and rx_valid == 1:
        host_valid = ((bin(rx_byte).count('1') + parity_pin) % 2) == 1
        if rx_byte != expected_byte:
            errors.append({'kind': 'scancode_mismatch', 'expected': expected_byte, 'actual': rx_byte})

    if host_valid != expect_host_valid:
        errors.append({'kind': 'host_acceptance_mismatch', 'expected': expect_host_valid,
                       'actual': host_valid, 'parity_pin': parity_pin, 'rx_byte': rx_byte})

    return {
        'accepted': not errors,
        'errors': errors,
        'frame_ok': bool(frame_ok),
        'frame_err': bool(frame_err),
        'parity_pin': parity_pin,
        'rx_byte': rx_byte,
        'rx_valid': rx_valid,
        'host_valid': host_valid,
    }
