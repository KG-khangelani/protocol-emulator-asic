# SPDX-License-Identifier: Apache-2.0
"""Serial peer and independent marker expectations. No inspection of VM state."""
from __future__ import annotations

from .traces import Trace, check, check_pulses


def frame(value: int, bits: int, period: int) -> list[int]:
    symbols = [0] + [(value >> bit) & 1 for bit in range(bits)] + [1]
    return [2*b for b in symbols for _ in range(period)]


def marker(value: int, name: str) -> int:
    if name == "population_931":
        return 16 if (931 >> bin(value).count("1")) & 1 else 32
    if name == "parity":  # XOR every bit, independently of the compiler's bit-count table.
        parity = 0
        for i in range(9):
            parity ^= (value >> i) & 1
        return 32 if parity else 16
    return 16 if sum((value >> i) & 1 for i in range(8)) > 4 else 32


def period_bounds(bits: int, period: int) -> tuple[int, int]:
    """Integer peer ticks whose symbols contain all samples and the stop guard."""
    stop = (bits+1)*period + period//2
    return (stop+4 + bits+1)//(bits+2), stop//(bits+1)


def run_uart(trace: Trace, images: dict) -> dict:
    report = {}
    for name, bits in (("parity", 9), ("majority", 8), ("population_931", 9)):
        trace.load(name, images[name])
        feed, expected = [2]*5, []
        for n in range(1 << bits):
            # Permute the whole space. Adjacent frames share only the one stop cell.
            value = (n*197 + 37) % (1 << bits)
            expected.append((len(feed) + 16*(bits+1) + 8 + 3, 1, marker(value, name)))
            feed.extend(frame(value, bits, 16))
        check_pulses(trace.run(feed + [2]*25), expected)
        check(trace.edge(2, ui=0x63).status == 0, "classifier used RX storage")
        report[name] = dict(frames=len(expected), true=sum(mask == 16 for _, _, mask in expected),
                            false=sum(mask == 32 for _, _, mask in expected))

    # Short false start, break including a bad stop, then two good frames.
    trace.load("false_start_break_recovery", images["parity"])
    feed = [0]*3 + [2]*17 + [0]*220 + [2]*10 + frame(0, 9, 16) + frame(1, 9, 16)
    check_pulses(trace.run(feed + [2]*8), [(191, 1, 64), (421, 1, 16), (597, 1, 32)])

    trace.load("short_stop_guard", images["parity"])
    feed = frame(0, 9, 16)[:171] + [0]*20
    check_pulses(trace.run(feed), [(171, 1, 16)], halt=174)

    # Back-to-back sender bound on the P434 grid. A zero last bit reveals
    # any sample before the stop. A low next start exposes a late sample.
    lo, hi = period_bounds(9, 434)
    status = {}
    for peer in (lo-1, lo, 434, hi, hi+1):
        trace.load(f"P434-peer-{peer}", images["parity_434"])
        feed = frame(0, 9, peer) + frame(1, 9, peer)
        if lo <= peer <= hi:
            check_pulses(trace.run(feed + [2]*10), [(4560, 1, 16), (11*peer+4560, 1, 32)])
            status[str(peer)] = "BOTH_DECISIONS"
        else:
            check_pulses(trace.run(feed[:4570]), [(4560, 1, 64)])
            status[str(peer)] = "FIRST_STOP_REJECTED"
    report.update(p434_integer_ticks=[lo, hi], p434_probes=status)
    return report
