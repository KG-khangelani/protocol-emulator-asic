# SPDX-License-Identifier: Apache-2.0
"""Align the original nine-class and reduced seven-class receive programs."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess

from experiments.four_op.proof import EXPOSE
from experiments.i2c.general_programs import encode, image
from experiments.protocol_pack.run import digest, fresh_output
from experiments.resident_io.formal import run_sby
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from .cases import ROOT, images
from .simulate import engine

MONITOR = Path(__file__).with_suffix(".sv")
KINDS = ("read", "write_read")


def table(words):
    """Expected progress inside each byte loop. The RTL must establish it."""
    info = [(0, 0, 0, 0, 0, 0, 0)]*len(words)
    for pc, w in enumerate(words):
        if w >> 29 != 3:
            continue
        start, count = pc+1, w & 255
        stop = start + (w >> 24 & 31)
        serial = [p for p in range(start, stop) if words[p] >> 29 == 5]
        first, sample = serial[0], serial[-1]
        transmitting = (words[first] >> 25 & 7) == 1
        slot = words[first] >> 1 & 1
        for p in range(start, stop):
            info[p] = (start, stop, count, p > sample, first < p <= sample, transmitting, slot)
        if count == 7:
            # The combined read address ends with a separately forced R/W bit.
            final = next(p for p in range(stop+1, len(words)) if words[p] >> 29 == 5)
            for p in range(stop, final+1):
                info[p] = (0, 0, 0, 7, p > stop, 1, 0)
    fields = "{word,begin_pc,end_pc,count,completed,sent,transmitting,alternate}"
    rows = ["always @* case (addr)"]
    for pc, (w, rest) in enumerate(zip(words, info)):
        widths = (32, 8, 8, 8, 3, 1, 1, 1)
        data = ",".join(f"{b}'d{int(v)}" for b, v in zip(widths, (w, *rest), strict=True))
        rows.append(f"8'd{pc}: {fields} = {{{data}}};")
    rows += [f"default: {fields} = 0;", "endcase"]
    return ("\n".join(rows)+"\n").encode("ascii")


def roms(kind):
    code, _, _ = image(kind, 0x52, 0x96)
    old = list(map(encode, code))
    new = [int(w, 16) for w in images()[kind]["words"]]
    step, = (i for i, w in enumerate(code) if w.opcode == "SHIFT_STEP")
    ack = step-12
    check(old[ack] == 0x20000 and len(new) == len(old)+1, "changed RX position")
    params = f"localparam integer Length={len(old)}, Step={step}, Ack={ack};\n"
    return {"old.vh": table(old), "new.vh": table(new), "position.vh": params.encode("ascii")}


def manifest():
    source = (Path(__file__).resolve(), MONITOR, ROOT/"src/m1_engine.v", ROOT/"src/m1_input_sync.v",
              ROOT/"experiments/i2c/general_programs.py", ROOT/"experiments/seven_i2c/cases.py")
    return dict(sources={p.relative_to(ROOT).as_posix(): digest(p) for p in source},
                engine_sha256=sha256(engine()).hexdigest(),
                tables={k: {p: sha256(v).hexdigest() for p, v in roms(k).items()} for k in KINDS})


def prove(folder, kind):
    job = folder/kind
    job.mkdir()
    for name, blob in roms(kind).items():
        (job/name).write_bytes(blob)
    (job/"seven.v").write_bytes(engine())
    spec = f"""[options]
mode prove
depth 5
timeout 600
vcd_sim on

[engines]
smtbmc bitwuzla

[script]
read_verilog -formal -sv m1_engine.v
expose {EXPOSE}
rename m1_engine reference_engine
read_verilog -formal -sv seven.v
expose {EXPOSE}
rename m1_engine seven_engine
read_verilog -formal -sv m1_input_sync.v align.sv
prep -top align
memory_map
opt -full

[files]
{ROOT/"src/m1_engine.v"}
{ROOT/"src/m1_input_sync.v"}
seven.v
{MONITOR}
old.vh
new.vh
position.vh
"""
    return run_sby(job, spec, "prove", "smtbmc bitwuzla", 5)


def run(out):
    out = fresh_output(out)
    src = manifest()
    jobs = {kind: prove(out, kind) for kind in KINDS}
    check(src == manifest(), "alignment inputs changed")
    versions = {k: subprocess.check_output([k, flag], stderr=subprocess.STDOUT, text=True).splitlines()[0]
                for k, flag in (("sby", "--version"), ("yosys", "-V"), ("bitwuzla", "--version"))}
    (out/"alignment.json").write_bytes(json_bytes(dict(inputs=src, checks=jobs, versions=versions)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    run(cli.parse_args().out)
