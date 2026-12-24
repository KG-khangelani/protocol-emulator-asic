# SPDX-License-Identifier: Apache-2.0
"""Decode one isolated STOP of any positive sampled duration, or true absence.

Read status *after* edge READ_TICK or later on the common raw clock. Tick 0
follows START. Leave STOP low after the pulse until every status is recorded.
A running copy contributes None, a halted copy (full PC, uio_out >> 2).
Check direction and fault status before decoding. No live PC is consumed.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from functools import cache
import json

from experiments.arrival import exact
from experiments.interleaved import decode as interleaved
from experiments.interleaved import firmware

HORIZON = 50_000_000
READ_TICK = HORIZON+3
THREE = ("phase63", "medium", "slow")


def programs():
    """Every copy has its own 128-word store. The counters use 3 and 6 pins."""
    return dict(phase63=firmware.ladder(63, 1, wrap=True),
                medium=firmware.ladder(36, [63]*35+[18], 3, wrap=True),
                slow=firmware.second())


@cache
def tables():
    return {name: interleaved.layout(program) for name, program in programs().items()}


def _events(tick, duration):
    if tick is not None and (type(tick) is not int or not 0 <= tick < HORIZON):
        raise ValueError("expected a STOP tick in the horizon or None")
    if type(duration) is not int or duration <= 0:
        raise ValueError("STOP duration must be a positive sample count")
    for name, table in tables().items():
        seen = tick is not None and table.sample(tick) < tick+duration
        yield name, table, tick if seen else None


def expected(tick, duration=1):
    """Predict the status-qualified codes. tick=None means no pulse."""
    return {n: t.lookup(event) for n, t, event in _events(tick, duration)}


def halts(tick, duration=1):
    """Post-edge HALT times for simulation only. None means still running."""
    return {n: t.halt(event) for n, t, event in _events(tick, duration)}


@cache
def _gaps(name):
    # A blind clock is immediately before the next observation in these images.
    return tuple(a-1 for a, _ in tables()[name].observations
                 if a and tables()[name].sample(a-1) == a)


def _only(matches):
    hits = list(matches)
    if len(hits) != 1:
        raise ValueError("missing or ambiguous single-tick capture")
    return hits[0]


def decode_three(codes, *, elapsed=READ_TICK):
    """Return one exact raw tick or None for absence.

    elapsed is the earliest status read, as a zero-based raw tick. The
    default presumes the caller already waited through the specified edge.
    """
    if type(elapsed) is not int or elapsed < READ_TICK:
        raise ValueError("wait for the finite copy to reach its overflow deadline")
    if not isinstance(codes, Mapping) or any(n not in codes for n in THREE):
        raise ValueError("incomplete status read")
    fine, medium, slow = (tables()[n] for n in THREE)
    # A running slow copy is never permissible after the deadline.
    s = slow.decode(codes["slow"])
    m = None if codes["medium"] is None else medium.decode(codes["medium"])
    if codes["phase63"] is None:
        if m is not None or s is not None:
            raise ValueError("running phase copy contradicts a STOP capture")
        return None
    phase = fine.decode(codes["phase63"]).lo
    q, p = fine.period, medium.period
    if s is None:
        if m is None:
            raise ValueError("the two sets of blind ticks are disjoint")
        return _only(t for t in _gaps("slow")
                     if t % q == phase and m.lo <= t % p <= m.hi)
    if m is None:
        # A finite bin is shorter than p. Each gap in the cyclic program
        # has at most one occurrence in that bin, even across a wrap.
        candidates = (s.lo+(gap-s.lo) % p for gap in _gaps("medium"))
        return _only(t for t in candidates if t <= s.hi and t % q == phase)
    lo, hi = exact._intersection(s, m, p)
    return exact._pick(lo, hi, phase, q)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codes", type=json.loads, help="JSON object of HALT pairs or null for running")
    parser.add_argument("--elapsed", type=int, default=READ_TICK)
    args = parser.parse_args()
    tick = decode_three(args.codes, elapsed=args.elapsed)
    print(json.dumps(dict(event=tick is not None, tick=tick)))
