# SPDX-License-Identifier: Apache-2.0
"""Assembler and checked public plans for timed tables with two explicit destinations."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.dense_store import assembler as dense
from experiments.resident_io.traces import check
from experiments.timed_choice.assembler import bind
from tools import assembler as v1
from . import rtl

SCHEMA = "experimental-row-program-v1"
OPS = {"AT": {"clocks"}, "UNTIL": {"level", "clocks"},
       "WATCH": {"level", "veto", "block", "mode", "clocks"},
       "MARK": {"mask"}, "PIN": {"out", "mode"}, "SEND": {"out", "bit", "slot", "od"},
       "TAKE": {"rx", "bit", "commit"}, "REPEAT": {"count"}, "LITERAL": {"value"}, "HALT": set(),
       "PORT": {"oe", "value"}}
COMMON = {"to", "pin", "yes", "no"}
ACTIONS = ("MARK", "PIN", "SEND", "TAKE", "REPEAT", "LITERAL", "HALT", "PORT")


def duration(clocks, short=False):
    """Use the unscaled encoding on overlap. No rounding and no truncation."""
    count, factor = (16, 8) if short else (512, 128)
    if type(clocks) is int:
        if 1 <= clocks <= count:
            return clocks-1
        if 0 < clocks <= count*factor and clocks % factor == 0:
            return count+clocks//factor-1
    raise ValueError(f"{clocks} clocks must be 1..{count} or a multiple of {factor} through {count*factor}")


def encode(op, raw, symbols, pc, length, line):
    expected = OPS[op]
    if expected-set(raw) or set(raw)-expected-COMMON:
        v1.fail(line, f"{op} requires {sorted(expected)} with only pin, yes, no or to in addition")
    if "to" in raw and ("yes" in raw or "no" in raw):
        v1.fail(line, "use to or conditional targets")
    if op == "HALT" and raw:
        v1.fail(line, "HALT takes no operands")
    if op == "REPEAT" and "pin" in raw:
        v1.fail(line, "REPEAT uses the scratch comparison")
    if op == "PORT" and set(raw) & {"pin", "yes", "no"}:
        v1.fail(line, "PORT has a single to destination")
    args = {}

    def num(key, high, low=0, default=None):
        x = v1.expression(raw[key], symbols, line) if key in raw else default
        if type(x) is not int or not low <= x <= high:
            v1.fail(line, f"{key} must be {low}..{high}")
        args[key] = x
        return x

    def choice(key, options):
        if raw[key] not in options:
            v1.fail(line, f"{key} must be one of {options}")
        args[key] = raw[key]
        return options.index(raw[key])

    if op == "HALT":
        yes = no = pc
    elif "to" in raw:
        yes = no = num("to", length-1)
    else:
        yes = num("yes", length-1, default=pc+1)
        no = num("no", length-1, default=pc+1)
    a = num("pin", 7, default=0)
    word = (yes << 24) | (no << 16) | (a << 13)
    minimum = maximum = 1
    if op in ("AT", "UNTIL", "WATCH"):
        maximum = num("clocks", 65536, 1)
        try:
            word |= duration(maximum, short=op == "WATCH")
        except ValueError as exc:
            v1.fail(line, str(exc))
        if op == "AT":
            minimum = maximum
        if op == "UNTIL":
            word |= 0x0800 | num("level", 1) << 10
        if op == "WATCH":
            word |= (0x1000 | choice("mode", ("event", "dwell")) << 10 | num("veto", 7) << 7 |
                     num("level", 1) << 6 | num("block", 1) << 5)
    else:
        word |= 0x1800 | ACTIONS.index(op) << 8
        if op == "MARK":
            word |= num("mask", 255)
        elif op == "PIN":
            word |= num("out", 7) << 5 | choice("mode", ("release", "low", "high"))
        elif op == "SEND":
            word |= num("out", 7) << 5 | num("bit", 7) << 2 | num("slot", 1) << 1 | num("od", 1)
        elif op == "TAKE":
            word |= num("rx", 7) << 5 | num("bit", 7) << 2 | num("commit", 1) << 1
        elif op == "REPEAT":
            word |= num("count", 256, 1)-1
        elif op == "LITERAL":
            word |= num("value", 255)
        elif op == "PORT":
            mask, value = num("oe", 255), num("value", 255)
            if value & ~mask:
                v1.fail(line, "PORT value drives a released pin")
            word = word & 0xff00ffff | mask << 16 | value
    return dict(pc=pc, line=line, opcode=op, operands=args, word=f"{word:08x}",
                spacing_edges={"min": minimum, "max": maximum},
                flow={"terminal": "HALT"} if op == "HALT" else dict(yes=yes, no=no))


def graph(instructions):
    unseen, seen = [0], set()
    while unseen:
        pc = unseen.pop()
        if pc in seen:
            continue
        seen.add(pc)
        flow = instructions[pc]["flow"]
        if "terminal" not in flow:
            unseen.extend((flow["yes"], flow["no"]))
    return dict(status="EXPLICIT_GRAPH", halt_edge=None, reachable_superset=sorted(seen),
                scope="Both branches are included regardless of input or register constraints.")


def valid(low):
    """Raw encoding validity without checking fetch or resolved targets."""
    kind, op, data = (low >> 11) & 3, (low >> 8) & 7, low & 255
    if kind == 0:
        return not (low & 1024)
    if kind in (1, 2):
        return True
    return ((op != 7 or low & 0xe000 == 0) and (op != 6 or data == 0) and (op != 3 or data % 2 == 0) and
            (op != 1 or (not data & 28 and data & 3 != 3)))


_parse = bind(v1.assemble, TARGET=rtl.TARGET, CAPACITY=dense.LIMIT, SCHEMA=SCHEMA,
              RESERVED=v1.RESERVED | set(OPS), FIELDS={n: (fields, COMMON) for n, fields in OPS.items()},
              encode=encode, schedule=graph)
_validate = bind(dense.binary, IDS={"rows": rtl.ID}, TARGETS={"rows": rtl.TARGET}, SCHEMA=SCHEMA)


def binary(image):
    data = _validate(image)
    for raw in image["words"]:
        word = int(raw, 16)
        check(valid(word), "reserved B1 code")
        count = len(image["words"])
        port = word & 0xff00 == 0x1f00
        check(word >> 24 < count and (port or word >> 16 & 255 < count), "B1 destination outside program")
    return data


def assemble(source):
    image = _parse(source)
    check(image["interface_id"] == 0x22, "changed base assembler")
    image["interface_id"] = rtl.ID
    if len(image["schedule"]["reachable_superset"]) < len(image["words"]):
        image["warnings"].append("one or more rows are unreachable from row zero")
    binary(image)
    return image


load_plan = bind(dense.load_plan, binary=binary)
_write = bind(dense.write, assemble=lambda text, kind: assemble(text), load_plan=load_plan,
              binary=binary, TARGETS={"rows": rtl.TARGET})


def write(out, source, *, compact=True):
    return _write(out, source, "rows", compact=compact)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--all-bytes", action="store_true")
    args = cli.parse_args()
    print(write(args.out, args.source.read_text(encoding="utf-8"), compact=not args.all_bytes))
