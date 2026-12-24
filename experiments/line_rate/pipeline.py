# SPDX-License-Identifier: Apache-2.0
"""Three clocks per half-bit by overlapping pin preparation with a Manchester symbol."""
from __future__ import annotations

from experiments.resident_io.build import Program
from tools.assembler import TARGET, assemble


def level(value):
    return f"SET mask=1 value={value} oe=1"


def choose(index):
    # Adjacent zero-trip loops jump to the two code paths in one clock.
    # Both predecessors of a given value share its next pair of blocks.
    return ["WAIT_PIN pin=1 level=0 timeout=0 on_timeout=skip",
            f"LOOP count=0 end=b{index}_0", f"LOOP count=0 end=b{index}_1"]


def compile_byte(*, ethernet=False, payload=0xa5):
    if type(payload) is not int or not 0 <= payload <= 255:
        raise ValueError("expected TX0 byte")
    order = "lsb" if ethernet else "msb"
    drive = f"DRIVE tx=1 rx=2 order={order} mask=0 value=0 payload=TX0"
    sample = f"SAMPLE tx=1 rx=2 order={order} delay=0"
    lines = [f".target {TARGET}", ".idle 0", f".data TX0 {payload}"]
    if ethernet:
        # 31 pairs followed by two ones = 55 x 7, D5 on an LSB-first wire.
        lines += ["LOOP count=31 end=sfd", level(0), "WAIT cycles=1", level(1),
                  "WAIT cycles=4", level(0), "WAIT cycles=1", "sfd:",
                  level(0), "WAIT cycles=1", level(1), "WAIT cycles=1", level(0),
                  drive, sample, level(1)]
    else:
        # E0071 idle and SYNC. Shift during the final five SYNC ticks.
        lines += [level(0), "WAIT cycles=10", level(1), "WAIT cycles=1",
                  level(0), "WAIT cycles=2", drive, sample, level(1)]
    lines += choose(0)
    for index in range(8):
        for bit in (0, 1):
            first = bit ^ int(ethernet)
            lines += [f"b{index}_{bit}:", level(first)]
            if index < 7:
                lines += [drive, sample, level(1-first), *choose(index+1)]
            else:
                lines += ["WAIT cycles=1", level(1-first),
                          "WAIT cycles=0" if bit else "LOOP count=0 end=merge"]
    lines += ["merge:", "WAIT cycles=0"]
    if not ethernet:
        lines += [level(0), "WAIT cycles=1"]
    lines += ["SET mask=3 value=0 oe=0", "HALT"]
    source = "\n".join([*lines, ""])
    return Program(source, assemble(source), dict(half=3, line=0, feedback=1, rx=2,
                                                  order=order, ethernet=ethernet, tx0=payload))
