# SPDX-License-Identifier: Apache-2.0
"""Decode interleaved counter captures. Tick zero immediately follows START."""
from __future__ import annotations

import argparse
from bisect import bisect_left
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache, cached_property
import json
from pathlib import Path

from experiments.arrival.decode import Bin, Layout as Original
from . import firmware

HORIZON = 50_000_000
THREE = ("phase63", "medium", "slow")


@dataclass(frozen=True)
class Layout(Original):
    # A single old-count code can cover several alternating tests. Keep their
    # actual observation times distinct from the onset interval they encode.
    observations: tuple[tuple[int, int], ...]

    @cached_property
    def _last(self):
        return tuple(end for _, end in self.observations)

    def sample(self, tick):
        position = self._position(tick)
        if position is None:
            return None
        _, base = position
        start, _ = self.observations[bisect_left(self._last, tick-base)]
        return max(tick, base+start)

    def halt(self, tick):
        observed = self.sample(tick)
        if observed is not None:
            return observed+3
        # An all-ones counter tests its last pin after its final STOP probe.
        return None if self.wrap else self.period+2+int(bool(self.bits))


def layout(program):
    from .certificate import read
    data = read(program if isinstance(program, dict) else program.image)
    return Layout(tuple(Bin(*r) for r in data.bins), data.bits, data.period,
                  data.overflow, data.observations)


@cache
def _tables():
    return {name: layout(program) for name, program in firmware.programs().items()}


def expected(tick):
    if type(tick) is not int or not 0 <= tick < HORIZON:
        raise ValueError("tick outside the capture horizon")
    return {key: table.lookup(tick) for key, table in _tables().items()}


def decode_three(codes):
    """Place the periodic medium window over one finite slow window."""
    if not isinstance(codes, Mapping) or any(name not in codes for name in THREE):
        raise ValueError("incomplete capture")
    tables = _tables()
    fine, mid, slow = (tables[n].decode(codes[n]) for n in THREE)
    if None in (fine, mid, slow):
        raise ValueError("overflow")
    period = tables["medium"].period
    # Use the most recent copy of the medium window beginning by the
    # slow deadline. If that copy ends too early there is no intersection.
    end = min(HORIZON-1, slow.hi)
    offset = ((end-mid.lo)//period)*period
    first, last = max(slow.lo, offset+mid.lo), min(end, offset+mid.hi)
    if first > last or offset+mid.hi-period >= slow.lo:
        raise ValueError("inconsistent or ambiguous medium interval")
    q = tables["phase63"].period
    tick = last - (last-fine.lo) % q
    if tick < first or tick-q >= first:
        raise ValueError("inconsistent or ambiguous phase")
    return tick


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    command = cli.add_mutually_exclusive_group(required=True)
    command.add_argument("--three", type=int, nargs=5,
                         metavar=("PC63", "PCMED", "MED", "PCSLOW", "SLOW"))
    command.add_argument("--image", type=Path, help="a single program.json")
    for field in ("pc", "gpio", "oe"):
        cli.add_argument("--"+field, type=lambda x: int(x, 0))
    args = cli.parse_args()
    if args.three:
        a, b, c, d, e = args.three
        print(decode_three({"phase63": (a, 0), "medium": (b, c), "slow": (d, e)}))
    else:
        table = layout(json.loads(args.image.read_bytes()))
        row = table.pins(args.pc, args.gpio, args.oe)
        print(json.dumps(dict(overflow=row is None, period=table.period, periodic=table.wrap,
                              minimum_stop_ticks=table.hold,
                              inclusive=[row.lo, row.hi] if row else None)))
