# SPDX-License-Identifier: Apache-2.0
"""Independent wire-level protocol oracles for E0082:
1. Philips I2S Stereo Digital Audio Decoder (checks BCLK duty cycle, 1-BCLK WS-to-MSB delay,
   and decodes Left + Right 8-bit PCM samples).
2. ANSI E1.11 DMX512-A 250 kbaud Frame Decoder (checks BREAK >= 92 us, MAB >= 12 us,
   exact 200-clk/bit 8N2 framing, Null Start Code 0x00, and dimmer slots).
"""
from __future__ import annotations

from typing import Any


def decode_i2s_stereo(
    samples: list[dict[str, int]],
    *,
    bclk_half_clks: int = 25,
    expected_bits_per_ch: int = 8,
    max_half_err_clks: int = 1,
) -> dict[str, Any]:
    """Decode a Philips I2S stereo frame purely from public pin samples {uio_out, uio_oe}.
    Pin map: bit0=SD, bit2=BCLK, bit3=WS/LRCLK (0=Left, 1=Right).
    Philips I2S rule: WS changes on falling BCLK 1 full BCLK before MSB is sampled on rising BCLK.
    """
    rising_events: list[tuple[int, int, int]] = []  # (edge_idx, sd, ws)
    bclk_half_spans: list[int] = []
    prev_bclk: int | None = None
    last_bclk_edge: int | None = None

    for idx, row in enumerate(samples):
        oe = row["uio_oe"]
        val = row["uio_out"]
        if (oe & 0x0D) != 0x0D:
            prev_bclk = None
            last_bclk_edge = None
            continue
        sd = (val >> 0) & 1
        bclk = (val >> 2) & 1
        ws = (val >> 3) & 1
        if prev_bclk is not None and bclk != prev_bclk:
            if last_bclk_edge is not None:
                bclk_half_spans.append(idx - last_bclk_edge)
            last_bclk_edge = idx
            if prev_bclk == 0 and bclk == 1:
                rising_events.append((idx, sd, ws))
        prev_bclk = bclk

    if not rising_events:
        return {"ok": False, "error": "no driven BCLK rising edges observed"}

    # Check BCLK half-period uniformity
    bad_spans = [s for s in bclk_half_spans if abs(s - bclk_half_clks) > max_half_err_clks]
    if bad_spans:
        return {
            "ok": False,
            "error": f"BCLK half-period jitter out of spec ({bclk_half_clks}±{max_half_err_clks}): observed {sorted(set(bclk_half_spans))}",
        }

    # Locate the first Philips WS 1->0 transition across rising BCLK edges.
    # At rising edge i where WS just became 0 (prev WS == 1), that is the 1-BCLK Philips delay slot (SD=0).
    # Then rising edges i+1 .. i+8 carry Left MSB..LSB (with WS=0 for bits 7..1 and WS=1 on bit 0!).
    # Then rising edges i+9 .. i+16 carry Right MSB..LSB (with WS=1 for bits 7..1 and WS=0 on bit 0!).
    start_idx = None
    for i in range(1, len(rising_events)):
        if rising_events[i - 1][2] == 1 and rising_events[i][2] == 0:
            start_idx = i
            break
    if start_idx is None:
        return {"ok": False, "error": "missing WS 1->0 frame start transition"}

    need = 1 + 2 * expected_bits_per_ch
    if len(rising_events) - start_idx < need:
        return {"ok": False, "error": f"truncated I2S frame: got {len(rising_events) - start_idx} rising edges after WS fall, need {need}"}

    delay_slot_sd = rising_events[start_idx][1]
    if delay_slot_sd != 0:
        return {"ok": False, "error": f"Philips 1-BCLK delay slot SD must be 0, got {delay_slot_sd}"}

    left_bits: list[int] = []
    for k in range(expected_bits_per_ch):
        _, sd, ws = rising_events[start_idx + 1 + k]
        exp_ws = 1 if k == (expected_bits_per_ch - 1) else 0
        if ws != exp_ws:
            return {"ok": False, "error": f"Left bit {expected_bits_per_ch - 1 - k} WS mismatch: got {ws}, expected {exp_ws} (Philips 1-BCLK lookahead)"}
        left_bits.append(sd)

    right_bits: list[int] = []
    for k in range(expected_bits_per_ch):
        _, sd, ws = rising_events[start_idx + 1 + expected_bits_per_ch + k]
        exp_ws = 0 if k == (expected_bits_per_ch - 1) else 1
        if ws != exp_ws:
            return {"ok": False, "error": f"Right bit {expected_bits_per_ch - 1 - k} WS mismatch: got {ws}, expected {exp_ws} (Philips 1-BCLK lookahead)"}
        right_bits.append(sd)

    left_val = 0
    for b in left_bits:
        left_val = (left_val << 1) | b
    right_val = 0
    for b in right_bits:
        right_val = (right_val << 1) | b

    return {
        "ok": True,
        "left_byte": left_val,
        "right_byte": right_val,
        "bclk_rising_edges": len(rising_events),
        "bclk_half_clks_min": min(bclk_half_spans) if bclk_half_spans else 0,
        "bclk_half_clks_max": max(bclk_half_spans) if bclk_half_spans else 0,
        "philips_1bclk_offset_verified": True,
    }


def decode_dmx512(
    samples: list[dict[str, int]],
    *,
    clk_hz: float = 50_000_000.0,
    bit_clks: int = 200,
    min_break_us: float = 92.0,
    min_mab_us: float = 12.0,
    expected_slots: int = 3,
) -> dict[str, Any]:
    """Decode an ANSI E1.11 DMX512-A frame from public pin samples {uio_out, uio_oe}.
    Pin map: bit0 = DMX_TX (driven when oe & 1).
    """
    # Extract driven TX bit sequence
    tx = [((r["uio_out"] & 1) if (r["uio_oe"] & 1) else 1) for r in samples]
    driven = [bool(r["uio_oe"] & 1) for r in samples]

    # Find first driven HIGH -> LOW transition (BREAK start)
    n = len(tx)
    i = 0
    while i < n and not (driven[i] and tx[i] == 1):
        i += 1
    while i < n and tx[i] == 1:
        i += 1
    if i >= n:
        return {"ok": False, "error": "no DMX BREAK falling edge observed"}
    break_start = i
    while i < n and tx[i] == 0:
        i += 1
    break_clks = i - break_start
    break_us = break_clks * 1e6 / clk_hz
    if break_us < min_break_us - 1e-6:
        return {"ok": False, "error": f"DMX BREAK too short: {break_us:.2f} us < {min_break_us:.1f} us ({break_clks} clks)"}

    mab_start = i
    while i < n and tx[i] == 1:
        i += 1
    if i >= n:
        return {"ok": False, "error": "missing Slot 0 start bit after MAB"}
    mab_clks = i - mab_start
    mab_us = mab_clks * 1e6 / clk_hz
    if mab_us < min_mab_us - 1e-6:
        return {"ok": False, "error": f"DMX MAB too short: {mab_us:.2f} us < {min_mab_us:.1f} us ({mab_clks} clks)"}

    slots: list[int] = []
    cursor = i
    for slot_idx in range(expected_slots):
        # Resync on falling start edge (allow small inter-slot mark if any)
        while cursor < n and tx[cursor] == 1:
            cursor += 1
        if cursor + 11 * bit_clks > n:
            return {"ok": False, "error": f"truncated DMX slot {slot_idx} at clk {cursor}"}
        # Sample middle of start bit (bit 0)
        start_sample = tx[cursor + bit_clks // 2]
        if start_sample != 0:
            return {"ok": False, "error": f"slot {slot_idx} bad start bit ({start_sample})"}
        val = 0
        for b in range(8):
            bit_sample = tx[cursor + (1 + b) * bit_clks + bit_clks // 2]
            val |= (bit_sample << b)
        stop1 = tx[cursor + 9 * bit_clks + bit_clks // 2]
        stop2 = tx[cursor + 10 * bit_clks + bit_clks // 2]
        if stop1 != 1 or stop2 != 1:
            return {"ok": False, "error": f"slot {slot_idx} bad 8N2 stop bits (stop1={stop1}, stop2={stop2})"}
        # Also verify stop bit 2 stays HIGH for >= 90% of bit width (catches 8N1 truncation)
        s2_start = cursor + 10 * bit_clks
        s2_end = min(n, cursor + 11 * bit_clks - 4)
        if any(tx[k] != 1 for k in range(s2_start + 4, s2_end)):
            return {"ok": False, "error": f"slot {slot_idx} second stop bit collapsed early (not 8N2)"}
        slots.append(val)
        cursor += 11 * bit_clks

    if slots[0] != 0x00:
        return {"ok": False, "error": f"DMX Slot 0 Start Code must be 0x00, got 0x{slots[0]:02x}"}

    return {
        "ok": True,
        "break_clks": break_clks,
        "break_us": round(break_us, 3),
        "mab_clks": mab_clks,
        "mab_us": round(mab_us, 3),
        "baud_hz": round(clk_hz / bit_clks, 1),
        "start_code": slots[0],
        "dimmer_slots": slots[1:],
    }
