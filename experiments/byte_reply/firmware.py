# SPDX-License-Identifier: Apache-2.0
"""Compile any binary decision on an incoming byte and link two independent SPI retry paths."""
from __future__ import annotations

import argparse
from itertools import product
import json
from pathlib import Path
from typing import NamedTuple

from experiments.dense_store import assembler as dense
from experiments.resident_io.run import boundaries
from experiments.resident_io.serial import layers
from experiments.resident_io.traces import check
from experiments.serial_spi.firmware import service

PACKINGS = ("compact", "explicit")
FRAMING = ("bad_stop:", "SET mask=112 value=64 oe=64", "SET mask=112 value=0 oe=0",
           "break_wait:", "WAIT_PIN pin=7 level=1 timeout=65535 on_timeout=break_wait",
           "WAIT_PIN pin=7 level=0 timeout=0 on_timeout=listen", "HALT")


class Program(NamedTuple):
    text: str
    image: dict
    table: tuple[int, ...]
    period: int
    packing: str


def previous():
    """The irregular seed-1729 truth table that exceeded the E0091 compiler's budget."""
    number = int(boundaries()["rejected_table_msb_first"], 16)
    return tuple(int(b) for b in f"{number:0256b}")


def pressure():
    """Force every deep residual and every pair among the bit-six insensitive states."""
    deep = list(product((0, 1), repeat=4))
    equal = [v for v in deep if v[::2] == v[1::2]]
    other = [v for v in deep if v not in equal]
    # At depth five the two children are residuals on bits six and seven.
    pairs = [(a, b) for a in equal for b in equal if a != b]
    pairs += list(zip(other, other[1:]+other[:1]))
    pairs += list(zip(other[:8], other[2:10]))
    check(len(set(pairs)) == len(pairs) == 32, "bad pressure graph")
    return tuple(pairs[v & 31][(v >> 5) & 1][v >> 6] for v in range(256))


def contract(table, period, yes, no):
    data = tuple(table)
    check(len(data) == 256 and all(type(b) is int and b in (0, 1) for b in data),
          "expected one integer 0 or 1 for each of 256 input bytes")
    check(type(period) is int and 8 <= period <= 18724 and period % 2 == 0,
          "period must be even in 8..18724")
    check(all(type(v) is int and 0 <= v <= 255 for v in (yes, no)), "replies must be bytes")
    return data


def assemble(table, *, kind="seven", period=16, yes=0xa5, no=0x3c, packing="compact"):
    table = contract(table, period, yes, no)
    check(packing in PACKINGS and kind in dense.IDS, "unknown packing or store")
    compact = packing == "compact"
    levels = layers(table)
    nodes = [node for level in levels[:-1] for node in level]
    names = {node: f"q{i}" for i, node in enumerate(nodes)}
    # Both SPI arms are kept even for a constant table. They occupy a
    # known price independent of any command compression.
    lines = [f".target {dense.TARGETS[kind]}", ".idle 0x84", f".data TX0 {yes}", f".data TX1 {no}",
             "listen:", "WAIT_PIN pin=7 level=0 timeout=65535 on_timeout=listen",
             f"WAIT cycles={period//2-2}", "WAIT_PIN pin=7 level=0 timeout=0 on_timeout=listen",
             f"WAIT cycles={period//2-2}"]

    def omitted(node):
        return compact and len(node) <= 4 and not any(node)

    def branch(node, charged):
        """Time the remainder on static high CS, going directly to the chosen successor."""
        if omitted(node):
            duration = (len(node).bit_length())*period + period//2
            dest = "stop0"
        else:
            duration = period
            dest = names[node] if len(node) > 1 else f"tail{node[0]}"
        wait = duration-charged-1
        check(0 <= wait < 65536, "timed branch overflow")
        return f"WAIT_PIN pin=2 level=0 timeout={wait} on_timeout={dest}"

    def emit(node):
        zero, one = node[::2], node[1::2]
        lines.append(names[node]+":")
        if zero == one and (compact or len(set(node)) == 1):
            lines.append(branch(zero, 0))
            return
        # Only the immediate-match side can skip a whole remaining zero
        # subtree. The miss side spends all P ticks on the current bit.
        level = int(not omitted(zero))
        selected, other = (one, zero) if level else (zero, one)
        check(not omitted(other), "no entry for miss child")
        dest = names[other] if len(other) > 1 else f"tail{other[0]}"
        lines.extend([f"WAIT_PIN pin=7 level={level} timeout={period-1} on_timeout={dest}",
                      branch(selected, 1)])

    # In the less compact control put the last decision after both arms,
    # so its timed branch actually executes at 254 on the largest fixture.
    last = (0, 1) if not compact and (0, 1) in names else None
    for node in nodes:
        if not omitted(node) and node != last:
            emit(node)
    for truth in (0, 1):
        if not (compact and truth == 0):
            lines.extend([f"tail{truth}:", f"WAIT cycles={period//2-1}"])
        lines.extend([f"stop{truth}:", "WAIT_PIN pin=7 level=1 timeout=0 on_timeout=bad_stop"])
        lines.extend(service(truth, 1-truth, max(80, period//2+16)))
    lines.extend(FRAMING)
    if last is not None:
        emit(last)
    text = "\n".join(lines)+"\n"
    image = dense.assemble(text, kind)
    check(len(image["words"]) <= (250 if compact else 255), "exceeded byte table bound")
    return Program(text, image, table, period, packing)


def write(out, table, **options):
    program = assemble(table, **options)
    result = dense.write(out, program.text, options.get("kind", "seven"))
    (out / "table.json").write_bytes(dense.v1.json_bytes(list(program.table)))
    return dict(result, period=program.period, packing=program.packing)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--kind", choices=tuple(dense.IDS), default="seven")
    cli.add_argument("--period", type=int, default=16)
    cli.add_argument("--yes", type=lambda s: int(s, 0), default=0xa5)
    cli.add_argument("--no", type=lambda s: int(s, 0), default=0x3c)
    cli.add_argument("--packing", choices=PACKINGS, default="compact")
    cli.add_argument("--out", type=Path, required=True)
    inputs = cli.add_mutually_exclusive_group()
    inputs.add_argument("--table", type=Path, help="JSON array indexed by command byte, values 0/1")
    inputs.add_argument("--previous", action="store_true", help="E0091's 308-word example")
    args = cli.parse_args()
    table = json.loads(args.table.read_bytes()) if args.table else previous() if args.previous else pressure()
    print(write(args.out, table, kind=args.kind, period=args.period,
                yes=args.yes, no=args.no, packing=args.packing))
