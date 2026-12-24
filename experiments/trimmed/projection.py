# SPDX-License-Identifier: Apache-2.0
"""Compare each trimmed engine with its decoder-only reference after reset."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from experiments.four_op import route
from experiments.four_op.proof import EXPOSE
from experiments.isa_pareto.run_pareto import replace_once
from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.formal import run_sby
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from .engine import KEYS, engine

PAIR = Path(__file__).with_name("pair.sv")
# Removing one more live bit must change the next instruction address.
CONTROLS = {
    "four": ("wait_timeout_skip", "wait_timeout_skip_next", 3),
    "split5": ("delayed_sample", "shift_period_next[0]", 5),
}


def mutant(key, source):
    name, expr, _ = CONTROLS[key]
    return replace_once(source.decode("ascii"), f"        {name} <= {expr};",
                        f"        {name} <= 1'b0;", key).encode("ascii")


def task(out, key, mode, reference, candidate):
    job = out / f"{key}-{mode}"
    job.mkdir()
    (job / "reference.v").write_bytes(reference)
    (job / "candidate.v").write_bytes(candidate)
    solver = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    depth = {"prove": 4, "cover": 22, "bmc": 8}[mode]
    flags = {"prove": "", "cover": "-DWITNESSES", "bmc": "-DCONTROL"}[mode]
    if key == "split5":
        flags += " -DSPLIT"
    spec = f"""[options]
mode {mode}
depth {depth}
vcd_sim on
timeout 600

[engines]
{solver}

[script]
read_verilog -formal -sv reference.v
expose {EXPOSE}
rename m1_engine reference_engine
read_verilog -formal -sv candidate.v
expose {EXPOSE}
rename m1_engine trimmed_engine
read_verilog -formal -sv {flags} pair.sv
prep -top pair
memory_map
opt -full

[files]
reference.v
candidate.v
{PAIR}
"""
    return run_sby(job, spec, mode, solver, depth, covers=3 if mode == "cover" else 0,
                   failure=("pair", CONTROLS[key][2]) if mode == "bmc" else None)


def run(out):
    production = verify()
    out = fresh_output(out)
    monitor = PAIR.read_bytes()
    designs = {}
    for key in KEYS:
        reference, candidate = route.engine(key), engine(key)
        control = mutant(key, candidate)
        designs[key] = dict(
            reference_sha256=sha256(reference).hexdigest(), engine_sha256=sha256(candidate).hexdigest(),
            control_sha256=sha256(control).hexdigest(), lost_bit=CONTROLS[key][0],
            positive=task(out, key, "prove", reference, candidate),
            cover=task(out, key, "cover", reference, candidate),
            control=task(out, key, "bmc", reference, control))
        check(reference == route.engine(key) and candidate == engine(key), "changed engine")
    check(production == verify() and monitor == PAIR.read_bytes(), "changed projection inputs")
    result = dict(status="PASS_TRIMMED_PROJECTION", production_profile=production["profile_sha256"],
                  monitor_sha256=sha256(monitor).hexdigest(), designs=designs)
    (out / "projection.json").write_bytes(json_bytes(result))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    print(run(cli.parse_args().out))
