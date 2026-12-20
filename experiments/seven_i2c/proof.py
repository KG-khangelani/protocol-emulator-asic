# SPDX-License-Identifier: Apache-2.0
"""Prove the seven-operation projection and the two-registered-input delay."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess

from experiments.four_op.proof import EXPOSE
from experiments.isa_pareto.run_pareto import replace_once
from experiments.protocol_pack.run import digest, fresh_output
from experiments.resident_io.formal import run_sby
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from .cases import ROOT, images, removed
from .simulate import engine, inputs

PAIR = ROOT / "experiments/trimmed/pair.sv"
SYNC = ROOT / "experiments/spi_aperture/sync.sv"
REFERENCE = ROOT / "src/m1_engine.v"


def accepts(word):
    """Raw decoder guard. Nonserial words include the ordinary HALT."""
    return (word >> 29 != 5 or
            (not (word & (1 << 21)) and ((word >> 19) & 3) in (1, 2)))


def monitor():
    # Reuse E0108's full status and prefetch comparison. The two extra
    # invariants are asserted, not assumed. Keep invalid fetches enabled.
    text = PAIR.read_text(encoding="ascii")
    marker = "    genvar i;"
    domain = """    sync delay_check(.clk(clk), .raw(pins));
    always @(posedge clk) if (valid) begin
`ifdef CONTROL
        assume (word == 32'hb0400000);
`else
        assume (word[31:29] != 3'b101 ||
                (!word[21] && (word[20:19] == 1 || word[20:19] == 2)));
`endif
    end
"""
    text = replace_once(text, marker, domain+marker, "domain")
    marker = "        assign hidden[i] = {jump, failure, phase, prepared};"
    return replace_once(text, marker, marker+"\n        always @(posedge clk) if (started) "
                        "assert (!burst && !slot);", "invariants").encode("ascii")


def manifest():
    check(all(accepts(int(w, 16)) for im in images().values() for w in im["words"]),
          "image outside the proved decoder domain")
    check(not any(accepts(p[0]) for p in removed().values()) and
          removed()["step"][0] == 0xb0400000, "bad proof controls")
    paths = (PAIR, SYNC, REFERENCE, ROOT/"src/m1_input_sync.v", Path(__file__).resolve(),
             ROOT/"experiments/four_op/proof.py", ROOT/"experiments/resident_io/formal.py")
    return dict(sources={p.relative_to(ROOT).as_posix(): digest(p) for p in paths},
                monitor_sha256=sha256(monitor()).hexdigest(), engine_sha256=sha256(engine()).hexdigest())


def task(folder, mode):
    job = folder/mode
    job.mkdir()
    (job/"candidate.v").write_bytes(engine())
    (job/"pair.sv").write_bytes(monitor())
    solver = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    depth = {"prove": 5, "cover": 23, "bmc": 5}[mode]
    flags = {"prove": "", "cover": "-DWITNESSES -DSPLIT", "bmc": "-DCONTROL"}[mode]
    spec = f"""[options]
mode {mode}
depth {depth}
vcd_sim on
timeout 600

[engines]
{solver}

[script]
read_verilog -formal -sv m1_engine.v
expose {EXPOSE}
rename m1_engine reference_engine
read_verilog -formal -sv candidate.v
expose {EXPOSE}
rename m1_engine trimmed_engine
read_verilog -formal -sv {flags} m1_input_sync.v sync.sv pair.sv
prep -top pair
memory_map
opt -full

[files]
{REFERENCE}
{ROOT/"src/m1_input_sync.v"}
{SYNC}
candidate.v
pair.sv
"""
    return run_sby(job, spec, mode, solver, depth, covers=3 if mode == "cover" else 0,
                   failure=("pair", 2) if mode == "bmc" else None)


def run(folder):
    folder = fresh_output(folder)
    src = manifest()
    check(src["engine_sha256"] == inputs()["engine_sha256"], "wrong formal variant")
    jobs = {mode: task(folder, mode) for mode in ("prove", "bmc", "cover")}
    check(src == manifest(), "proof source drift")
    versions = {k: subprocess.check_output([k, flag], stderr=subprocess.STDOUT, text=True).splitlines()[0]
                for k, flag in (("sby", "--version"), ("yosys", "-V"), ("bitwuzla", "--version"),
                                ("btormc", "--version"))}
    (folder/"formal.json").write_bytes(json_bytes(dict(inputs=src, checks=jobs, versions=versions)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    run(cli.parse_args().out)
