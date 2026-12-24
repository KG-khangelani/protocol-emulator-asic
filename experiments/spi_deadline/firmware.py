# SPDX-License-Identifier: Apache-2.0
"""Put the release instruction on the short path of a timed CS poll."""
from __future__ import annotations

from experiments.resident_io.build import Program
from experiments.resident_io.traces import check
from experiments.spi_aperture.programs import DRIVE, GUARD, LOW, POLL, RELEASE, RISE, SAMPLE, SKIP, SPLIT
from tools.assembler import assemble

LOW_LATE = "WAIT_PIN pin=0 level=0 timeout=0 on_timeout=late"
HIGH_LATE = "WAIT_PIN pin=0 level=1 timeout=0 on_timeout=late"
IDLE = "SET mask=56 value=0 oe=48"
TIMEOUT = 13


def compile_tight(*, omit_low=False, timeout=TIMEOUT):
    check(type(timeout) is int and timeout in (12, 13, 70) and type(omit_low) is bool,
          "unexpected sensitivity probe")
    lines = [".target od128-sram-v1", ".idle 4", ".data TX0 0xa5", "select_idle:",
             IDLE, "WAIT_PIN pin=2 level=0 timeout=80 on_timeout=stall"]
    for i in range(8):
        if i == 0:
            low = [GUARD, DRIVE, POLL.format(9), GUARD, LOW_LATE, GUARD, RISE]
        else:
            low = [GUARD, DRIVE, LOW, POLL.format(8), RELEASE, LOW_LATE, GUARD, RISE]
        if omit_low and i == 1:
            low[-3] = "SET mask=0 value=0 oe=0"
        if i == 7:
            high = [GUARD, POLL.format(11), GUARD, SAMPLE, SKIP, GUARD]
        else:
            high = [POLL.format(10), RELEASE, HIGH_LATE, GUARD, SAMPLE, SKIP, GUARD]
        lines += low + high
    lines += [GUARD, RELEASE, f"WAIT_PIN pin=2 level=1 timeout={timeout} on_timeout=stall",
              "SET mask=48 value=16 oe=48", "HALT", "late:", GUARD, "stall:",
              "SET mask=56 value=32 oe=48", "HALT"]
    source = "\n".join(lines) + "\n"
    image = assemble(source)
    check(len(image["words"]) == 128 and {i["opcode"] for i in image["instructions"]} == SPLIT,
          "unexpected instruction count")
    return Program(source, image, dict(first_valid=29, stationary=22, half_widths=[15, 16],
                                       timeout=timeout, omitted_low=omit_low))
