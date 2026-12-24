# SPDX-License-Identifier: Apache-2.0
"""Reference transmitter. Left-to-right strings are in time order."""
from __future__ import annotations

from fractions import Fraction

# USB-IF crcdes.pdf p. 5. SETUP, OUT, IN, SOF, SOF respectively.
VECTORS = (("10101000111", "10111"), ("01011100101", "11100"),
           ("00001110010", "01110"), ("10000000000", "10111"),
           ("00001000111", "10100"))


def checksum(message: str) -> str:
    """MSB-first polynomial long division, independent of the reflected FSM."""
    dividend = (int(message, 2) << 5) ^ (31 << len(message))
    while dividend.bit_length() > 5:
        dividend ^= 0b100101 << (dividend.bit_length()-6)
    return f"{31 ^ dividend:05b}"


def field(payload):
    if type(payload) is not int or not 0 <= payload < 2048:
        raise ValueError("11-bit field required")
    bits = f"{payload:011b}"[::-1]
    return bits + checksum(bits)


def encode(data, *, pid="10000111"):
    """Stuff from SYNC onward. 1 is K, 2 is J and 0 is SE0."""
    run = 0
    slots, inserted = [], []
    for bit in "00000001" + pid + data:
        slots.append(int(bit))
        run = run+1 if bit == "1" else 0
        if run == 6:
            inserted.append(len(slots))
            slots.append(0)
            run = 0
    cells, line = [], 2
    for bit in slots:
        if bit == 0:
            line ^= 3
        cells.append(line)
    return cells + [0, 0, 2], inserted


def grid(cells, *, period=Fraction(100, 3), phase=Fraction(0)):
    """Sample the ideal waveform at integer ticks using exact rational arithmetic."""
    times = [int(i * period + phase) for i in range(len(cells)+1)]
    return [2]*6 + [value for i, value in enumerate(cells)
                    for _ in range(times[i+1]-times[i])] + [2]*190
