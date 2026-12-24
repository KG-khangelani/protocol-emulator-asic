# SPDX-License-Identifier: Apache-2.0
"""High-address witnesses. Keep the physical RAM size and the serial instruction encoding."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.resident_io.traces import check
from experiments.uart_training.firmware import BURST, LOW, HIGH, P
from .assembler import TARGETS, write


def source(kind, lines, tx0=0xa5, tx1=0x3c):
    return "\n".join([f".target {TARGETS[kind]}", ".idle 0",
                      f".data TX0 {tx0}", f".data TX1 {tx1}", *lines])+"\n"


def train(kind, n, tx0=0xa5, tx1=0x3c):
    """Use neither ordinary WAIT nor LOOP. No other output or feedback."""
    check(type(n) is int and 0 <= n <= 12, "expected 0 to 12 training frames")
    lines = []

    def cell(level):
        dest = "next_"+str(len(lines))
        lines.extend((level, f"WAIT_PIN pin=7 level=1 timeout={P-2} on_timeout={dest}", dest+":"))

    cell(HIGH)
    for _ in range(5*n):
        cell(LOW)
        cell(HIGH)
    for i in range(2):
        cell(LOW)
        if kind == "full":
            lines.append(BURST)
        else:
            lines.extend([f"DRIVE tx=0 rx=1 order=lsb mask=0 value=0 payload=TX{i}",
                          f"SAMPLE tx=0 rx=1 order=lsb delay={P-2}"]*8)
        cell(HIGH)
    return source(kind, [*lines, "HALT"], tx0, tx1)


def staircase(kind):
    """254 distinct public SETs and a final HALT. A 7-bit alias changes the waveform."""
    return source(kind, [f"SET mask=255 value={v+1} oe=255" for v in range(254)]+["HALT"])


def crossing(kind):
    """Timed branch up, loop across 127/128, timed branch down into word one."""
    lines = ["WAIT_PIN pin=7 level=1 timeout=0 on_timeout=entry", "HALT"]
    lines += ["HALT"]*(126-len(lines))
    lines += ["entry: LOOP count=3 end=back", HIGH, LOW,
              "back: WAIT_PIN pin=7 level=1 timeout=1 on_timeout=1", "HALT"]
    return source(kind, lines)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--kind", required=True, choices=tuple(TARGETS))
    cli.add_argument("--example", default="training", choices=("training", "staircase", "crossing"))
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    if args.example == "training":
        code = train(args.kind, 12 if args.kind == "full" else 10)
    else:
        code = (staircase if args.example == "staircase" else crossing)(args.kind)
    print(write(args.out, code, args.kind))
