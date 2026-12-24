# SPDX-License-Identifier: Apache-2.0
"""Compile STOP windows and a binary count held on optional readback pins."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.resident_io.build import Program
from tools.assembler import TARGET, assemble


def ladder(slots, width, bits=0, *, wrap=False, padding=()):
    """START is bit 0, STOP is bit 1. Widths include the issue tick.

    Each carry test looks for a high bit, branching on the first zero.
    Padding adds delay only on that failed comparison. A zero-count LOOP
    skips forward unconditionally, even if the pad already reflects SET.
    """
    if type(slots) is not int or not 1 <= slots <= 63:
        raise ValueError("expected 1..63 STOP slots")
    if type(bits) is not int or not 0 <= bits <= 6 or type(wrap) is not bool:
        raise ValueError("expected 0..6 feedback bits and a Boolean wrap flag")
    if type(width) is int:
        width = [width]*slots
    if (not isinstance(width, (list, tuple)) or len(width) != slots or
            any(type(w) is not int or not 1 <= w <= 65536 for w in width)):
        raise ValueError("one width in 1..65536 required per slot")
    if padding == ():
        padding = [0]*bits
    if (not isinstance(padding, (list, tuple)) or len(padding) != bits or
            any(type(p) is not int or not 0 <= p <= 65535 for p in padding)):
        raise ValueError("one padding value in 0..65535 required per carry test")

    lines = [f".target {TARGET}", ".idle 0"]
    if bits:
        mask = ((1 << bits)-1) << 2
        lines += ["LOOP count=0 end=init", "carry:"]
        for i, extra in enumerate(padding):
            lines.append(f"WAIT_PIN pin={2+i} level=1 timeout={extra} on_timeout=inc{i}")
        if wrap:
            lines += [f"SET mask={mask} value=0 oe={mask}", "LOOP count=0 end=slot0"]
        else:
            lines.append("overflow: HALT")
        for i in range(bits):
            lower = ((2 << i)-1) << 2
            lines += [f"inc{i}: SET mask={lower} value={4 << i} oe={lower}",
                      "LOOP count=0 end=slot0"]
        lines.append(f"init: SET mask={mask} value=0 oe={mask}")
    lines.append("arm: WAIT_PIN pin=0 level=1 timeout=65535 on_timeout=arm")
    last = "carry" if bits else ("slot0" if wrap else "overflow")
    for i, w in enumerate(width):
        miss = f"slot{i+1}" if i+1 < slots else last
        lines += [f"slot{i}: WAIT_PIN pin=1 level=1 timeout={w-1} on_timeout={miss}", "HALT"]
    if not bits and not wrap:
        lines.append("overflow: HALT")
    source = "\n".join(lines)+"\n"
    return Program(source, assemble(source),
                   dict(bits=bits, slots=slots, widths=list(width), padding=list(padding), wrap=wrap))


def baseline():
    return ladder(1, 65536)


def straight():
    return ladder(63, 65536)


def second():
    # 64 blocks of 781,246 observable ticks. The 63 carries cost 246
    # clocks plus eight bit-2 and two bit-4 misses with one extra clock.
    # Reserve eight ticks of slack in slot 0 for arrivals during a carry.
    widths = [14733] + [14741]*33 + [14740]*19
    return ladder(53, widths, 6, padding=(0, 0, 1, 0, 1, 0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    profiles = {"baseline": baseline, "straight": straight, "second": second}
    parser.add_argument("profile", choices=profiles)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    program = profiles[args.profile]()
    from .certificate import certify
    print(certify(program))
    program.write(args.out)
