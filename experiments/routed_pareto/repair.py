# SPDX-License-Identifier: Apache-2.0
"""Run a matched post-global-route repair in a new isolated experimental tree."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess

from tools.assembler import json_bytes
from tools.production_sram import verify
from . import run_routed_pareto as flow

OPTIONS = {
    "RUN_POST_GRT_DESIGN_REPAIR": True,
    "GRT_DESIGN_REPAIR_MAX_SLEW_PCT": 25,
    "GRT_DESIGN_REPAIR_MAX_CAP_PCT": 25,
    "RUN_POST_GRT_RESIZER_TIMING": True,
}
ALLOWED = ("gpio_only_5op_floor", *flow.DEFAULT_ROUTED_VARIANTS)


def pin_script(*, wide=False):
    """Keep the original six-pin attempt reproducible. Add the read nets above 40 fF."""
    script = Path(__file__).with_name("pin_buffers.tcl").read_text(encoding="utf-8")
    if wide:
        end = "    {A_DOUT[23]} 336.130 output 4"
        extra = """    {A_DOUT[16]} 257.450 output 3
    {A_DOUT[17]} 268.690 output 4
    {A_DOUT[19]} 291.170 output 4
    {A_DOUT[26]} 369.850 output 4
    {A_DOUT[31]} 426.050 output 3"""
        if script.count(end) != 1 or script.count("$index != 6") != 1:
            raise ValueError("unknown pin selection template")
        script = script.replace(end, end + "\n" + extra).replace("$index != 6", "$index != 11")
        script = script.replace("Expected six", "Expected eleven")
    return script


def pin_plugin(*, wide=False):
    template = Path(__file__).with_name("pin_repair.py").read_text(encoding="utf-8")
    if wide:
        return template.replace("six GPIO-only", "eleven GPIO-only").replace("five SRAM", "ten SRAM")
    return template


def stage_buffers(folder: Path, runner: Path, *, wide=False):
    text = runner.read_text(encoding="utf-8")
    hook = "flow_cls = Flow.factory.get('SramPortsClassic')"
    if text.count(hook) != 1:
        raise ValueError("unknown runner entry point")
    (folder / "pin_repair.py").write_bytes(pin_plugin(wide=wide).encode())
    (folder / "pin_buffers.tcl").write_bytes(pin_script(wide=wide).encode())
    runner.write_text(text.replace(hook, "import pin_repair\nflow_cls = Flow.factory.get('IsolatedPins')"),
                      encoding="utf-8", newline="\n")


def repair(root: Path, key: str, *, pin_buffers=False, wide=False):
    production = verify()
    if key not in ALLOWED:
        raise ValueError("expected an archived 5-op, 7-op or extended 9-op variant")
    if (pin_buffers or wide) and key != "gpio_only_5op_floor":
        raise ValueError("pin selection is specific to the GPIO-only netlist")
    root = flow.resolve_work_root(root)
    if root == flow.ROUTED_WORK_ROOT:
        raise ValueError("use a new subdirectory for a repair")
    root.mkdir(parents=True, exist_ok=False)
    folder = root / key
    runner = flow.stage_variant(key, folder)
    src = folder / "src"
    e72 = flow.ROOT / "evidence/E0072-isa-pareto-ablation/pareto_report.json"
    expected = json.loads(e72.read_bytes())["variants"][key]["m1_engine_sha256"]
    if flow.sha256_file(src / "m1_engine.v") != expected:
        raise ValueError("E0072 variant changed")
    config = src / "config_routed.json"
    original = json.loads(config.read_bytes())
    if pin_buffers or wide:
        stage_buffers(folder, runner, wide=wide)
    else:
        config.write_bytes(json_bytes({**original, **OPTIONS}))
    print(key, "11 buffers" if wide else "6 buffers" if pin_buffers else OPTIONS, folder, flush=True)
    directory = "/workspace/" + folder.relative_to(flow.ROOT).as_posix()
    command = ["docker", "run", "--rm", "--network", "none",
               "--mount", f"type=bind,src={folder},target={directory}",
               "--mount", f"type=volume,source={flow.PDK_VOLUME},target=/pdk,readonly",
               "-w", directory, flow.LIBRELANE_IMAGE, "python3", f"{directory}/{runner.name}"]
    with (folder / "librelane_stdout.log").open("wb") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
    if not (src / "runs/routed/final/metrics.json").is_file():
        raise RuntimeError("missing final routed metrics")
    summary = flow.run_variant_pnr(key, root, flow.extract_lef_sizes(root), reuse_existing=True)
    if production != verify():
        raise ValueError("production lock changed")
    (root / "result.json").write_bytes(json_bytes({key: summary}))
    print("ROUTE_COMPLETE_REQUIRES_AUDIT", root / "result.json")
    if summary["quality"]["status"] != "PASS_MEASURED_CHECKS":
        raise SystemExit("route failed measured checks")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("variant", choices=ALLOWED)
    cli.add_argument("--out", type=Path, required=True, help="fresh directory below build/routed_pareto")
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--pin-buffers", action="store_true", help="buffer the original six rule violations")
    group.add_argument("--wide", action="store_true", help="include every original read wire above 40 fF")
    args = cli.parse_args()
    repair(args.out, args.variant, pin_buffers=args.pin_buffers, wide=args.wide)
