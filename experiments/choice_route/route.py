# SPDX-License-Identifier: Apache-2.0
"""Isolated A3 route under the E0119 A2 physical configuration."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from experiments.dense_route import route as previous
from experiments.four_op.qualify import literal
from experiments.protocol_pack.run import ROOT, digest, run_cmd
from experiments.resident_io.traces import check
from experiments.routed_pareto import run_routed_pareto as flow
from experiments.routed_pareto.audit_routes import load
from experiments.routed_pareto.close import plugin
from experiments.routed_pareto.quality import quality
from experiments.timed_choice import rtl as a3
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import relief

KEY = "a3"
BENCH = previous.BENCH
lint_command = previous.lint_command
rtl = SimpleNamespace(IDS={KEY: a3.ID})
REPAIRS = {(KEY, "relief"): previous.isolate(relief.GROUPS)}


def identities(kind):
    check(kind == KEY, "expected A3")
    return a3.identities()


def sources(kind):
    check(kind == KEY, "expected A3")
    return a3.sources()


def inventory(kind):
    from experiments.dense_route.proof import inventory as reference
    check(kind == KEY, "expected A3 state")
    return reference("seven")


def plan(kind, name):
    check(kind == KEY, "expected A3")
    if name == "plain":
        return None, None, 0
    check((kind, name) in REPAIRS, "unknown repair")
    commands, lines = REPAIRS[kind, name]
    tcl = Path(flow.__file__).with_name("rebalance.tcl").read_text(encoding="utf-8")
    check(tcl.count("# PLAN") == 1, "changed repair script")
    return tcl.replace("# PLAN", commands), plugin(), len(lines)


def check_sources(folder):
    return previous.check_sources(folder, variant=sys.modules[__name__])


def design(folder):
    return previous.design(folder, variant=sys.modules[__name__])


def stage(out, name="plain"):
    root = flow.resolve_work_root(literal(out))
    check(root.parent == flow.ROUTED_WORK_ROOT and root.name.startswith("choice-"), "expected choice-*")
    return previous.stage(KEY, root, name, variant=sys.modules[__name__])


def command(folder, runner):
    directory = "/workspace/" + folder.relative_to(ROOT).as_posix()
    return ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--log-driver", "none",
            "--cpus", "4", "--memory", "6g", "--mount", f"type=bind,src={folder},target={directory}",
            "--mount", f"type=volume,source={flow.PDK_VOLUME},target=/pdk,readonly",
            "-w", directory, flow.LIBRELANE_IMAGE, "python3", f"{directory}/{runner.name}"]


def run(out, name):
    production = verify()
    folder, runner = stage(out, name)
    sources = check_sources(folder)
    run_cmd(lint_command(folder), folder, "lint", 120)
    print("Linted", KEY, name, sources, flush=True)
    cmd = command(folder, runner)
    log = folder / "librelane_stdout.log"
    with log.open("wb") as stream:
        proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, check=False)
    receipt = dict(command=cmd, returncode=proc.returncode, log_sha256=digest(log),
                   runner_sha256=digest(runner), sources=sources)
    (folder / "route.json").write_bytes(json_bytes(receipt))
    check(proc.returncode == 0, "incomplete physical run, inspect " + str(log))
    result = quality(load(folder / "src/runs/routed/final/metrics.json"))
    check(verify() == production and check_sources(folder) == sources, "route inputs changed")
    print(KEY, name, result, flush=True)
    if result["status"] != "PASS_MEASURED_CHECKS":
        raise SystemExit("physical failure recorded")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--plan", default="plain")
    args = cli.parse_args()
    run(args.out, args.plan)
