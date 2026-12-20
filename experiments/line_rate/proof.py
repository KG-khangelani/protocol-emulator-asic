# SPDX-License-Identifier: Apache-2.0
"""Bounded byte-to-pin check with arbitrary unencoded TX0 and the real synchronizer."""
from pathlib import Path
import re
import subprocess

from experiments.protocol_pack.run import ROOT
from experiments.resident_io.formal import write_rom
from experiments.resident_io.traces import check
from .pipeline import compile_byte

HERE = Path(__file__).resolve().parent


def prove(out, *, ethernet=False, delayed=False):
    job = out / ("proof-delayed" if delayed else "proof-ieee" if ethernet else "proof-thomas")
    job.mkdir()
    image = compile_byte(ethernet=ethernet).image
    write_rom(job, image)
    depth = 30 if delayed else 440 if ethernet else 82
    define = "-DDELAYED" if delayed else "-DETHERNET" if ethernet else ""
    sby = f"""[options]
mode bmc
depth {depth}
timeout 450
vcd_sim on

[engines]
btor btormc

[script]
read_verilog -formal -sv {define} m1_engine.v m1_input_sync.v pipeline.sv
prep -top pipeline
memory_map
opt -full

[files]
{ROOT / 'src/m1_engine.v'}
{ROOT / 'src/m1_input_sync.v'}
{HERE / 'pipeline.sv'}
image.vh
"""
    (job / "check.sby").write_text(sby, encoding="ascii")
    with (job / "run.log").open("wb") as log:
        proc = subprocess.run(["sby", "-f", "check.sby"], cwd=job, stdout=log,
                              stderr=subprocess.STDOUT, timeout=480)
    log = (job / "run.log").read_text(encoding="utf-8")
    status = (job / "check/status").read_text(encoding="utf-8").split()[0]
    row = dict(depth=depth, status=status, solver="btor btormc", binary_sha256=image["binary_sha256"])
    if delayed:
        found = re.findall(r"failed assertion .*pipeline\.sv:.* step (\d+)", log)
        check(proc.returncode == 2 and status == "FAIL" and found == ["27"] and
              (job / "check/engine_0/trace.vcd").stat().st_size > 0, "missing feedback counterexample")
        row["step"] = int(found[0])
    else:
        check(proc.returncode == 0 and status == "PASS" and
              log.count(f"at bound k = {depth-1} UNSATISFIABLE") == 1, f"incomplete proof {job.name}")
    return row
