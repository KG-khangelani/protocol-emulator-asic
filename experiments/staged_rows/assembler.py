# SPDX-License-Identifier: Apache-2.0
"""STAGE has the same branch and capture operands as TAKE. Its low bit requests a TX0 write."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.dense_store import assembler as dense
from experiments.timed_choice.assembler import bind
from experiments.timed_rows import assembler as base
from tools import assembler as v1
from . import rtl

SCHEMA = "experimental-staged-program-v1"
OPS = {**base.OPS, "STAGE": base.OPS["TAKE"]}


def encode(op, raw, symbols, pc, length, line):
    if op != "STAGE":
        return base.encode(op, raw, symbols, pc, length, line)
    inst = base.encode("TAKE", raw, symbols, pc, length, line)
    return dict(inst, opcode=op, word=f"{int(inst['word'], 16) | 1:08x}")


def valid(word):
    return (word & 0x1f00) == 0x1b00 or base.valid(word)


_parse = bind(v1.assemble, TARGET=rtl.TARGET, CAPACITY=dense.LIMIT, SCHEMA=SCHEMA,
              RESERVED=v1.RESERVED | set(OPS), FIELDS={k: (fields, base.COMMON) for k, fields in OPS.items()},
              encode=encode, schedule=base.graph)
_validate = bind(dense.binary, IDS={"staged": rtl.ID}, TARGETS={"staged": rtl.TARGET}, SCHEMA=SCHEMA)
binary = bind(base.binary, _validate=_validate, valid=valid)
assemble = bind(base.assemble, rtl=rtl, _parse=_parse, binary=binary)
load_plan = bind(dense.load_plan, binary=binary)
_write = bind(dense.write, assemble=lambda text, kind: assemble(text), load_plan=load_plan,
              binary=binary, TARGETS={"staged": rtl.TARGET})


def write(out, source, *, compact=True):
    return _write(out, source, "staged", compact=compact)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--all-bytes", action="store_true")
    args = cli.parse_args()
    print(write(args.out, args.source.read_text(encoding="utf-8"), compact=not args.all_bytes))
