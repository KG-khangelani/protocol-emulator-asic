# SPDX-License-Identifier: Apache-2.0
"""Factor eight bit exchanges into one loop. Control every sample time."""
from __future__ import annotations

from experiments.resident_io.build import Program, spi as original
from experiments.resident_io.traces import check
from experiments.spi_aperture.programs import GUARD, SAMPLE, RELEASE, RISE
from tools.assembler import assemble

DRIVE = "DRIVE tx=3 rx=1 order=msb mask=0 value=0"
STEP = "SHIFT_STEP tx=3 rx=1 order=msb payload=TX0"
LOW = "WAIT_PIN pin=0 level=0 timeout=0 on_timeout=late"
HIGH = "WAIT_PIN pin=0 level=1 timeout=0 on_timeout=late"
FALL = "WAIT_PIN pin=0 level=0 timeout=1 on_timeout=late"
BLANK = "SET mask=0 value=0 oe=0"
AGES = (2, 17, 27, 28)


def timed(k, wait):
    """Return the actions on local steps 2..15 of each half period.

    A paired filler costs one WAIT or two masked SETs. Each CS guard
    falls through on a normal request. Timeout jumps are exceptional.
    """
    check(type(k) is int and k in AGES and type(wait) is bool, "unknown profile")
    padding = ["WAIT cycles=1"] if wait else [BLANK, BLANK]
    checks = [*padding, GUARD]*3
    low = [STEP if k == 2 else DRIVE, GUARD, *checks, LOW, GUARD, RISE]
    if k in (2, 17):
        high = [SAMPLE if k == 17 else GUARD, GUARD, *checks, HIGH, GUARD, FALL]
    else:
        last_pair = [SAMPLE, HIGH] if k == 27 else [HIGH, SAMPLE]
        high = [*checks, GUARD, *last_pair, GUARD, FALL]
    return low, high


def compile_loop(k, wait=True):
    low, high = timed(k, wait)
    body = [*low, GUARD, *high, GUARD]
    check(len(body) <= 31, "loop body overflow")
    slow = k == 28
    lines = [".target od128-sram-v1", ".idle 0x04", ".data TX0 0xa5",
             "select_idle:", "SET mask=0x38 value=0 oe=0x30",
             "WAIT_PIN pin=2 level=0 timeout=80 on_timeout=stall",
             "LOOP count=8 end=finish", *body, "finish:", RELEASE,
             "WAIT_PIN pin=2 level=1 timeout=80 on_timeout=stall",
             "SET mask=0x30 value=0x10 oe=0x30", "HALT", "late:",
             *([RELEASE] if slow else []), GUARD,
             "stall:", "SET mask=0x38 value=0x20 oe=0x30", "HALT"]
    source = "\n".join(lines) + "\n"
    image = assemble(source)
    if k == 17 and wait:
        check(image == original().image, "E0091 reconstruction changed")
    return Program(source, image, dict(first_valid=k, immediate_wait=wait, loop_body=len(body),
                                       half_widths=[15, 16], kind="spi-loop"))


def candidates():
    return {f"loop{k}_{name}": compile_loop(k, enabled) for k in AGES
            for name, enabled in (("wait", True), ("set", False))}


def schedule(program):
    """Decode expected PC and WAIT state relations from the assembled ROM.

    Every generated relation is an assertion checked against the real engine.
    A terminal edge wait denotes its issue position for the longer interval.
    """
    words = [int(w, 16) for w in program.image["words"]]
    end = 3 + (words[2] >> 24 & 31)
    half, capture = [[]], []
    guard = None
    for pc in range(3, end):
        word = words[pc]
        if word >> 29 == 5 and (word >> 19 & 3) != 1:
            capture.append(pc)
        # Age 1 is the previous interval's CS guard, already checked separately.
        if word >> 30 == 3 and (word >> 27 & 7) == 0 and (word & 0xffff) == 1:
            half[-1].append((pc, 0))
            check(words[pc+1] >> 27 == 26, "missing guard")
            half.append([])
            guard = pc+1
        elif pc == guard:
            continue
        else:
            half[-1].append((pc, 0))
            if word >> 30 == 1:
                check((word & 65535) == 1, "unexpected immediate wait")
                half[-1].append((pc, 1))
    check(len(half) == 3 and not half[-1] and all(len(seq) == 14 for seq in half[:-1])
          and len(capture) == 1, "unexpected body timing")
    return half[0], half[1], end, capture[0]
