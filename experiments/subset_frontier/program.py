# SPDX-License-Identifier: Apache-2.0
"""Trade simultaneous transfer for an unrolled drive and a later sample."""
from __future__ import annotations

from experiments.four_op.programs import spi as simultaneous
from experiments.resident_io.build import Program
from experiments.resident_io.traces import check
from tools.assembler import assemble

SPLIT = frozenset(("HALT", "SET", "WAIT_PIN", "DRIVE", "SAMPLE"))


def spi():
    src = simultaneous().source
    step = "SHIFT_STEP tx=3 rx=1 order=msb payload=TX0"
    guard = "WAIT_PIN pin=2 level=1 timeout=10 on_timeout=skip"
    check(src.count(step) == 8 and src.count(guard) == 8, "unexpected G24 program")
    src = src.replace(step, "DRIVE tx=3 rx=1 order=msb mask=0 value=0 payload=TX0")
    # Give the first tick of the high dwell to sampling. Preserve its end time.
    src = src.replace(guard, "SAMPLE tx=3 rx=1 order=msb delay=0\n" + guard.replace("10", "9"))
    image = assemble(src)
    check(len(image["words"]) == 122 and {i["opcode"] for i in image["instructions"]} == SPLIT,
          "wrong split construction")
    return Program(src, image, dict(kind="spi-split", ticks=[15, 16]))
