# SPDX-License-Identifier: Apache-2.0
"""A3 assembler, including precise delay operands and checked dual destinations."""
from __future__ import annotations

import argparse
from pathlib import Path
from types import FunctionType

from experiments.dense_store import assembler as dense
from experiments.resident_io.traces import check
from tools import assembler as v1
from . import rtl

SCHEMA = "experimental-timed-choice-program-v1"
RANGES = {"pin": (0, 7), "level": (0, 1), "clocks": (2, 512), "match": (0, 254), "miss": (0, 254)}


def bind(function, **overrides):
    """Reuse a pinned function with a private copy of the defining module's constants."""
    code = function.__code__
    check(not code.co_freevars and all(k in function.__globals__ for k in overrides), "changed base function")
    copy = FunctionType(code, {**function.__globals__, **overrides}, function.__name__, function.__defaults__)
    copy.__kwdefaults__ = function.__kwdefaults__
    return copy


def encode(op, raw, symbols, pc, length, line):
    if op != "BRANCH_AT":
        return v1.encode(op, raw, symbols, pc, length, line)
    if raw.keys() != RANGES.keys():
        v1.fail(line, "BRANCH_AT needs exactly pin, level, clocks, match and miss")
    values = {}
    for name, (low, high) in RANGES.items():
        value = v1.expression(raw[name], symbols, line)
        if name in ("match", "miss"):
            high = length-1
        if not low <= value <= high:
            v1.fail(line, f"{name} must be {low}..{high}")
        values[name] = value
    clocks = values["clocks"]
    if clocks % 2:
        v1.fail(line, "BRANCH_AT clocks must be even")
    word = (0xc3000000 | values["pin"] << 27 | values["level"] << 26 |
            values["miss"] << 16 | values["match"] << 8 | (clocks//2-1))
    return dict(pc=pc, line=line, opcode=op, operands=values, word=f"{word:08x}",
                spacing_edges={"min": clocks, "max": clocks},
                flow=dict(match=values["match"], miss=values["miss"], aborts_loop_and_shift=True))


def schedule(instructions):
    # The v1 annotator ends at the first input-dependent instruction.
    return v1.schedule([dict(i, opcode="WAIT_PIN") if i["opcode"] == "BRANCH_AT" else i
                        for i in instructions])


# Use the A2 raw-word exclusions and the same ordered loader. The device selector
# and checked program schema are private to this experiment.
_parse = bind(v1.assemble, TARGET=rtl.TARGET, CAPACITY=dense.LIMIT, SCHEMA=SCHEMA,
              RESERVED=v1.RESERVED | {"BRANCH_AT"}, FIELDS={**v1.FIELDS, "BRANCH_AT": (set(RANGES), set())},
              encode=encode, schedule=schedule)
_validate = bind(dense.binary, IDS={"seven": rtl.ID}, TARGETS={"seven": rtl.TARGET}, SCHEMA=SCHEMA)


def binary(image):
    data = _validate(image)
    for word in image["words"]:
        w = int(word, 16)
        if w & 0xc3000000 == 0xc3000000:
            check(max(w >> 8 & 255, w >> 16 & 255) < len(image["words"]), "BRANCH_AT outside image")
    return data


def assemble(source):
    image = _parse(source)
    check(image["interface_id"] == 0x22, "base assembler changed")
    image["interface_id"] = rtl.ID
    for inst in image["instructions"]:
        if inst["opcode"] == "BRANCH_AT" and min(inst["flow"]["match"], inst["flow"]["miss"]) <= inst["pc"]:
            image["warnings"].append(f"line {inst['line']} has a backward timed choice")
    binary(image)
    return image


load_plan = bind(dense.load_plan, binary=binary)
_write = bind(dense.write, assemble=lambda text, kind: assemble(text), load_plan=load_plan,
              binary=binary, TARGETS={"choice": rtl.TARGET})


def write(out, source, *, compact=True):
    return _write(out, source, "choice", compact=compact)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--all-bytes", action="store_true")
    args = cli.parse_args()
    print(write(args.out, args.source.read_text(encoding="utf-8"), compact=not args.all_bytes))
