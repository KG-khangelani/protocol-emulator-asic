# SPDX-License-Identifier: Apache-2.0
"""G38 reuses two G33/G34 images and shortens the two-bit counter wrap."""
from __future__ import annotations

from experiments.arrival import firmware as original
from experiments.resident_io.build import Program
from tools.assembler import TARGET, assemble


def medium(first=50):
    """A shared clear-count SET costs one STOP opportunity immediately after START."""
    if type(first) is not int or not 1 <= first <= 59:
        raise ValueError("first window plus a four-tick carry must fit 63 phases")
    # A low test of the high bit falls through for 01 and jumps to
    # the shared clear for 11. The first path through ARM reaches the
    # same clear. There is no second jump after that instruction.
    src = [f".target {TARGET}", ".idle 0", "LOOP count=0 end=init",
           "carry: WAIT_PIN pin=2 level=1 timeout=0 on_timeout=inc0",
           "WAIT_PIN pin=3 level=0 timeout=0 on_timeout=wrap",
           "SET mask=12 value=8 oe=12", "LOOP count=0 end=slot0",
           "inc0: SET mask=4 value=4 oe=4", "LOOP count=0 end=slot0",
           "init: SET mask=12 value=0 oe=12",
           "arm: WAIT_PIN pin=0 level=1 timeout=65535 on_timeout=arm",
           "wrap: SET mask=12 value=0 oe=12"]
    for i, width in enumerate([first]+[63]*58):
        dest = f"slot{i+1}" if i < 58 else "carry"
        src += [f"slot{i}: WAIT_PIN pin=1 level=1 timeout={width-1} on_timeout={dest}", "HALT"]
    source = "\n".join(src)+"\n"
    return Program(source, assemble(source), dict(first=first))


def programs():
    return dict(phase63=original.ladder(63, 1, wrap=True), medium=medium(), slow=original.second())
