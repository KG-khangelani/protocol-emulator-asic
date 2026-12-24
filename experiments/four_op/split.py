# SPDX-License-Identifier: Apache-2.0
"""Project the archived seven-operation design onto the five split operations."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from experiments.isa_pareto.run_pareto import make_variant_engine, replace_once
from experiments.protocol_pack.run import ROOT, fresh_output
from experiments.resident_io.formal import run_sby
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from .proof import EXPOSE
from .subset import HERE


def engine(*, control=False):
    verify()
    src = (ROOT / "src/m1_engine.v").read_text(encoding="utf-8")
    # The control retains SHIFT_STEP. In neither case do we alter assembly.
    src = make_variant_engine(src, "no_burst" if control else "minimal_complete_7op")
    src = make_variant_engine(src, "no_loop")
    src = replace_once(src, "wire wait_valid = (instruction[29:16] == 14'b0);",
                       "wire wait_valid = 1'b0;", "remove WAIT")
    return src.encode("ascii")


def monitor():
    source = (HERE / "pair.sv").read_text(encoding="ascii")
    source = replace_once(source, "word[21:2] == 0",
                          "!word[21] && (word[20:19] == 1 || word[20:19] == 2)",
                          "keep DRIVE and SAMPLE")
    return replace_once(source, "!loop_a && !phase_a && !prepared_a && period_a == 0",
                        "!loop_a && period_a <= 1", "allow phase and sample delay")


def prove(out, *, control=False):
    job = out / ("control" if control else "positive")
    job.mkdir()
    (job / "pair.sv").write_text(monitor(), encoding="ascii")
    (job / "reduced.v").write_bytes(engine(control=control))
    mode = "bmc" if control else "prove"
    solver = "btor btormc" if control else "smtbmc bitwuzla"
    spec = f"""[options]
mode {mode}
depth 4
vcd_sim on
timeout 600

[engines]
{solver}

[script]
read_verilog -formal -sv m1_engine.v
expose {EXPOSE}
rename m1_engine golden_engine
read_verilog -formal -sv reduced.v
expose {EXPOSE}
rename m1_engine reduced_engine
rename golden_engine m1_engine
read_verilog -formal -sv -DPROJECTION {"-DCONTROL" if control else ""} pair.sv
prep -top pair
memory_map
opt -full

[files]
{ROOT / "src/m1_engine.v"}
reduced.v
pair.sv
"""
    return run_sby(job, spec, mode, solver, 4, failure=("pair", 2) if control else None)


def run(out):
    production = verify()
    out = fresh_output(out)
    result = dict(status="PASS_SPLIT_PROJECTION", engine_sha256=hashlib.sha256(engine()).hexdigest(),
                  production_profile=production["profile_sha256"], positive=prove(out),
                  control=prove(out, control=True))
    check(production == verify(), "changed production")
    (out / "projection.json").write_bytes(json_bytes(result))
    print(result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    run(cli.parse_args().out)
