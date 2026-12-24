# SPDX-License-Identifier: Apache-2.0
"""Read one isolated G38 STOP at or after the common post-edge deadline.

Tick zero follows START. Use one None for a healthy running copy, or
(full HALT PC, count) for a stopped copy. Keep subsequent STOPs away
until the last status read. Never use a running engine's PC or GPIO.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from functools import cache
import json

from experiments.arrival import exact
from .firmware import programs

HORIZON = 50_000_000
READ_TICK = HORIZON+8
THREE = ("phase63", "medium", "slow")


@cache
def tables():
    from .certificate import layout
    return {name: layout(program) for name, program in programs().items()}


def _observations(tick, duration):
    if tick is not None and (type(tick) is not int or not 0 <= tick < HORIZON):
        raise ValueError("STOP outside capture horizon")
    if type(duration) is not int or duration < 1:
        raise ValueError("expected positive high sample count")
    for name, table in tables().items():
        detected = tick is not None and table.sample(tick) < tick+duration
        yield name, table, tick if detected else None


def expected(tick, duration=1):
    """Return the three status-qualified readouts, using tick=None for absence."""
    return {n: t.lookup(event) for n, t, event in _observations(tick, duration)}


def halts(tick, duration=1):
    """Check transition times in simulation. These are never decoder inputs."""
    return {n: t.halt(event) for n, t, event in _observations(tick, duration)}


@cache
def _gaps(name):
    table = tables()[name]
    # The first medium bin begins at -2 and observes at +1. Its gap
    # contributes the final two ticks of each cycle and tick zero.
    return tuple(sorted(t % table.period for row in table.bins for t in range(row.lo, row.first)))


def _only(matches):
    candidates = list(matches)
    if len(candidates) != 1:
        raise ValueError("missing or ambiguous gap")
    return candidates[0]


def decode_three(codes, *, elapsed=READ_TICK):
    """Return one exact raw tick, or None only for a complete no-event read."""
    if type(elapsed) is not int or elapsed < READ_TICK:
        raise ValueError("wait for the common overflow deadline")
    if not isinstance(codes, Mapping) or any(k not in codes for k in THREE):
        raise ValueError("missing status")
    fine, medium, slow = (tables()[k] for k in THREE)
    s = slow.decode(codes["slow"])
    m = None if codes["medium"] is None else medium.decode(codes["medium"])
    if codes["phase63"] is None:
        if m is not None or s is not None:
            raise ValueError("missing phase for a detected event")
        return None
    phase = fine.decode(codes["phase63"]).lo
    q, p = fine.period, medium.period
    if s is None:
        if m is None:
            raise ValueError("both counters cannot miss")
        return _only(t for t in _gaps("slow") if t % q == phase and medium.lookup(t) == m.code)
    if m is None:
        # A finite slow interval is shorter than a medium period.
        candidates = (s.lo+(gap-s.lo) % p for gap in _gaps("medium"))
        return _only(t for t in candidates if t <= s.hi and t % q == phase)
    lo, hi = exact._intersection(s, m, p)
    return exact._pick(lo, hi, phase, q)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codes", type=json.loads, help="HALT pairs or null for running")
    parser.add_argument("--elapsed", type=int, default=READ_TICK)
    args = parser.parse_args()
    tick = decode_three(args.codes, elapsed=args.elapsed)
    print(json.dumps(dict(event=tick is not None, tick=tick)))
