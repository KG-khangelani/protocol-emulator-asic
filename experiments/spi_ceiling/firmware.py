# SPDX-License-Identifier: Apache-2.0
"""Experimental E0072 only. Compare a phase-confirmed schedule to its wider precursor."""
from experiments.spi_window.firmware import (
    GUARD, HIGH, LATE, LOW, OFF, STALL, STEP, begin, done, experimental, repeat,
)


def target(*, confirmed=True):
    """The last test outside each loop reverses polarity and can clear the shift."""
    n = 41 if confirmed else 42
    code = begin()
    for bit in range(8):
        code += [f"bit{bit}:", STEP, GUARD]
        if confirmed:
            code.append(LOW)
        code += repeat(f"low{bit}", n, GUARD, LOW.replace("late", f"+high{bit}"))
        code += [HIGH, f"high{bit}:", GUARD]
        if confirmed:
            code.append(HIGH)
        code += repeat(f"poll{bit}", n, GUARD, HIGH.replace("late", f"+bit{bit+1}"))
        code += [GUARD, LOW]
    code += ["bit8:", OFF, *done(), *LATE, *STALL]
    return experimental(code)
