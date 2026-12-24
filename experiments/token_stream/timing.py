# SPDX-License-Identifier: Apache-2.0
"""Timing certificate for ideal, quantized J/K cells on the relocking receiver."""
from fractions import Fraction as Q

from experiments.resident_io.traces import check


def aperture(phase: int) -> dict:
    """Bound each observation by the two nearest possible cell boundaries.

    n counts cells from the last acquired edge. c is the first sample
    and w the distance to the last sample. For cell periods in [a, b],
    require ceil(n*b) <= c and c+w < floor((n+1)*a).
    """
    slots = [(n, 16 + 33*n + n//2, 1) for n in range(6)]
    slots += [(6+n, 217 + 33*n + n//3, 1) for n in range(6)]
    # Cell 12 starts the known run of K at the end of the OUT PID.
    # We enter the wait at tick 385 and permit the transition through 413.
    # There are at most three stuffed cells in a 16-bit field starting
    # with three prior ones. The last possible stuffed zero is cell 22.
    for n in range(26):
        span = 3 if 7 <= n <= 22 else 1
        slots.append((n, phase+33*n, span))
    lo, near = max((Q(c+w+1, n+1), (n, c, w)) for n, c, w in slots)
    hi, far = min((Q(c, n), (n, c, w)) for n, c, w in slots if n)
    return dict(phase=phase, lo=max(lo, Q(385, 12)), hi=min(hi, Q(413, 12)),
                fast_cell=near, slow_cell=far)


def certificate():
    center = Q(100, 3)
    attempts = [aperture(p) for p in range(1, 33)]

    def score(a):
        return min(center-a["lo"], a["hi"]-center)

    radius = max(map(score, attempts))
    choices = [a for a in attempts if score(a) == radius]
    check(len(choices) == 1 and choices[0]["phase"] == 23 and radius >= Q(1, 2),
          "the selected receiver phase no longer maximizes the conservative interval")
    return dict(phase_ticks=23, lower_ticks=str(choices[0]["lo"]), upper_ticks=str(choices[0]["hi"]),
                symmetric_radius=str(radius), fast_cell=list(choices[0]["fast_cell"]),
                slow_cell=list(choices[0]["slow_cell"]), phases_scored=len(attempts))
