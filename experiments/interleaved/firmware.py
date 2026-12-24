# SPDX-License-Identifier: Apache-2.0
"""Check STOP between successive counter operations on the frozen v1 engine."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.arrival import firmware as original
from experiments.resident_io.build import Program
from tools.assembler import TARGET, assemble


def ladder(slots, width, bits=0, *, wrap=False, padding=()):
    """Alternate each carry test and SET with a STOP observation.

    Padding extends the STOP window after setting the first zero bit.
    The uncounted phase program stays byte-identical to the G34 image.
    """
    if type(bits) is not int or not 0 <= bits <= 6 or type(wrap) is not bool:
        raise ValueError("expected 0..6 count pins and a Boolean wrap flag")
    if not bits:
        return original.ladder(slots, width, wrap=wrap, padding=padding)
    if type(slots) is not int or not 1 <= slots <= 63:
        raise ValueError("expected 1..63 slots")
    if type(width) is int:
        width = [width]*slots
    if (not isinstance(width, (list, tuple)) or len(width) != slots or
            any(type(w) is not int or not 1 <= w <= 65536 for w in width)):
        raise ValueError("one width in 1..65536 required per slot")
    if padding == ():
        padding = [0]*bits
    if (not isinstance(padding, (list, tuple)) or len(padding) != bits or
            any(type(p) is not int or not 0 <= p <= 65535 for p in padding)):
        raise ValueError("one padding in 0..65535 required per count bit")

    mask = ((1 << bits)-1) << 2
    # A high STOP during the scan jumps to a common HALT with the old count.
    # A high STOP immediately after SET falls through with the new count.
    probe = "WAIT_PIN pin=1 level=0 timeout=0 on_timeout=old"
    lines = [f".target {TARGET}", ".idle 0", "LOOP count=0 end=init"]
    for bit, extra in enumerate(padding):
        lower = ((2 << bit)-1) << 2
        lines += [f"step{bit}: {probe}", f"SET mask={lower} value={4 << bit} oe={lower}",
                  f"WAIT_PIN pin=1 level=1 timeout={extra} on_timeout=slot0", "HALT"]
    lines += ["old: HALT", f"init: SET mask={mask} value=0 oe={mask}",
              "arm: WAIT_PIN pin=0 level=1 timeout=65535 on_timeout=arm"]
    for i, w in enumerate(width):
        miss = f"slot{i+1}" if i+1 < slots else "carry"
        lines += [f"slot{i}: WAIT_PIN pin=1 level=1 timeout={w-1} on_timeout={miss}", "HALT"]
    lines.append("carry:")
    for bit in range(bits):
        lines.append(f"WAIT_PIN pin={bit+2} level=1 timeout=0 on_timeout=step{bit}")
        if bit+1 < bits:
            lines.append(probe)
    if wrap:
        lines += [probe, f"SET mask={mask} value=0 oe={mask}",
                  "WAIT_PIN pin=1 level=1 timeout=0 on_timeout=slot0", "HALT"]
    else:
        lines.append("overflow: HALT")
    source = "\n".join(lines)+"\n"
    return Program(source, assemble(source),
                   dict(bits=bits, slots=slots, widths=list(width), padding=list(padding), wrap=wrap))


def second():
    # A post-SET window one clock longer on the eight bit-2 increments
    # gives exactly 64*781244 + 374 + 10 raw STOP positions.
    return ladder(44, [17756]*24 + [17755]*20, 6, padding=(0, 0, 1, 0, 0, 0))


def short():
    """Same 128-word program with one-tick ordinary STOP windows."""
    return ladder(44, 1, 6, padding=(0, 0, 1, 0, 0, 0))


def programs():
    """Three exact-capture copies. Each counted copy uses pins 2 through 6."""
    return dict(phase63=ladder(63, 1, wrap=True),
                medium=ladder(32, 55, 5, wrap=True),
                slow=ladder(32, 56_445, 5))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("second", "short", "phase63", "medium", "slow"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    program = {**programs(), "second": second(), "short": short()}[args.profile]
    from .certificate import certify
    print(certify(program))
    program.write(args.out)
