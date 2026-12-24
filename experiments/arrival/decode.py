# SPDX-License-Identifier: Apache-2.0
"""Recover possible STOP ticks from a verified image and public HALT outputs.

Tick zero is the first raw sample after START. Both events use identical
two-stage synchronization. A successful WAIT_PIN at raw tick t issues HALT
at t+3. The caller must check for HALT before selecting register 0x66.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left
from dataclasses import dataclass
from functools import cached_property
import json
from pathlib import Path
from typing import NamedTuple


class Bin(NamedTuple):
    pc: int
    count: int
    lo: int
    hi: int
    first: int

    @property
    def code(self):
        return (self.pc, self.count)

    @property
    def width(self):
        return self.hi-self.lo+1


@dataclass(frozen=True)
class Layout:
    """Inclusive onset intervals. A cyclic first interval can start below zero.

    That negative part is the blind interval at the end of the preceding
    period. At initial startup only nonnegative onsets are meaningful.
    """
    bins: tuple[Bin, ...]
    bits: int
    period: int
    overflow: tuple[int, int] | None

    @property
    def wrap(self):
        return self.overflow is None

    @property
    def mask(self):
        return ((1 << self.bits)-1) << 2

    @cached_property
    def hold(self):
        return max(b.first-b.lo for b in self.bins)+1

    @cached_property
    def _codes(self):
        return {b.code: b for b in self.bins}

    @cached_property
    def _ends(self):
        return tuple(b.hi for b in self.bins)

    def decode(self, code):
        """Return an inclusive interval, or None for an explicit overflow."""
        if (not isinstance(code, (tuple, list)) or len(code) != 2 or
                any(type(v) is not int or not 0 <= v <= 255 for v in code)):
            raise ValueError("expected (halt PC, unsigned counter)")
        pair = tuple(code)
        if pair == self.overflow:
            return None
        if pair not in self._codes:
            raise ValueError("unreachable terminal code")
        return self._codes[pair]

    def pins(self, pc, gpio, oe):
        """Read the count on driven pads only. START and STOP remain inputs."""
        if (type(gpio) is not int or not 0 <= gpio <= 255 or
                type(oe) is not int or oe != self.mask):
            raise ValueError("unexpected pin direction or value")
        return self.decode((pc, (gpio & oe) >> 2))

    def _position(self, tick):
        if tick is None:
            return None
        if type(tick) is not int or tick < 0:
            raise ValueError("first STOP tick must be nonnegative")
        cycle, phase = divmod(tick, self.period)
        if cycle and not self.wrap:
            return None
        index = bisect_left(self._ends, phase)
        if index == len(self.bins):
            # STOP started during the carry returning to count zero.
            index = 0
            cycle += 1
        return self.bins[index], cycle*self.period

    def lookup(self, tick):
        """Predict (PC, count) for STOP held at least hold ticks, or None if still running."""
        position = self._position(tick)
        return self.overflow if position is None else position[0].code

    def sample(self, tick):
        """First observed high sample. Overflow and absent STOP have no such tick."""
        position = self._position(tick)
        if position is None:
            return None
        bucket, offset = position
        return max(tick, offset+bucket.first)

    def halt(self, tick):
        """Raw tick of the rising edge entering HALT, including terminal scan."""
        accepted = self.sample(tick)
        if accepted is not None:
            return accepted+3
        return None if self.wrap else self.period+self.bits+2


def layout(program):
    """Read the instruction bytes. Labels, assembly and compiler metadata are optional."""
    from .certificate import read
    raw = read(program if isinstance(program, dict) else program.image)
    return Layout(tuple(Bin(*row) for row in raw.bins), raw.bits, raw.period, raw.overflow)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="program.json")
    for field in ("pc", "gpio", "oe"):
        parser.add_argument("--"+field, required=True, type=lambda x: int(x, 0))
    args = parser.parse_args()
    table = layout(json.loads(args.image.read_bytes()))
    result = table.pins(args.pc, args.gpio, args.oe)
    intervals = []
    if result is not None:
        if result.lo < 0:
            intervals.append([table.period + result.lo, table.period-1])
        intervals.append([max(0, result.lo), result.hi])
    print(json.dumps(dict(overflow=result is None, periodic=table.wrap, period=table.period,
                          minimum_stop_ticks=table.hold, inclusive_intervals=sorted(intervals))))
