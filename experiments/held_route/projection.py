# SPDX-License-Identifier: Apache-2.0
"""Prove the decoder and constant register edits in two separate comparisons."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.four_op.proof import EXPOSE
from experiments.four_op.qualify import RTL
from experiments.four_op.lockstep import MACRO
from experiments.isa_pareto.run_pareto import replace_once
from experiments.protocol_pack.run import ROOT, digest, fresh_output, run_cmd
from experiments.resident_io.formal import run_sby
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import TOP, sha
from tools.assembler import json_bytes
from tools.production_sram import verify
from .engine import engine, original

PAIR = Path(__file__).with_name("pair.sv")
JOBS = {
    "decode": ("prove", 6, ""),
    "period": ("prove", 6, "-DSAME_WORD"),
    "examples": ("cover", 16, "-DWITNESSES"),
    "alias": ("bmc", 8, "-DCONTROL"),
    "destructive": ("bmc", 8, "-DCONTROL"),
}
FAILURES = {"alias": 2, "destructive": 4}


def sources():
    ref, decoder, rtl = original(), engine(constant=False), engine()
    alias = replace_once(rtl.decode(), "wire shift_manual_valid = !instruction[21] &&",
                         "wire shift_manual_valid = !instruction_shift_burst &&", "burst alias").encode()
    drop = replace_once(rtl.decode(), "if (!preserve_shift) begin",
                        "if (1'b1) begin", "destructive jump").encode()
    return {"decode": (ref, decoder), "period": (decoder, rtl), "examples": (ref, rtl),
            "alias": (ref, alias), "destructive": (ref, drop)}


def specification(name):
    mode, depth, flags = JOBS[name]
    solver = "smtbmc bitwuzla"
    script = []
    for role in ("reference", "candidate"):
        script += [f"read_verilog -formal -sv {role}.v", "expose "+EXPOSE, f"rename m1_engine {role}_engine"]
    script += [" ".join(["read_verilog -formal -sv", *flags.split(), "pair.sv"]),
               "prep -top pair", "memory_map", "opt -full"]
    spec = ["[options]", "mode "+mode, f"depth {depth}", "vcd_sim on", "timeout 600", "[engines]",
            solver, "[script]", *script, "[files]", "reference.v", "candidate.v", "pair.sv"]
    return spec, script, solver


def lint_files():
    return {name: engine() if name == "m1_engine.v" else (ROOT / "src" / name).read_bytes()
            for name in (*RTL, MACRO+".vh")}


def lint_command(folder):
    return ["verilator", "--lint-only", "--top-module", TOP,
            *(str(folder / name) for name in (*RTL, MACRO+".vh"))]


def run(directory):
    production = verify()
    out = fresh_output(directory)
    for name, code in lint_files().items():
        (out / name).write_bytes(code)
    run_cmd(lint_command(out), out, "lint", 120)
    run_cmd(["verilator", "--version"], out, "version", 30)
    monitor = PAIR.read_bytes()
    all_sources = sources()
    results = {}
    for name, (ref, candidate) in all_sources.items():
        mode, depth, _ = JOBS[name]
        job = out / name
        job.mkdir()
        for file, code in (("reference.v", ref), ("candidate.v", candidate), ("pair.sv", monitor)):
            (job / file).write_bytes(code)
        spec, _, solver = specification(name)
        results[name] = run_sby(job, "\n".join(spec)+"\n", mode, solver, depth,
                                failure=("pair", FAILURES[name]) if name in FAILURES else None,
                                covers=5 if mode == "cover" else 0)
    check(production == verify() and sources() == all_sources and PAIR.read_bytes() == monitor,
          "projection inputs changed")
    result = dict(status="PASS_HELD_PROJECTION", engine_sha256=digest(out / "m1_engine.v"),
                  production_profile=production["profile_sha256"], monitor_sha256=sha(monitor),
                  sources={k: [sha(src) for src in pair] for k, pair in all_sources.items()}, jobs=results)
    (out / "projection.json").write_bytes(json_bytes(result))
    print(result["status"], result["jobs"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    run(cli.parse_args().out)
