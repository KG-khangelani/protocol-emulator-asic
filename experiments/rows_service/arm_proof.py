# SPDX-License-Identifier: Apache-2.0
"""Relate every branch address to the exact serial prefixes reaching it."""
from __future__ import annotations

from collections import defaultdict

from experiments.resident_io.traces import check
from experiments.timed_rows import rtl
from . import verification


def assertions(program):
    words = [int(x, 16) for x in program.image["words"]]
    roots = [pc for pc, w in enumerate(words) if w & 65535 == 0x1810]
    a, b, trailer = roots
    check(b-a == 45 and trailer-b == 44 and trailer+9 == len(words), "wrong two-arm layout")
    table, bits = program.table, program.bits
    accepted = sum(t << n for n, t in enumerate(table))
    declarations = [f"localparam [3:0] Last = {bits+1};",
                    f"localparam [7:0] Ready0 = {a}, Ready1 = {b}, Tail = {trailer-1};",
                    f"localparam [8:0] Accept = {table.index(1)}, Reject = {table.index(0)};",
                    f"wire [{len(table)-1}:0] answers = {len(table)}'h{accepted:x};",
                    f"wire truth = answers[symbol[{bits-1}:0]];"]
    paths = defaultdict(set)
    for v, expected in enumerate(table):
        pc = 2
        for depth in range(bits+1):
            check(words[pc] & 65535 == 0xe00f, "wrong sample interval")
            paths[pc, depth].add(v % (1 << depth))
            if depth == bits:
                check(pc+2 == roots[expected], "unknown stop test")
                break
            pc = words[pc] >> (24 if (v >> depth) & 1 else 16) & 255
    check(len({pc for pc, _ in paths}) == len(paths), "overlapping data layers")
    conditions = []
    for (pc, depth), values in sorted(paths.items()):
        pred = "1'b1"
        if depth:
            n = 1 << depth
            members = sum(1 << v for v in values)
            declarations.append(f"wire [{n-1}:0] group{pc} = {n}'h{members:x};")
            pred = f"group{pc}[symbol[{depth-1}:0]]"
        begin = 9+depth*16
        conditions.append(f"""8'd{pc}: assert ({pred} &&
            ((tick == {begin} && state == 0) ||
             (tick > {begin} && tick < {begin+16} && state == 1 && left+tick == {begin+16})));""")
    return {"table.svh": ("\n".join(declarations)+"\n").encode("ascii"),
            "layers.svh": ("\n".join(conditions)+"\n").encode("ascii"),
            "m1_data_store.v": rtl.sources()["m1_data_store.v"]}


def early(program):
    # A one-clock-early sample, restoring the deadline on either outgoing arm.
    source = program.text
    for pc in range(3):
        old = next(s for s in source.splitlines() if s.startswith(f"q{pc}: AT pin=7 clocks=16 "))
        source = source.replace(old, old.replace("clocks=16", "clocks=15" if not pc else "clocks=17"))
    from experiments.timed_rows.assembler import assemble
    return assemble(source)


def stream(program, out, name, mode, depth, *, fail=None, minimum=15):
    image = early(program) if fail is not None else program.image
    check(7 <= minimum <= 15, "minimum half-period")
    return verification.job(out, name, image, "arm_stream", mode, depth, extra=assertions(program),
                            flags=f"-DEARLIEST={minimum-1}", step=fail, covers=3 if mode == "cover" else 0)
