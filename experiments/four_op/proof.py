# SPDX-License-Identifier: Apache-2.0
"""Reproduce necessity, projection and constructive proofs on isolated engine copies."""
from __future__ import annotations

import re
import subprocess

from experiments.protocol_pack.run import ROOT
from experiments.resident_io.formal import write_rom, run_sby
from experiments.resident_io.traces import check
from .subset import GROUPS, HERE, reduced

EXPOSE = " ".join("m1_engine/w:" + q for q in ("wait_timeout_jump", "wait_failure_pc",
                                               "phase_active", "phase_prepared"))


def run(job, top, *, mode="prove", depth=4, setup="", defines="", extra=(), step=None, claims=1):
    solver = "btor btormc" if mode == "bmc" else "smtbmc bitwuzla"
    resources = "\n".join(str(f) for f in extra)
    spec = f"""[options]
mode {mode}
depth {depth}
timeout 840
vcd_sim on

[engines]
{solver}

[script]
read_verilog -formal -sv m1_engine.v
{setup}
read_verilog -formal -sv {defines} {top}.sv
prep -top {top}
memory_map
opt -full

[files]
{ROOT / 'src/m1_engine.v'}
{HERE / (top + '.sv')}
{resources}
"""
    (job / "check.sby").write_text(spec, encoding="utf-8")
    with (job / "run.log").open("wb") as log:
        proc = subprocess.run(["sby", "-f", "check.sby"], cwd=job, stdout=log,
                              stderr=subprocess.STDOUT, timeout=920)
    status = (job / "check/status").read_text().split()[0]
    log = (job / "run.log").read_text(encoding="utf-8")
    print(job.name, mode, status, flush=True)
    row = dict(mode=mode, depth=depth, status=status, solver=solver)
    if step is not None:
        failures = re.findall(rf"failed assertion .*{top}\.sv:.* step (\d+)", log)
        check(status == "FAIL" and proc.returncode == 2 and failures and
              set(map(int, failures)) == {step} and (job / "check/engine_0/trace.vcd").stat().st_size > 0,
              (job.name, "wrong counterexample", failures))
        row["failed_step"] = step
    else:
        check(status == "PASS" and proc.returncode == 0, f"{job.name} inconclusive")
        if mode == "prove":
            check("successful proof by k-induction" in log, "missing induction")
        else:
            check(log.count(f"at bound k = {depth-1} UNSATISFIABLE") == claims, "incomplete BMC")
            row["checked_assertions"] = claims
    return row


def requirement(out, group, *, control=False):
    check(group in GROUPS, "unexpected exclusion")
    job = out / (group.lower() + ("-control" if control else ""))
    job.mkdir()
    pair = group == "NO_WAIT_PIN"
    flags = f"-D{group}" + (" -DCONTROL" if control else "")
    # When the alphabet restriction is removed require the corresponding
    # observation to become reachable.
    step = {"NO_HALT": 3, "NO_WAIT_PIN": 2, "NO_SET_DRIVE": 3, "NO_RECEIVE": 9}[group]
    return run(job, "pair" if pair else "necessity",
               setup=f"expose {EXPOSE}" if pair else "", defines=flags,
               mode="bmc" if control else "prove", depth=12 if control else 4,
               step=step if control else None)


def projection(out, *, alias=False):
    job = out / ("burst-alias" if alias else "projection")
    job.mkdir()
    (job / "reduced.v").write_bytes(reduced(alias=alias))
    script = f"""expose {EXPOSE}
rename m1_engine golden_engine
read_verilog -formal -sv reduced.v
expose {EXPOSE}
rename m1_engine reduced_engine
rename golden_engine m1_engine"""
    return run(job, "pair", mode="bmc" if alias else "prove", setup=script,
               defines="-DPROJECTION" + (" -DCONTROL" if alias else ""), extra=["reduced.v"],
               step=2 if alias else None)


def recovery(out, image, *, cover=False):
    """Identical pin observer to E0091. The PC relations belong to this binary."""
    job = out / ("recovery-cover" if cover else "recovery")
    job.mkdir()
    write_rom(job, image)
    task = "cover" if cover else "prove"
    depth = 40 if cover else 24
    solver = "btor btormc" if cover else "smtbmc bitwuzla"
    flags = "" if cover else "-DINDUCTION"
    spec = f"""[options]
mode {task}
vcd_sim on
depth {depth}
timeout 720

[engines]
{solver}

[script]
read_verilog -formal -sv m1_engine.v
expose {EXPOSE}
read_verilog -formal -sv {flags} -DSPI properties.sv
prep -top resident_properties
memory_map
opt -full

[files]
{ROOT / 'src/m1_engine.v'}
{HERE.parent / 'resident_io/properties.sv'}
{HERE / 'strengthen.svh'}
image.vh
"""
    return run_sby(job, spec, task, solver, depth, image=image, covers=2)


def stream(out, image, *, cover=False):
    """Prove repeated interrupted prefixes and a successful eventual request."""
    job = out / ("stream-cover" if cover else "stream")
    job.mkdir()
    write_rom(job, image)
    if not cover:
        return run(job, "stream", setup=f"expose {EXPOSE}", depth=10, extra=["image.vh"])
    depth = 300
    spec = f"""[options]
mode cover
vcd_sim on
depth {depth}
timeout 480

[engines]
btor btormc

[script]
read_verilog -formal -sv m1_engine.v
expose {EXPOSE}
read_verilog -formal -sv stream.sv
prep -top stream
memory_map
opt -full

[files]
{ROOT / 'src/m1_engine.v'}
{HERE / 'stream.sv'}
image.vh
"""
    return run_sby(job, spec, "cover", "btor btormc", depth, image=image, covers=3)


def exchange(out, image):
    # SHIFT_STEP commits during the final low half. Reuse the same
    # request, response, clocks, pin checks and end deadline from E0091.
    job = out / "exchange"
    job.mkdir()
    write_rom(job, image)
    code = (HERE.parent / "resident_io/exchange.sv").read_text(encoding="utf-8")
    check(code.count("half == 15 && age == 2") == 1, "commit convention changed")
    (job / "exchange.sv").write_text(code.replace("half == 15 && age == 2",
                                                "half == 14 && age == 2"), encoding="ascii")
    spec = f"""[options]
mode bmc
depth 280
timeout 840
vcd_sim on

[engines]
btor btormc

[script]
read_verilog -formal -sv m1_engine.v exchange.sv
prep -top exchange
memory_map
opt -full

[files]
{ROOT / 'src/m1_engine.v'}
exchange.sv
image.vh
"""
    return run_sby(job, spec, "bmc", "btor btormc", 280, image=image)
