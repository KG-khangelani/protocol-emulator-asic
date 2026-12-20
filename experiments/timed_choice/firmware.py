# SPDX-License-Identifier: Apache-2.0
"""Compile arbitrary 8- and 9-bit reply maps, or a timed multi-pin decision."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import NamedTuple

from experiments.byte_reply import firmware as aligned
from experiments.resident_io.serial import layers
from experiments.resident_io.traces import check
from experiments.serial_spi.firmware import service
from tools.assembler import json_bytes
from . import assembler, rtl


class Program(NamedTuple):
    text: str
    image: dict
    table: tuple[int, ...]
    period: int

    @property
    def bits(self):
        return len(self.table).bit_length()-1


def pressure(bits=9):
    """Give each prefix leaving three data bits a distinct pair of four-bit functions."""
    check(type(bits) is int and bits in (8, 9, 10), "pressure size")
    if bits == 8:
        return aligned.pressure()
    result = []
    for value in range(1 << bits):
        prefix = value % (1 << (bits-3))
        selector = value >> (bits-3) & 1
        truth = (prefix % 16 + selector * (prefix//16 + 1)) % 16
        result.append(truth >> (value >> (bits-2)) & 1)
    return tuple(result)


def validate(table):
    table = tuple(table)
    check(len(table) in (256, 512) and all(type(t) is int and t in (0, 1) for t in table),
          "expected 256 or 512 binary integers in command order")
    return table


def decisions(table, samples, terminal):
    levels = layers(table)
    check(len(samples) == len(levels)-1, "one sample per bit")
    names = {node: f"q{index}" for index, node in enumerate(n for group in levels[:-1] for n in group)}

    def name(node):
        return names[node] if len(node) > 1 else terminal+str(node[0])

    for group, (pin, clocks) in zip(levels[:-1], samples, strict=True):
        for node in group:
            yield (f"{name(node)}: BRANCH_AT pin={pin} level=1 clocks={clocks} "
                   f"match={name(node[1::2])} miss={name(node[::2])}")


def assemble(table, *, period=16, yes=0xa5, no=0x3c):
    table = validate(table)
    check(type(period) is int and 8 <= period <= 512 and period % 2 == 0, "period must be even in 8..512")
    check(all(type(v) is int and 0 <= v <= 255 for v in (yes, no)), "replies must be bytes")
    bits = len(table).bit_length()-1
    lines = [f".target {rtl.TARGET}", ".idle 0x84", f".data TX0 {yes}", f".data TX1 {no}",
             "listen: WAIT_PIN pin=7 level=0 timeout=65535 on_timeout=listen",
             f"WAIT cycles={period//2-2}", "WAIT_PIN pin=7 level=0 timeout=0 on_timeout=listen"]
    lines.extend(decisions(table, [(7, period)]*bits, "stop"))
    for truth in range(2):
        lines.extend([f"stop{truth}: BRANCH_AT pin=7 level=1 clocks={period} match=guard{truth} miss=bad_stop",
                      f"guard{truth}:"])
        lines.extend(service(truth, 1-truth, max(80, period//2+16)))
    lines.extend(aligned.FRAMING)
    text = "\n".join(lines)+"\n"
    image = assembler.assemble(text)
    check(len(image["words"]) <= {8: 173, 9: 237}[bits], "reply bound")
    return Program(text, image, table, period)


# A repeated nine-sample observation without a serial stream, handshake or extra timebase.
# Four input pins at uneven spacings. Include the shortest and longest possible interval.
PROBES = ((0, 4), (3, 2), (1, 10), (2, 12), (0, 48), (1, 512), (2, 32), (3, 4), (0, 2))


def coincidence(value):
    """Two of three detector lines at each of two windows, unless any veto is set."""
    a, veto1, b, c, d, e, f, veto2, veto3 = ((value >> i) & 1 for i in range(9))
    return int(a+b+c >= 2 and d+e+f >= 2 and not (veto1 or veto2 or veto3))


def observe(table, samples=PROBES):
    table = validate(table)
    check(all(type(pin) is int and 0 <= pin < 4 and type(c) is int and 2 <= c <= 512 and c % 2 == 0
              for pin, c in samples), "use input pins 0..3 and even spacings 2..512")
    lines = [f".target {rtl.TARGET}", ".idle 0"]
    lines.extend(decisions(table, samples, "report"))
    for i in (0, 1):
        mask = 32 if i else 16
        lines.extend([f"report{i}: SET mask=48 value={mask} oe={mask}", "SET mask=48 value=0 oe=0",
                      # Equal targets implement a fixed two-clock return without a spare pin.
                      "BRANCH_AT pin=0 level=1 clocks=2 match=q0 miss=q0"])
    text = "\n".join(lines)+"\n"
    return Program(text, assembler.assemble(text), table, 0)


def write(out, table, **options):
    program = assemble(table, **options)
    result = assembler.write(out, program.text)
    (out / "table.json").write_bytes(json_bytes(list(program.table)))
    return dict(result, period=program.period, bits=program.bits)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    inputs = cli.add_mutually_exclusive_group()
    inputs.add_argument("--bits", type=int, choices=(8, 9), default=9)
    inputs.add_argument("--table", type=Path, help="JSON array of 256 or 512 integers 0/1")
    cli.add_argument("--period", type=int, default=16)
    cli.add_argument("--yes", type=lambda text: int(text, 0), default=0xa5)
    cli.add_argument("--no", type=lambda text: int(text, 0), default=0x3c)
    args = cli.parse_args()
    data = json.loads(args.table.read_bytes()) if args.table else pressure(args.bits)
    print(write(args.out, data, period=args.period, yes=args.yes, no=args.no))
