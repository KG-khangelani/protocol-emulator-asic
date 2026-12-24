# SPDX-License-Identifier: Apache-2.0
"""Independent Mode-0 requester, pin checks and outside-window counterexamples."""
from __future__ import annotations

from itertools import accumulate

from tools.assembler import assemble
from .build import TUNINGS
from .firmware import spi_source
from .traces import Trace, check

NORMAL = (16,) * 16
FRESH = (15, 16) * 8


def frame(request, widths=NORMAL):
    """Select on tick zero, keep trailing SCK low for 16 ticks, then deassert."""
    check(len(widths) == 16 and min(widths) > 0, "bad SCK schedule")
    return [((request >> (7 - i//2)) & 1) * 2 + i % 2
            for i, width in enumerate(widths) for _ in range(width)] + [0] * 16 + [4] * 10


def check_transfer(rows, reply, widths, *, prefix=False):
    """Use requester edges alone to predict the entire public wire schedule."""
    changes = list(accumulate(widths, initial=0))
    select_end = changes[-1] + 16
    check(len(rows) <= select_end+10 if prefix else len(rows) == select_end+10, "bad frame length")
    for t, row in enumerate(rows):
        driving = 4 <= t < changes[-1] + 4
        value = 0
        if driving:
            bit = sum(t >= fall+4 for fall in changes[2::2])
            value = ((reply >> (7-bit)) & 1) << 3
        if t >= select_end+3:
            value = 16
        check((row.value, row.oe, row.halted) ==
              (value, 56 if driving else 48, t >= select_end+4), ("SPI pins", t, row, reply))
    # These represent the conservative intervals between actual wire updates,
    # including when adjoining bits happen to carry the same value.
    for i in range(8):
        rise = changes[2*i+1]
        if rise >= len(rows):
            break
        check((rows[rise].value >> 3 & 1) == (reply >> (7-i) & 1), ("sample", i))
        check(rise-changes[2*i]-4 >= 3 and changes[2*i+2]+4-rise >= 2, "setup/hold")


def registers(trace, request, reply):
    for selector, expected in ((0x63, 1), (0x62, request), (0x61, reply)):
        row = trace.edge(4, ui=selector)
        check((row.status, row.value, row.oe) == (expected, 16, 48),
              ("runtime read", selector, row, expected))


def select(trace, image, name, reply):
    trace.load(name, image, reply)
    rows = trace.run([4] * 5)
    check(all((r.value, r.oe, r.halted) == (0, 48, False) for r in rows), "idle drive")


def retune(trace: Trace, images: dict) -> dict:
    """Exercise both the bit-loop and the unrolled, half-period polling code."""
    tuning = {}
    for low in TUNINGS:
        high = low+1
        name = f"spi_{low}"
        image = images[name]
        tx, rx = 0x96, 0xca
        for i, widths in enumerate(((low,)*16, (high,)*16, (low, high)*8, (high, low)*8)):
            select(trace, image, f"{name}-reply-{i}", tx)
            check_transfer(trace.run(frame(rx, widths)), tx, widths)
            registers(trace, rx, tx)
        wire = frame(rx, (high,)*16)
        releases, halts = [], []
        for half in range(16):
            start = half*high
            select(trace, image, f"{name}-stall-{half}", tx)
            trace.run(wire[:start])
            frozen = trace.run([wire[start]]*110)
            stop = next((i for i, r in enumerate(frozen) if r.halted), len(frozen))
            check(high <= stop < 99 and all((r.value, r.oe, r.halted) == (32, 48, True)
                                           for r in frozen[stop:]), (name, "stall", half))
            halts.append(stop+1)
            # Sample the beginning, middle and end of each long poll loop.
            for offset in (5, high//2, high):
                select(trace, image, f"{name}-abort-{half}-{offset}", tx)
                cut = start + offset
                check_transfer(trace.run(wire[:cut]), tx, (high,)*16, prefix=True)
                quiet = trace.run([wire[cut-1] | 4]*4 + [4]*4)
                off = next((i for i, r in enumerate(quiet) if not r.oe & 8), len(quiet))
                check(off < 6 and all(r.oe in (48, 56) and not r.value & ~8 and not r.halted
                                      for r in quiet) and all(r.oe == 48 for r in quiet[off:]),
                      (name, "release", half, offset))
                releases.append(off+1)
                widths = (low, high)*8
                check_transfer(trace.run(frame(rx ^ 255, widths)), tx, widths)
                registers(trace, rx ^ 255, tx)
        tuning[name] = dict(half_ticks=[low, high], duplex_cases=4,
                            abort_reselect_cases=len(releases), worst_abort_ticks=max(releases),
                            stall_cases=len(halts), worst_stall_ticks=max(halts))
    return tuning


def run_spi(trace: Trace, images: dict) -> dict:
    image = images["spi"]
    pairs = [(0xa5, 0x3c), (0x3c, 0xa5), (0x00, 0xff), (0x96, 0x69), (0xff, 0)]
    for tx, rx in pairs:
        for i, widths in enumerate((NORMAL, (15,) * 16, FRESH, (16, 15) * 8)):
            select(trace, image, f"duplex-{tx}-{rx}-{i}", tx)
            check_transfer(trace.run(frame(rx, widths)), tx, widths)
            registers(trace, rx, tx)

    # Raise CS with SCK parked at every possible driven phase. Return SCK
    # low four ticks later. Reselect at +8 without a host transaction.
    releases = []
    peak = None
    stalls = []
    tx, rx = 0xc3, 0xaa
    wire = frame(rx)
    for phase in range(16):
        start = phase * 16
        for offset in range(5 if phase == 0 else 1, 17):
            name = f"abort-{phase}-{offset}"
            cut = start + offset
            select(trace, image, name, tx)
            before = trace.run(wire[:cut])
            check_transfer(before, tx, NORMAL, prefix=True)
            check(before[-1].oe == 56, (name, "not driving before abort"))
            abort = trace.run([4 | wire[cut-1]] * 4 + [4] * 4)
            released = next((i for i, r in enumerate(abort) if not r.oe & 8), len(abort))
            elapsed = released + 1  # Count the first sampling tick, including input phase.
            check(elapsed <= 6, (name, "late release", elapsed))
            check(all(r.oe in (48, 56) and not r.value & ~8 and not r.halted for r in abort),
                  (name, "abort marker"))
            check(all((r.oe, r.value) == (48, 0) for r in abort[released:]), (name, "redrive"))
            if not releases or elapsed > max(releases):
                peak = name
            releases.append(elapsed)
            check_transfer(trace.run(frame(0x5e, FRESH)), tx, FRESH)
            registers(trace, 0x5e, tx)

        select(trace, image, f"stall-{phase}", tx)
        check_transfer(trace.run(wire[:start]), tx, NORMAL, prefix=True)
        frozen = trace.run([wire[start]] * 120)
        halted = next((i for i, r in enumerate(frozen) if r.halted), len(frozen))
        check(16 <= halted < 99, ("stall deadline", phase, halted))
        check(all((r.value, r.oe, r.halted) == (32, 48, True) for r in frozen[halted:]),
              ("stall terminal", phase))
        stalls.append(halted+1)

    # The eighth rising edge can commit RX before the frame is accepted.
    select(trace, image, "unaccepted_raw_rx", tx)
    trace.run(wire[:250] + [5] * 8)
    check(trace.edge(4, ui=0x63).status == 1 and trace.edge(4, ui=0x62).status == rx,
          "expected the unaccepted raw RX byte to be observable")
    check_transfer(trace.run(frame(0x5e)), tx, NORMAL)
    registers(trace, 0x5e, tx)

    # A complete byte followed by permanent selection takes a different,
    # longer timeout. Charge this case even though all data moved correctly.
    select(trace, image, "missing_deselect", tx)
    check_transfer(trace.run(wire[:256]), tx, NORMAL, prefix=True)
    held = trace.run([0]*110)
    for i, row in enumerate(held):
        value = ((tx & 1) << 3) if i < 4 else 32 if i >= 86 else 0
        check((row.value, row.oe, row.halted) == (value, 56 if i < 4 else 48, i >= 87),
              ("missing deselect", i, row))
    check(trace.edge(0, ui=0x63).status == 1 and trace.edge(0, ui=0x62).status == rx,
          "lost raw byte during selection timeout")

    # Preserve the first design as a failing control. Its two dummy waits
    # occupied the same slots as the new old-level SCK checks.
    original = spi_source()
    for level in (0, 1):
        original = original.replace(f"WAIT_PIN pin=0 level={level} timeout=0 on_timeout=late",
                                    "WAIT cycles=0")
    unguarded = assemble(original)
    check(unguarded["binary_sha256"] ==
          "8dc6468382e6966b26c9001386b12bf0ef8864a8fdb0c23c01a50e1d8defc6ef",
          "the failing control changed")
    early = tuple((i+1)*283//20 - i*283//20 for i in range(16))
    select(trace, unguarded, "early-unguarded", 0xa5)
    bad = trace.run(frame(0xa5, early))
    captured = trace.edge(4, ui=0x62).status
    check(bad[-1].halted and bad[-1].value == 16 and captured == 0xa4, "lost early counterexample")
    for label, widths in (("early", early), ("fast", (14,)*16), ("slow", (17,)*16)):
        select(trace, image, label, 0xa5)
        rows = trace.run(frame(0xa5, widths))
        check(rows[-1].halted and rows[-1].value == 32 and rows[-1].oe == 48,
              ("bad clock accepted", label))
    return dict(tunings=retune(trace, images), duplex_cases=4*len(pairs), abort_reselect_cases=len(releases),
                abort_release_clocks=[min(releases), max(releases)], peak_case=peak,
                stall_cases=len(stalls), stall_halt_clocks=[min(stalls), max(stalls)],
                missing_deselect_halt_ticks=88, reselect_gap=8, unaccepted_raw_rx=rx, half_ticks=[15, 16],
                setup_ticks_min=11, hold_ticks_min=19,
                counterexample=dict(half_ticks=list(early), request=0xa5, unguarded_rx=captured,
                                    unguarded_binary=unguarded["binary_sha256"],
                                    unguarded_status="DONE", guarded_status="STALL"))
