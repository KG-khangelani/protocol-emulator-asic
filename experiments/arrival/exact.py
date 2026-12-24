# SPDX-License-Identifier: Apache-2.0
"""Decode one common STOP onset from independent, already halted v1 copies.

All copies must see identical START and STOP samples and run continuously.
Check HALT first. Read the full PC through 0x66 and the five counter pins
on copies that use feedback. Tick zero follows the sampled START.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from functools import cache
import json
from math import gcd, prod

from .decode import layout
from .firmware import ladder

HORIZON = 50_000_000
MODULI = (63, 62, 61, 59, 5)
FIVE = tuple(f"phase{p}" for p in MODULI)
THREE = ("phase63", "medium", "slow")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def programs():
    """Seven distinct binaries. The two alternatives share the 63-slot design."""
    images = {name: ladder(p, 1, wrap=True) for name, p in zip(FIVE, MODULI)}
    images["medium"] = ladder(32, 55, 5, wrap=True)
    # 56,446 minus 63 fine phases and at most seven blind carry clocks.
    images["slow"] = ladder(32, 56_376, 5)
    return images


@cache
def _tables():
    return {name: layout(p) for name, p in programs().items()}


def code(pc, value):
    """Convert the full HALT PC and raw uio_out to a (PC, count) pair."""
    require(type(pc) is int and 0 <= pc < 128 and type(value) is int and value & ~0x7c == 0,
            "expected a 7-bit PC and counter outputs on pins 2 through 6")
    return pc, value >> 2


def expected(tick):
    """Predict all seven terminal codes for an onset within the contract."""
    require(type(tick) is int and 0 <= tick < HORIZON, "STOP outside capture window")
    return {name: table.lookup(tick) for name, table in _tables().items()}


def _bin(captures, name):
    require(isinstance(captures, Mapping) and name in captures, "missing capture " + name)
    row = _tables()[name].decode(captures[name])
    require(row is not None, "counter overflow")
    return row


def _intersection(slow, medium, period):
    """Intersect the finite interval with one translated periodic interval."""
    lo, hi = slow.lo, min(slow.hi, HORIZON-1)
    # A copy n intersects iff n*P lies in [lo-medium.hi, hi-medium.lo].
    first = (lo-medium.hi+period-1)//period
    last = (hi-medium.lo)//period
    require(lo <= hi and first == last, "missing or ambiguous medium interval")
    return max(lo, medium.lo+first*period), min(hi, medium.hi+first*period)


def _pick(lo, hi, residue, period):
    tick = lo + (residue-lo) % period
    require(tick <= hi < tick+period, "missing or ambiguous fine phase")
    return tick


def decode_three(captures):
    """Use the slow count to place the medium interval, then select one tick."""
    fine, medium, slow = (_bin(captures, n) for n in THREE)
    tables = _tables()
    lo, hi = _intersection(slow, medium, tables["medium"].period)
    return _pick(lo, hi, fine.lo, tables["phase63"].period)


@cache
def _digits():
    """Tabulate each next mixed-radix digit by its effect on the new residue."""
    stride, tables = 1, []
    for name, p in zip(FIVE, MODULI):
        require(_tables()[name].period == p and gcd(stride, p) == 1, "overlapping phase factors")
        by_residue = [None]*p
        for digit in range(p):
            by_residue[stride*digit % p] = digit
        require(None not in by_residue, "incomplete phase permutation")
        tables.append((name, stride, p, tuple(by_residue)))
        stride *= p
    require(stride >= HORIZON, "phase period too short")
    return tuple(tables)


def decode_five(captures):
    """A multiple of each prefix period preserves all earlier residues."""
    tick = 0
    for name, stride, p, digits in _digits():
        want = _bin(captures, name).lo
        tick += stride*digits[(want-tick) % p]
    require(tick < HORIZON, "phase code outside capture window")
    return tick


def _check_layout(table):
    """Authenticate the interval partition and its two endpoint observations."""
    start = table.bins[0].lo
    require(table.bins[0].first == 0 and (table.wrap or start == 0), "bad initial interval")
    edge = start
    for row in table.bins:
        require(table.decode(row.code) == row and row.lo == edge <= row.first <= row.hi,
                "missing or repeated terminal code")
        for t in (row.lo, row.hi):
            u = t % table.period
            require(table.lookup(u) == row.code and table.sample(u) == u+max(0, row.first-t),
                    "wrong endpoint observation")
        edge = row.hi+1
    require(edge == start+table.period, "incomplete interval partition")
    return max(r.width for r in table.bins)


def _cover(fine, medium, slow):
    """Walk every joint interval in time order, independently of the decoder.

    A slow interval of length s and a medium interval of length m allow
    s+m-1 consecutive offsets. Fewer than P offsets cannot contain two
    multiples of P. The walk also checks this directly for every overlap.
    Each overlap has at most 63 ticks. Check every possible first residue
    and offset so each such run contributes its full length in unique codes.
    """
    p, q = medium.period, fine.period
    m = max(b.width for b in medium.bins)
    s = max(b.width for b in slow.bins)
    require(slow.period >= HORIZON and not slow.wrap and medium.wrap and fine.wrap and
            m <= q and s <= p-q, "unproved interval widths")
    for start in range(q):
        for delta in range(q):
            phase = (start+delta) % q
            require(_pick(start, start+q-1, phase, q) == start+delta, "fine phase mismatch")
    tick = offset = index = overlaps = widest = 0
    for row in slow.bins:
        if tick == HORIZON:
            break
        seen = set()
        end = min(row.hi, HORIZON-1)
        while tick <= end:
            slot = medium.bins[index]
            last = min(end, offset+slot.hi)
            require(index not in seen and offset+slot.lo <= tick <= last and
                    _intersection(row, slot, p) == (tick, last), "incorrect interval lift")
            seen.add(index)
            widest = max(widest, last-tick+1)
            overlaps += 1
            tick = last+1
            if tick > offset+slot.hi:
                index += 1
                if index == len(medium.bins):
                    index = 0
                    offset += p
    require(tick == HORIZON and widest <= q, "incomplete horizon")
    return dict(distinct_ticks=tick, joint_intervals=overlaps, widest=widest,
                slow_max=s, medium_max=m, medium_period=p, fine_period=q, phase_checks=q*q)


def _controls():
    """Find silent errors, aliases from missing copies and the longest blind gap."""
    tables = _tables()
    trial = expected(17)
    trial["phase63"] = expected(18)["phase63"]
    three, five = decode_three(trial), decode_five(trial)
    for names, result in ((THREE, three), (FIVE, five)):
        require(result != 17 and all(trial[n] == tables[n].lookup(result) for n in names),
                "skew did not cause a silent error")
    p = tables["medium"].period
    drops = {"phase63": 1, "medium": 63, "slow": p+(-p % 63)}
    for omitted, tick in drops.items():
        require(tick < HORIZON and all((tables[n].lookup(0) == tables[n].lookup(tick))
                == (n != omitted) for n in THREE), "wrong three-copy alias")
    full = prod(MODULI)
    require(all(tables[n].lookup(0) == tables[n].lookup(full) for n in FIVE), "wrong repeat period")
    periods = {n: full//m for n, m in zip(FIVE, MODULI)}
    for omitted, tick in periods.items():
        require(tick < HORIZON and all((tables[n].lookup(0) == tables[n].lookup(tick))
                == (n != omitted) for n in FIVE), "wrong five-copy alias")
    wrap = p + tables["medium"].bins[0].lo
    require(tables["medium"].sample(wrap) == p == wrap+7, "missing seven-tick blind interval")
    return dict(skew=dict(onset=17, phase63=18, decoded_three=three, decoded_five=five),
                aliases_with_zero=dict(three_without=drops, five_without=periods, all_five=full),
                longest_missed_pulse=dict(onset=wrap, high_ticks=7, next_observation=p))


def certificate():
    """Compact arithmetic certificate. The public simulation is a separate check."""
    tables = _tables()
    for name, table in tables.items():
        width = _check_layout(table)
        if name in FIVE:
            require(table.wrap and table.bits == 0 and table.hold == width == 1, "bad phase counter")
    images = programs()

    def cost(names):
        return dict(engines=len(names), feedback_pins=sum(tables[n].bits for n in names),
                    full_pc_reads=len(names),
                    stop_high_ticks=max(tables[n].hold for n in names),
                    words=sum(len(images[n].image["words"]) for n in names),
                    load_edges=sum(images[n].summary()["load_edges"] for n in names))

    three = _cover(*(tables[n] for n in THREE))
    periods = [stride*p for _, stride, p, _ in _digits()]
    five = dict(prefix_periods=periods, distinct_ticks=HORIZON, digit_checks=sum(MODULI))
    return dict(status="PASS_EXACT_ARRIVAL", ticks=[0, HORIZON-1],
                three={**cost(THREE), **three}, five={**cost(FIVE), **five}, controls=_controls())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    choice = cli.add_mutually_exclusive_group()
    choice.add_argument("--three", type=int, nargs=5, metavar=("PC63", "PCMED", "MED", "PCSLOW", "SLOW"))
    choice.add_argument("--five", type=int, nargs=5, metavar=("PC63", "PC62", "PC61", "PC59", "PC5"))
    args = cli.parse_args()
    if args.three:
        a, b, c, d, e = args.three
        print(decode_three(dict(phase63=(a, 0), medium=(b, c), slow=(d, e))))
    elif args.five:
        print(decode_five({n: (pc, 0) for n, pc in zip(FIVE, args.five)}))
    else:
        print(json.dumps(certificate(), sort_keys=True, indent=2))
