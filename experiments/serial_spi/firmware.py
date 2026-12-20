# SPDX-License-Identifier: Apache-2.0
"""Compile a serial predicate whose outcome selects an external SPI reply."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.resident_io.build import Program, serial
from experiments.resident_io.serial import parity_table
from experiments.resident_io.traces import check
from experiments.spi_profiles.loop import compile_loop
from tools.assembler import TARGET, assemble
from tools.production_sram import verify

CLEAR = "SET mask=120 value=0 oe=0"
BACK = "WAIT_PIN pin=7 level=0 timeout=0 on_timeout=listen"


def service(index, slot, select_timeout):
    """Each path owns its abort return address. The class survives any retry."""
    lines = compile_loop(17).source.splitlines()
    check(lines[3] == "select_idle:" and lines[-7].startswith("SET mask=0x30")
          and lines[-5] == "late:" and lines[-3] == "stall:", "changed transfer template")
    spi = [
        "WAIT_PIN pin=2 level=1 timeout=0 on_timeout=stall",
        "select_idle:", "SET mask=120 value=16 oe=16",
        *lines[5:-7],
        "SET mask=120 value=32 oe=32", CLEAR, BACK, "HALT",
        *lines[-5:-2], "SET mask=120 value=64 oe=64",
        "WAIT_PIN pin=2 level=1 timeout=65535 on_timeout=stall", CLEAR, BACK, "HALT",
    ]
    for line in spi:
        if line.startswith("DRIVE "):
            line += f" payload=TX{slot}"
        if line == "WAIT_PIN pin=2 level=0 timeout=80 on_timeout=stall":
            line = f"WAIT_PIN pin=2 level=0 timeout={select_timeout} on_timeout=stall"
        for old in ("select_idle", "stall", "finish", "late"):
            line = line.replace(old, f"arm{index}_{old}")
        yield line


def compile_bridge(table=None, *, period=16, yes=0xa5, no=0x3c, original=False):
    """Reuse the checked decision layout and link each leaf to a timed service."""
    check(all(type(b) is int and 0 <= b < 256 for b in (yes, no)), "replies must be bytes")
    table = parity_table() if table is None else tuple(table)
    predicate = serial(table, period)
    # Starting the timeout at stop center consumed it before a slow
    # serial sender could even finish transmitting the stop cell.
    timeout = 80 if original else max(80, period//2 + 16)
    src = predicate.source.splitlines()
    lines = [f".target {TARGET}", ".idle 0x84", f".data TX0 {yes}", f".data TX1 {no}"]
    i, slots = 2, []
    while i < len(src):
        if src[i].startswith("SET mask=112 value=") and src[i] != "SET mask=112 value=64 oe=64":
            check(src[i:i+4] in [[f"SET mask=112 value={v} oe={v}", "SET mask=112 value=0 oe=0",
                                  "WAIT_PIN pin=1 level=0 timeout=0 on_timeout=listen", "HALT"]
                                 for v in (16, 32)], "unrecognized decision leaf")
            slot = 0 if "oe=16" in src[i] else 1
            lines.extend(service(len(slots), slot, timeout))
            slots.append(slot)
            i += 4
        elif src[i] == "bad_stop:":
            lines.extend(s.replace("pin=1 ", "pin=7 ") for s in src[i:])
            break
        else:
            lines.append(src[i].replace("pin=1 ", "pin=7 "))
            i += 1
    check(slots and i < len(src), "missing outcome or error path")
    text = "\n".join(lines)+"\n"
    image = assemble(text)
    check(len(image["words"]) == len(predicate.image["words"]) + 36*len(slots), "wrong linked length")
    return Program(text, image, dict(table=list(table), period=period, select_timeout=timeout,
                                     slots=slots, tx0=yes, tx1=no,
                                     serial_pin=7, class_source=predicate.image["binary_sha256"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--table", type=Path, help="JSON list indexed by input, default nine-bit even parity")
    cli.add_argument("--period", type=int, default=16)
    cli.add_argument("--yes", type=lambda v: int(v, 0), default=0xa5)
    cli.add_argument("--no", type=lambda v: int(v, 0), default=0x3c)
    args = cli.parse_args()
    verify()
    program = compile_bridge(json.loads(args.table.read_bytes()) if args.table else None,
                             period=args.period, yes=args.yes, no=args.no)
    program.write(args.out)
    print(program.summary())
