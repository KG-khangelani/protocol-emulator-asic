# SPDX-License-Identifier: Apache-2.0
"""Independent wire-level G.E. Thomas Manchester TX decoder and CDR RX stimulus/oracle.

Neither oracle inspects internal DUT PC, opcodes, or shift registers: they score only
public pin trajectories (uio_in, uio_out, uio_oe, uo_out) and runtime register readback.
"""
from __future__ import annotations

NOMINAL_HALF = 25
STRICT_HALF_TOL = 0  # Zero-skew requirement: every half-bit must equal exact H=25 clocks.


def _extract_wire(rows: list[dict], pin: int = 0) -> list[int]:
    """Return observed single-wire levels from public pin rows (0 when released/pulled low)."""
    mask = 1 << pin
    return [1 if ((r['oe'] & mask) and (r['out'] & mask)) else 0 for r in rows]


def decode_manchester_tx(rows: list[dict], expected_byte: int, *,
                         nominal_half: int = NOMINAL_HALF,
                         half_tol: int = STRICT_HALF_TOL) -> dict:
    """Decode a G.E. Thomas Manchester frame purely from uio_out[0] and uio_oe[0].

    Frame contract:
      - Only pin 0 may ever be driven (uio_oe & ~1 == 0).
      - Leading idle LOW while driven, then Sync [1, 0] = HIGH(H), LOW(2H), HIGH(H).
      - 8 MSB-first G.E. Thomas Manchester data bits:
          bit 0 = LOW(H) followed by HIGH(H)
          bit 1 = HIGH(H) followed by LOW(H)
      - Every half-bit duration is verified within nominal_half +/- half_tol.
      - Trailing idle LOW(H), clean release (oe == 0), and HALT status.
    """
    errors: list[dict] = []
    for row in rows:
        if row['oe'] & ~1:
            errors.append({'kind': 'unexpected_pin_drive', 'edge': row['edge'], 'oe': row['oe']})
            break

    wire = _extract_wire(rows, pin=0)
    edges_idx = [row['edge'] for row in rows]

    # Locate first driven HIGH (start of Sync bit 0)
    sync_start = None
    for i, level in enumerate(wire):
        if level == 1:
            sync_start = i
            break

    if sync_start is None:
        errors.append({'kind': 'no_transmission_detected'})
        return {'accepted': False, 'errors': errors, 'decoded_byte': None,
                'sync_widths': [], 'half_bit_widths': []}

    # Build run-length segments of driven wire levels starting at sync_start while oe[0]==1
    driven_end = sync_start
    while driven_end < len(rows) and (rows[driven_end]['oe'] & 1):
        driven_end += 1

    # Measure exact run lengths inside the driven frame
    runs: list[tuple[int, int, int]] = []  # (level, start_index, length)
    idx = sync_start
    while idx < driven_end:
        lvl = wire[idx]
        start = idx
        while idx < driven_end and wire[idx] == lvl:
            idx += 1
        runs.append((lvl, start, idx - start))

    # Verify Sync/SFD [1, 0]: first two runs MUST be HIGH(H) and LOW(2H), followed by HIGH >= H
    sync_widths: list[int] = []
    if len(runs) < 3:
        errors.append({'kind': 'truncated_sync', 'run_count': len(runs)})
    else:
        lvl0, _, w0 = runs[0]
        lvl1, _, w1 = runs[1]
        lvl2, _, w2 = runs[2]
        sync_widths = [w0, w1, min(w2, nominal_half)]
        if lvl0 != 1 or abs(w0 - nominal_half) > half_tol:
            errors.append({'kind': 'sync_bit0_high_bad', 'level': lvl0, 'clocks': w0, 'expected': nominal_half})
        if lvl1 != 0 or abs(w1 - 2 * nominal_half) > half_tol:
            errors.append({'kind': 'sync_low_2h_bad', 'level': lvl1, 'clocks': w1, 'expected': 2 * nominal_half})
        if lvl2 != 1 or w2 < nominal_half - half_tol:
            errors.append({'kind': 'sync_bit1_high_bad', 'level': lvl2, 'clocks': w2, 'min_expected': nominal_half})

    # Verify 8 data bits starting at sync_start + 4 * nominal_half
    data_start = sync_start + 4 * nominal_half
    decoded_bits: list[int] = []
    half_bit_widths: list[tuple[int, int]] = []
    for bit_idx in range(8):
        b_start = data_start + bit_idx * 2 * nominal_half
        b_mid = b_start + nominal_half
        b_end = b_start + 2 * nominal_half
        if b_end > driven_end:
            errors.append({'kind': 'truncated_data_bit', 'bit': bit_idx, 'needed_index': b_end, 'driven_end': driven_end})
            break
        first_half = wire[b_start:b_mid]
        second_half = wire[b_mid:b_end]
        # Every sample inside first_half must be uniform, every sample inside second_half uniform,
        # and the two halves MUST be exact complements (mandatory mid-bit transition at exact edge b_mid).
        if len(set(first_half)) != 1:
            errors.append({'kind': 'non_uniform_first_half', 'bit': bit_idx,
                           'edge': edges_idx[b_start], 'samples': first_half})
        if len(set(second_half)) != 1:
            errors.append({'kind': 'non_uniform_second_half', 'bit': bit_idx,
                           'edge': edges_idx[b_mid], 'samples': second_half})
        lvl_first = first_half[0]
        lvl_second = second_half[0]
        if lvl_first == lvl_second:
            errors.append({'kind': 'manchester_coding_violation', 'bit': bit_idx,
                           'edge': edges_idx[b_mid], 'level': lvl_first})
        else:
            # G.E. Thomas: first half == bit value (0 => 0->1, 1 => 1->0)
            decoded_bits.append(lvl_first)
            half_bit_widths.append((len(first_half), len(second_half)))

    # Verify trailing idle LOW(H) before release
    epilogue_start = data_start + 16 * nominal_half
    epilogue_low = 0
    for i in range(epilogue_start, driven_end):
        if wire[i] == 0:
            epilogue_low += 1
        else:
            errors.append({'kind': 'nonzero_epilogue_idle', 'edge': edges_idx[i]})
            break
    if epilogue_low < nominal_half - half_tol:
        errors.append({'kind': 'short_epilogue_idle', 'clocks': epilogue_low, 'expected': nominal_half})

    # Verify terminal HALT and released pin
    last = rows[-1]
    if (last['status'] >> 5) != 0b101:
        errors.append({'kind': 'not_halted', 'status': last['status']})
    if last['oe'] != 0:
        errors.append({'kind': 'pin_not_released_at_halt', 'oe': last['oe']})

    decoded_byte = None
    if len(decoded_bits) == 8:
        val = 0
        for b in decoded_bits:
            val = (val << 1) | b
        decoded_byte = val
        if decoded_byte != (expected_byte & 0xFF):
            errors.append({'kind': 'payload_mismatch', 'expected': expected_byte & 0xFF, 'actual': decoded_byte})

    return {
        'accepted': not errors,
        'errors': errors,
        'decoded_byte': decoded_byte,
        'sync_widths': sync_widths,
        'half_bit_widths': half_bit_widths,
        'epilogue_low_clocks': epilogue_low,
        'wire_levels': wire,
    }


def build_manchester_waveform(byte: int, *, half_clocks: int = NOMINAL_HALF,
                              idle_lead: int = 30, idle_tail: int = 40,
                              omit_sfd: bool = False,
                              violate_bit: int | None = None) -> list[int]:
    """Generate a single-wire G.E. Thomas Manchester stimulus sequence (MSB-first).

    violate_bit: 0..7 (0 = MSB, 7 = LSB) holds the bit's first-half level constant
    across both halves, injecting a deliberate Manchester coding violation.
    """
    seq: list[int] = [0] * idle_lead
    # Sync bit 0 (1: HIGH H, LOW H)
    seq.extend([1] * half_clocks)
    seq.extend([0] * half_clocks)
    # Sync bit 1 (0: LOW H, HIGH H) unless omitted as negative control
    if omit_sfd:
        seq.extend([0] * (4 * half_clocks))
        return seq
    seq.extend([0] * half_clocks)
    seq.extend([1] * half_clocks)

    for bit_idx in range(8):
        bit = (byte >> (7 - bit_idx)) & 1
        first = bit
        second = first if (violate_bit is not None and bit_idx == violate_bit) else (bit ^ 1)
        seq.extend([first] * half_clocks)
        seq.extend([second] * half_clocks)

    seq.extend([0] * idle_tail)
    return seq


def assess_manchester_rx(rows: list[dict], *, expected_byte: int,
                         expect_ok: bool, rx_byte: int, rx_valid: int) -> dict:
    """Validate single-wire Manchester CDR RX pin safety, status markers, and payload."""
    errors: list[dict] = []
    # Receiver MUST never drive uio[0] (dummy open-drain TX) or uio[1] (MAN_RX)
    for row in rows:
        if row['oe'] & 0x03:
            errors.append({'kind': 'bus_pin_driven_during_rx', 'edge': row['edge'], 'oe': row['oe']})
            break
    last = rows[-1]
    if (last['status'] >> 5) != 0b101:
        errors.append({'kind': 'not_halted', 'status': last['status']})
    frame_ok = (last['out'] >> 3) & 1
    frame_err = (last['out'] >> 4) & 1
    if bool(frame_ok) != expect_ok:
        errors.append({'kind': 'frame_ok_mismatch', 'expected': expect_ok, 'actual': bool(frame_ok)})
    if bool(frame_err) != (not expect_ok):
        errors.append({'kind': 'frame_err_mismatch', 'expected': not expect_ok, 'actual': bool(frame_err)})
    if frame_ok and frame_err:
        errors.append({'kind': 'both_ok_and_err_asserted'})

    host_accepted = bool(frame_ok and not frame_err and rx_valid == 1)
    if expect_ok:
        if not host_accepted:
            errors.append({'kind': 'missing_rx_valid', 'rx_valid': rx_valid})
        elif rx_byte != (expected_byte & 0xFF):
            errors.append({'kind': 'payload_mismatch', 'expected': expected_byte & 0xFF, 'actual': rx_byte})

    return {
        'accepted': not errors,
        'errors': errors,
        'frame_ok': bool(frame_ok),
        'frame_err': bool(frame_err),
        'host_accepted': host_accepted,
        'rx_byte': rx_byte,
        'rx_valid': rx_valid,
    }
