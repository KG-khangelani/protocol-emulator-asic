# SPDX-License-Identifier: Apache-2.0
"""Retiming the five-class construction. K counts raw ticks without data."""
from __future__ import annotations

from experiments.resident_io.build import Program
from experiments.resident_io.traces import check
from experiments.subset_frontier.program import SPLIT, simultaneous, spi
from tools.assembler import assemble

SHAPES = {
    # (stride, sample offset, release clock bound on frozen synchronized SCK)
    "guarded": (14, 11, 20),
    "last": (13, 10, 33),
}
GUARD = "WAIT_PIN pin=2 level=0 timeout=0 on_timeout=select_idle"
DRIVE = "DRIVE tx=3 rx=1 order=msb mask=0 value=0 payload=TX0"
SAMPLE = "SAMPLE tx=3 rx=1 order=msb delay=0"
POLL = "WAIT_PIN pin=2 level=1 timeout={} on_timeout=skip"
RISE = "WAIT_PIN pin=0 level=1 timeout=1 on_timeout=late"
LOW = "WAIT_PIN pin=0 level=0 timeout=0 on_timeout=stall"
SKIP = "WAIT_PIN pin=0 level=1 timeout=0 on_timeout=skip"
RELEASE = "SET mask=8 value=0 oe=0"


def late(name, *, unsafe=False):
    """The unsafe control skips a CS guard precisely on the shorter half."""
    check(name in SHAPES and (name == "last" or not unsafe), "unknown timing choice")
    early = spi()
    src = early.source.splitlines()[:6]
    for _ in range(8):
        if name == "guarded":
            src.extend([GUARD, DRIVE, POLL.format(9), GUARD,
                        "WAIT_PIN pin=0 level=0 timeout=0 on_timeout=late", GUARD, RISE,
                        GUARD, POLL.format(9), GUARD, "WAIT_PIN pin=0 level=1 timeout=0 on_timeout=late",
                        SAMPLE, GUARD, "WAIT_PIN pin=0 level=0 timeout=1 on_timeout=late"])
        elif unsafe:
            src.extend([GUARD, DRIVE, GUARD, POLL.format(9), GUARD, GUARD, RISE,
                        GUARD, POLL.format(10), GUARD, GUARD, SAMPLE, SKIP, GUARD])
            # Replace the common guard by a low-level check below.
        else:
            src.extend([GUARD, DRIVE, LOW, GUARD, POLL.format(9), GUARD, RISE,
                        GUARD, POLL.format(11), GUARD, SAMPLE, SKIP, GUARD])
    if unsafe:
        for bit in range(1, 8):
            src[6+14*bit] = LOW
        src.extend([LOW, RELEASE, GUARD])
    else:
        src.extend([GUARD, RELEASE])
        if name == "last":
            src.append(LOW)
    # A one-tick last high can start the stationary interval long
    # before the final deselect wait. Reserve room in the 93-tick bound.
    timeout = 80 if name == "guarded" else 79 if unsafe else 70
    src.extend([f"WAIT_PIN pin=2 level=1 timeout={timeout} on_timeout=stall",
                "SET mask=48 value=16 oe=48", "HALT", "late:"])
    if name == "guarded":
        # Release before distinguishing between a stall and a parked abort.
        src.append(RELEASE)
    src.extend([GUARD, "stall:", "SET mask=56 value=32 oe=48", "HALT"])
    text = "\n".join(src) + "\n"
    image = assemble(text)
    k = 28 if name == "guarded" else 29
    check({i["opcode"] for i in image["instructions"]} == SPLIT and
          len(image["words"]) == (123 if name == "guarded" or unsafe else 115), "unexpected image")
    return Program(text, image, dict(kind="spi-late", ticks=[15, 16], first_required=k, control=unsafe))


def examples():
    return {"step": simultaneous(), "split": spi(), "guarded": late("guarded"),
            "last": late("last"), "unsafe": late("last", unsafe=True)}
