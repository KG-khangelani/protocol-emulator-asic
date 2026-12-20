# SPDX-License-Identifier: Apache-2.0
"""Assembler and checked public write plans for the isolated dense store only."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import re
from types import FunctionType

from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.traces import check
from tools import assembler as v1
from tools.production_sram import verify
from .rtl import IDS

LIMIT = 255
TARGETS = {k: f"dense255-{i:02x}" for k, i in IDS.items()}
SCHEMA = "experimental-dense-program-v1"


def assemble(text, kind):
    """Reuse exactly the checked v1 frontend with a private name space.

    Operand encoding already accepts the loaded length as an argument.
    Rebind only the trusted assembler function's constants. No mutation
    of v1 globals, interpretation of Python input or source rewriting.
    """
    check(kind in IDS and isinstance(text, str), "explicit dense target required")
    constants = dict(vars(v1), TARGET=TARGETS[kind], CAPACITY=LIMIT, SCHEMA=SCHEMA)
    parse = FunctionType(v1.assemble.__code__, constants)
    image = parse(text)
    check(image["target"] == TARGETS[kind] and image["interface_id"] == 0x22 and
          image["capacity_words"] == LIMIT and image["schema"] == SCHEMA, "changed assembler")
    image["interface_id"] = IDS[kind]
    binary(image)
    return image


def binary(image):
    """Validate external image metadata, byte order, raw words and removed instruction encodings."""
    kinds = [k for k in IDS if image.get("target") == TARGETS[k] and image.get("interface_id") == IDS[k]]
    check(len(kinds) == 1 and image.get("schema") == SCHEMA and image.get("capacity_words") == LIMIT
          and image.get("word_bytes") == 4 and image.get("byte_order") == "little", "wrong dense interface")
    words = image.get("words")
    check(isinstance(words, list) and 1 <= len(words) <= LIMIT and all(
        isinstance(s, str) and re.fullmatch("[a-f0-9]{8}", s) for s in words), "wrong dense words")
    values = [int(s, 16) for s in words]
    if kinds[0] == "seven":
        for w in values:
            if w >> 29 == 5:
                check(not (w & (1 << 21)) and ((w >> 19) & 3) in (1, 2),
                      "A2 excludes SHIFT_STEP and SHIFT_BURST")
    data = b"".join(w.to_bytes(4, "little") for w in values)
    check(sha256(data).hexdigest() == image.get("binary_sha256"), "dense binary checksum")
    return data


def load_plan(image, *, compact=True):
    """Reset, identify, initialize in order, verify every byte, commit, set TX and flush."""
    data = binary(image)
    idle, tx = image["idle_inputs"], image["payloads"]
    check(set(tx) == {"TX0", "TX1"} and all(type(v) is int and 0 <= v <= 255
          for v in [idle, *tx.values()]) and type(compact) is bool, "bad payload or options")
    steps = []

    def step(action, ui, value=0, *, ena=1, reset=1, out=None, uo=None):
        host = (ui & 0xc0) == 0xc0
        expected = {"uio_oe": 0xff if out is not None else 0}
        if out is not None:
            expected["uio_out"] = out
        if uo is not None:
            expected["uo_out"] = uo
        steps.append(dict(action=action, rst_n=reset, ena=ena, ui_in=ui, uio_in=value,
                          host_drives_uio=host, expected=expected))

    length = len(image["words"])
    step("reset", 0, ena=0, reset=0)
    step("identify", 0x67, ena=0, uo=image["interface_id"])
    for i in range(length):
        if i % 8 == 0:
            step("write_bank", 0xe5, i//8)
        # First touch zeros every other lane, including after a warm reset.
        # An all-zero word still needs one write. Never compact a patch.
        lanes = [j for j in range(4) if not compact or data[4*i+j]]
        for lane in lanes or [0]:
            step("write_byte", 0xc0 | (i%8)*4 | lane, data[4*i+lane])
    step("check_count", 0xa8, ena=0, out=length)
    step("check_error", 0xa9, ena=0, out=0)
    for j, value in enumerate(data):
        if j % 32 == 0:
            step("read_bank", 0xe5, j//32)
        step("read_byte_after_edge", 0x80 | j%32, ena=0, out=value)
    step("commit_length", 0xe0, length, uo=0x20)
    step("check_length", 0xa0, ena=0, out=length)
    step("check_bank", 0xa5, ena=0, out=0)
    step("check_error", 0xa9, ena=0, out=0)
    for name, address in (("TX0", 1), ("TX1", 4)):
        step("write_"+name, 0xe0 | address, tx[name])
        step("read_"+name, 0xa0 | address, ena=0, out=tx[name])
    for _ in range(2):
        step("flush_idle", 0, idle, ena=0, uo=0x20)
    return dict(schema="experimental-dense-load-v1", target=image["target"],
                binary_sha256=image["binary_sha256"], interface_id=image["interface_id"],
                compact=compact, steps=steps,
                sampling="Compare all named outputs after each rising edge. Stop on any difference.",
                ownership="Host drives only writes. Release all external drivers for loader reads.",
                run=dict(rst_n=1, ena=1, ui_in=0, first_edge="Execute word zero"))


def write(out, text, kind, *, compact=True):
    image = assemble(text, kind)
    plan = load_plan(image, compact=compact)
    header = f"Experimental {TARGETS[kind]}    {len(image['words'])}/{LIMIT} words"
    rows = [f"{ins['pc']:03d}  {ins['word']}  {ins['source']}" for ins in image["instructions"]]
    files = {"program.asm": text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"),
             "program.bin": binary(image), "program.json": v1.json_bytes(image),
             "load-plan.json": v1.json_bytes(plan), "listing.txt": ("\n".join([header, *rows])+"\n").encode()}
    folder = fresh_output(out)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    return dict(words=len(rows), load_clocks=len(plan["steps"]), target=image["target"],
                binary_sha256=image["binary_sha256"], warnings=image["warnings"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--kind", choices=tuple(IDS), required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--all-bytes", action="store_true")
    args = cli.parse_args()
    verify()
    print(write(args.out, args.source.read_text(encoding="utf-8"), args.kind, compact=not args.all_bytes))
