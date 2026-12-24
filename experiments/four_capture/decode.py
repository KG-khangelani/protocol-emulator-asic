# SPDX-License-Identifier: Apache-2.0
"""Decode G39 after one shared START and at most one isolated STOP pulse.

Tick zero follows START. After edge READ_TICK use (full HALT PC, count)
or None for a healthy running copy. Ignore all live PCs and live GPIO.
No additional pulse may reach the active copies until readout ends.
"""
from __future__ import annotations

from collections.abc import Mapping
from functools import cache

from experiments.arrival import exact
from experiments.arrival.decode import layout
from .firmware import programs

HORIZON = 50_000_000
READ_TICK = HORIZON+6
FOUR = ("phase63", "phase62", "phase61", "medium")
FIVE = exact.FIVE
PERIOD = 63*62*61


@cache
def tables():
    return {name: layout(program) for name, program in programs().items()}


def _events(tick, duration):
    if tick is not None and (type(tick) is not int or not 0 <= tick < HORIZON):
        raise ValueError("STOP outside the capture horizon")
    if type(duration) is not int or duration < 1:
        raise ValueError("expected a positive number of high samples")
    for name, table in tables().items():
        seen = tick is not None and table.sample(tick) < tick+duration
        yield name, table, tick if seen else None


def expected(tick, duration=1):
    """The four status-qualified terminal codes, with tick=None for absence."""
    return {name: table.lookup(t) for name, table, t in _events(tick, duration)}


def halts(tick, duration=1):
    """Transition times for checking simulations only."""
    return {name: table.halt(t) for name, table, t in _events(tick, duration)}


def phase_tick(a, b, c):
    """The unique tick in one combined phase cycle, from zero-based phases."""
    # Advancing by 63 gains one position on phase62. Advancing by 63*62
    # keeps both fixed and gains two positions on phase61. 31 such advances
    # gain one position there because 2*31 is one more than 61.
    pair = a + 63*((b-a) % 62)
    return pair + 63*62*((31*(c-pair)) % 61)


@cache
def _gaps():
    table = tables()["medium"]
    return frozenset(t % table.period for b in table.bins for t in range(b.lo, b.first))


def _present(codes, elapsed, names):
    if type(elapsed) is not int or elapsed < READ_TICK:
        raise ValueError("wait through the common read deadline")
    if not isinstance(codes, Mapping) or set(codes) != set(names):
        raise ValueError("wrong set of status reads")
    if all(codes[name] is None for name in names):
        return False
    if any(codes[name] is None for name in names if name != "medium"):
        raise ValueError("a phase copy cannot miss an in-range pulse")
    return True


def decode_five(codes, *, elapsed=READ_TICK):
    """Apply the same deadline and absence rules to G34's direct phase bank."""
    return exact.decode_five(codes) if _present(codes, elapsed, FIVE) else None


def decode_four(codes, *, elapsed=READ_TICK):
    """Return an exact raw tick or None for absence. Reject inconsistent readouts."""
    if not _present(codes, elapsed, FOUR):
        return None

    layouts = tables()
    phase = phase_tick(*(layouts[name].decode(codes[name]).lo for name in FOUR[:3]))
    candidates = range(phase, HORIZON, PERIOD)
    period = layouts["medium"].period
    if codes["medium"] is None:
        gaps = _gaps()
        matches = [t for t in candidates if t % period in gaps]
    else:
        window = layouts["medium"].decode(codes["medium"])
        # A negative lower bound belongs to the tail of the last cycle.
        matches = [t for t in candidates if (t-window.lo) % period < window.width]
    if len(matches) != 1:
        raise ValueError("missing or ambiguous medium observation")
    return matches[0]
