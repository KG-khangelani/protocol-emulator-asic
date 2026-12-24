# SPDX-License-Identifier: Apache-2.0
"""Reroute one E0075 architecture with local buffer changes in a fresh tree."""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import subprocess

from tools.production_sram import verify
from . import run_routed_pareto as flow
from .audit_routes import E72, E92, ARCHIVED
from .repair import pin_plugin, stage_buffers

HERE = Path(__file__).resolve().parent
SEVEN, EXTENDED = ARCHIVED
PLANS = {
    "seven": (SEVEN, "e96_split _5557_ _5561_ A 124.0 469.0"),
    "extended": (EXTENDED, """e96_split _5062_ _5651_ B2 454.0 541.0
e96_split _7014_ _7015_ B1 342.0 602.0
e96_split _5055_ sram_input_buffer_6794 A 514.0 447.0
e96_isolate [list [e96_pick _7456_ C] [e96_pick _7440_ D] [e96_pick _7437_ B]] 277.0 590.0 4
e96_isolate [list [e96_pick store.program_memory {A_ADDR[7]}]] 213.59 436.05 4
e96_isolate [list [e96_pick store.program_memory {A_DIN[19]}]] 298.50 436.05 4
e96_isolate [list [e96_pick store.program_memory {A_DIN[23]}]] 343.46 436.05 4
foreach {i x} {0 30.91 1 42.15 3 64.63 4 75.87 19 291.17 31 426.05} {e96_read_net $i $x}
foreach {i x} {0 48.28 4 93.24 8 138.20 12 183.16 16 273.80 20 318.76 24 363.72 28 408.68} {
    set bits {}
    for {set j $i} {$j < $i+4} {incr j} {
        lappend bits [e96_pick store.program_memory [format {A_BM[%d]} $j]]
    }
    e96_isolate $bits $x 436.05 8
}"""),
}
# After fixing the original long branch, detailed routing added a diode
# on _3661_/X. Take both far western sinks off that eight-load net.
PLANS["seven-pair"] = (SEVEN, PLANS["seven"][1] + """
e96_isolate [list [e96_pick _3797_ B] [e96_pick _4869_ A1]] 247.0 561.0 4""")
# The next route repaired both, but the eastward _5130_ branch picked
# up a diode. Its other seven sinks are all within 62 um of their source.
PLANS["seven-triple"] = (SEVEN, PLANS["seven-pair"][1] + """
e96_split _5130_ _5252_ A 130.0 534.0""")


def script(plan):
    template = (HERE / "rebalance.tcl").read_text(encoding="utf-8")
    return template.replace("# PLAN", PLANS[plan][1])


def plugin():
    return pin_plugin().replace("six GPIO-only SRAM nets", "identified long branches").replace(
        "Isolate five SRAM read loads and drive the slow write pin", "Rebalance E0075 routes before antenna repair")


def reroute(plan, out):
    before = verify()
    key = PLANS[plan][0]
    root = flow.resolve_work_root(out)
    root.mkdir(parents=True, exist_ok=False)
    folder = root / key
    runner = flow.stage_variant(key, folder)
    src = folder / "src"
    if flow.sha256_file(src / "m1_engine.v") != json.loads(E72.read_bytes())["variants"][key]["m1_engine_sha256"]:
        raise ValueError("wrong staged engine")
    cfg = json.loads(gzip.decompress((E92 / f"{key}.json.gz").read_bytes()))["config"]
    if json.loads((src / "config_routed.json").read_bytes()) != cfg:
        raise ValueError("changed flow configuration")
    stage_buffers(folder, runner)
    (folder / "pin_repair.py").write_bytes(plugin().encode())
    (folder / "pin_buffers.tcl").write_bytes(script(plan).encode())
    run_flow(folder, runner, before)


def run_flow(folder, runner, before):
    """Allow LibreLane to write only the dedicated experiment directory."""
    directory = "/workspace/" + folder.relative_to(flow.ROOT).as_posix()
    cmd = ["docker", "run", "--rm", "--network", "none", "--log-driver", "none",
           "--mount", f"type=bind,src={folder},target={directory}",
           "--mount", f"type=volume,source={flow.PDK_VOLUME},target=/pdk,readonly",
           "-w", directory, flow.LIBRELANE_IMAGE, "python3", f"{directory}/{runner.name}"]
    print(folder, flush=True)
    with (folder / "librelane_stdout.log").open("wb") as report:
        subprocess.run(cmd, stdout=report, stderr=subprocess.STDOUT, check=True)
    from .quality import quality
    result = quality(json.loads((folder / "src/runs/routed/final/metrics.json").read_bytes()))
    print(result["status"], result["checks"], result["worst"])
    if verify() != before:
        raise ValueError("production drift")
    if result["status"] != "PASS_MEASURED_CHECKS":
        raise SystemExit("physical failure recorded")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plan", choices=PLANS)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    reroute(args.plan, args.out)
