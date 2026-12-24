# SPDX-License-Identifier: Apache-2.0
"""Check a repeating decision against arbitrary raw inputs, including the real synchronizer."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from itertools import accumulate
from pathlib import Path

from experiments.four_op.proof import EXPOSE
from experiments.resident_io.formal import run_sby, write_rom
from experiments.resident_io.traces import check
from . import rtl

SOURCE = Path(__file__).with_suffix(".sv")
JOBS = {"observe": ("prove", 6, ()), "observe_hit": ("cover", 1300, (629, 1259)),
        "wrong_pin": ("bmc", 640, (629,))}


def nodes(program):
    """Auxiliary PC and time assertions. Only the two branch targets come from the ROM."""
    visits = defaultdict(set)
    cumulative = [0, *accumulate([4, 2, 10, 12, 48, 512, 32, 4, 2])]
    for v in range(512):
        pc = 0
        for d in range(9):
            visits[pc, d].add(v % (1 << d))
            w = int(program.image["words"][pc], 16)
            pc = (w >> (8 if v >> d & 1 else 16)) & 255
    check(len(visits) == len({pc for pc, _ in visits}) == 21, "unexpected observer")
    code = ["case (pc)"]
    for (pc, depth), values in sorted(visits.items()):
        low, end = cumulative[depth:depth+2]
        width = max(1, depth)
        count = 1 << width
        accepted = "1'b1" if not depth else f"({count}'h{sum(1 << i for i in values):x} >> seen[{depth-1}:0]) & 1"
        code.append(f"""                {pc}: assert (({accepted}) &&
                   ((tick == {low} && state == 0) ||
                    (tick > {low} && tick < {end} && state == 1 && left+tick == {end})));""")
    return ("\n".join(code+["                default: assert (0);", "            endcase", ""])).encode("ascii")


def rom(program, name):
    image = program.image
    if name == "wrong_pin":
        words = list(image["words"])
        check(words[0].startswith("c7"), "first pin changed")
        words[0] = "cf"+words[0][2:]
        data = b"".join(int(w, 16).to_bytes(4, "little") for w in words)
        image = dict(image, words=words, binary_sha256=sha256(data).hexdigest())
    return image


def task(program, name, *, out=None):
    mode, depth, steps = JOBS[name]
    image = rom(program, name)
    engine = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    expected = dict(status="FAIL" if mode == "bmc" else "PASS", depth=depth,
                    mode=mode, engine=engine, binary_sha256=image["binary_sha256"])
    if mode == "cover":
        expected["reached_steps"] = list(steps)
    if mode == "bmc":
        expected["counterexample_step"] = steps[0]
    assertions = nodes(program)
    if out is not None:
        work = out / name
        work.mkdir()
        files = rtl.sources()
        for path in ("m1_input_sync.v", "m1_engine.v"):
            (work / path).write_bytes(files[path])
        (work / "probes.sv").write_bytes(SOURCE.read_bytes())
        (work / "nodes.vh").write_bytes(assertions)
        write_rom(work, image)
        spec = f"""[options]
mode {mode}
depth {depth}
vcd_sim on
timeout 840

[engines]
{engine}

[script]
read_verilog -formal -sv m1_engine.v m1_input_sync.v
expose {EXPOSE}
read_verilog -formal -sv {'-DINDUCTION' if mode == 'prove' else ''} probes.sv
prep -top probes
memory_map
opt -full

[files]
m1_engine.v
m1_input_sync.v
probes.sv
nodes.vh
image.vh
"""
        actual = run_sby(work, spec, mode, engine, depth, image=image,
                         covers=len(steps) if mode == "cover" else 0,
                         failure=("probes", steps[0]) if mode == "bmc" else None)
        check(actual == expected, ("unexpected probe receipt", actual))
    return dict(**expected, invariants_sha256=sha256(assertions).hexdigest())
