# SPDX-License-Identifier: Apache-2.0
"""Exact training cells and two live bytes, using only the existing v1 encodings."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.resident_io.build import Program
from experiments.resident_io.traces import check
from tools.assembler import TARGET, assemble
from tools.production_sram import verify

P = 434
LOW = "SET mask=1 value=0 oe=1"
HIGH = "SET mask=1 value=1 oe=1"
WAIT = f"WAIT cycles={P-2}"
BURST = f"SHIFT_BURST tx=0 rx=1 order=lsb period={P}"
FAMILIES = ("burst", "step", "split", "pin")


def compile_train(kind, count=16, tx0=0xa5, tx1=0x3c):
    check(kind in FAMILIES and all(type(v) is int and 0 <= v < 256 for v in (tx0, tx1)),
          "unknown implementation or payload")
    limit = 5 if kind == "pin" else 51
    check(type(count) is int and 0 <= count <= limit, f"expected 0 to {limit} training frames")
    code = [f".target {TARGET}", ".idle 0", f".data TX0 {tx0:#04x}", f".data TX1 {tx1:#04x}"]

    def cell(value):
        if kind == "pin":
            finish = "resume_"+str(len(code))
            code.extend([value, f"WAIT_PIN pin=7 level=1 timeout={P-2} on_timeout={finish}", finish+":"])
        else:
            code.extend([value, WAIT])

    def header(value, repeats, body, label):
        code.extend([value, f"WAIT cycles={P-3}", f"LOOP count={repeats} end={label}", *body, label+":"])

    if count and kind != "pin":
        header(HIGH, 5*count, [LOW, WAIT, HIGH, WAIT], "trained")
    else:
        cell(HIGH)
        for _ in range(5*count):
            cell(LOW)
            cell(HIGH)
    for i in range(2):
        if kind in ("pin", "burst"):
            cell(LOW)
            code.append(BURST)
        else:
            shift = "SHIFT_STEP" if kind == "step" else "DRIVE"
            issue = f"{shift} tx=0 rx=1 order=lsb payload=TX{i}"
            if kind == "split":
                issue += " mask=0 value=0"
            follow = WAIT if kind == "step" else f"SAMPLE tx=0 rx=1 order=lsb delay={P-2}"
            header(LOW, 8, [issue, follow], "sent_"+str(i))
        cell(HIGH)
    source = "\n".join([*code, "HALT", ""])
    params = dict(kind=kind, training=count, tx0=tx0, tx1=tx1, period=P)
    return Program(source, assemble(source), params)


def programs():
    return {k: compile_train(k, 5 if k == "pin" else 16) for k in FAMILIES}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--kind", choices=FAMILIES, default="split")
    cli.add_argument("--training", type=int, default=16)
    cli.add_argument("--tx0", type=lambda s: int(s, 0), default=0xa5)
    cli.add_argument("--tx1", type=lambda s: int(s, 0), default=0x3c)
    args = cli.parse_args()
    verify()
    program = compile_train(args.kind, args.training, args.tx0, args.tx1)
    program.write(args.out)
    print(program.summary())
