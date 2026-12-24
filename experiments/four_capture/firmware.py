# SPDX-License-Identifier: Apache-2.0
"""Build three direct phase ladders and one wrapping two-bit counter."""
from __future__ import annotations

from experiments.arrival.firmware import ladder


def medium(first=1086):
    """The first ordinary slot absorbs the blind carry clocks before it."""
    return ladder(53, [first]+[1130]*52, 2, wrap=True)


def programs():
    return dict(phase63=ladder(63, 1, wrap=True),
                phase62=ladder(62, 1, wrap=True),
                phase61=ladder(61, 1, wrap=True),
                medium=medium())
