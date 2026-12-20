# SPDX-License-Identifier: Apache-2.0
"""Run a fresh, isolated A1 or A2 route under the matched E0114 constraints."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess

from experiments.dense_store import rtl
from experiments.four_op.qualify import RTL, eq, literal
from experiments.protocol_pack.run import ROOT, digest, run_cmd
from experiments.resident_io.traces import check
from experiments.routed_pareto import run_routed_pareto as flow
from experiments.routed_pareto.audit_routes import E92, FINAL, TOP, load
from experiments.routed_pareto.close import plugin
from experiments.routed_pareto.quality import quality
from experiments.routed_pareto.repair import stage_buffers
from experiments.routed_pareto.route_records import unpack
from tools.production_sram import verify

BENCH = "sha256:9e300db4db672314f6dc5394d19e4b7d5d72917588fa2a963ace1a8118391909"

# The bare A1 layout picked up a ninth load on _1483_ and _1632_ during
# antenna repair. Split distant sinks on all fifteen eight-load logic nets
# with rounded half-perimeter at least 400 um. Coordinates precede legalization.
LONG = [
    (266.76, 587.79, 4, "_5124_/B _5407_/A _5740_/A"),
    (207.36, 577.39, 4, "_4275_/C _4284_/A _4427_/C _4947_/B _5068_/A"),
    (205.92, 515.97, 4, "_4291_/A _5843_/B1 _5911_/B1 _5932_/B1 _5956_/B1 _5982_/B1"),
    (290.88, 542.43, 4, "_4395_/A _4711_/A1"),
    (253.56, 604.8, 4, "_5323_/A _6046_/A"),
    (216.12, 607.63, 4, "_4493_/A1 _4649_/B _4726_/A1 _6341_/A _6354_/A"),
    (252.24, 671.89, 4, "_4552_/A _4665_/A1"),
    (234.96, 467.77, 4, "_4838_/A _5448_/A _5455_/A _5530_/C1 _5531_/A1"),
    (304.2, 586.85, 4, "_6063_/A _6064_/A1"),
    (230.0, 609.0, 4, "_5897_/A _5910_/A _5945_/A _6520_/C1 _6542_/C1"),
    (207.36, 563.22, 4, "_5811_/A _6265_/A _6494_/A"),
    (243.72, 656.77, 4, "_6350_/A _6408_/A"),
    (250.2, 587.79, 4, "_6449_/A _6453_/A _6579_/A"),
    (184.8, 639.76, 4, "_6300_/B1 _6303_/B1 _6310_/B1 _6313_/B1 _6328_/B1"),
    (214.8, 670.95, 4, "_3581_/A _3582_/A2 _4447_/A _4766_/A1"),
]
MEMORY = [(223.28, 436.05, 4, "store.program_memory/A_MEN"),
          (213.59, 436.05, 4, "store.program_memory/A_ADDR[7]")]
for i, x in enumerate(("48.28", "93.24", "138.20", "183.16", "273.80", "318.76", "363.72", "408.68")):
    MEMORY.append((x, 436.05, 8, " ".join(f"store.program_memory/A_BM[{4*i+j}]" for j in range(4))))


def isolate(groups):
    """Generate E0096 statements and require the exact OpenROAD load names in order."""
    commands, lines = [], []
    for index, (x, y, size, sinks) in enumerate(groups):
        names, pins = [], []
        for name in sinks.split():
            cell, pin = name.split("/")
            names.append("{"+name+"}" if "[" in pin else name)
            pins.append("[e96_pick "+cell+" {"+pin+"}]")
        commands.append(f"e96_isolate [list {' '.join(pins)}] {x} {y} {size}")
        lines.append(f"RELIEF {index} {x} {y} {size} {' '.join(names)}")
    return "\n".join(commands), lines


# A2 alone overloaded a read output. Group the five largest read wires,
# each exceeding 0.035 pF in the original nominal SPEF, before pin loads.
READ = {
    1: (42.15, "_4916_/A1 _4610_/A0 _3505_/C _3417_/C"),
    2: (53.39, "_4622_/A0 _3505_/A _3417_/A _3283_/A1"),
    3: (64.63, "_4902_/A1 _4634_/A0 _3505_/D _3385_/A_N"),
    12: (165.79, "_5238_/A _4640_/A1 _3374_/C _3330_/B1"),
    29: (403.57, "_4660_/A3 _4162_/B _3779_/A _3287_/B1"),
}
REPAIRS = {("full", "branches"): isolate(LONG + MEMORY),
           ("seven", "read"): isolate([(x, 436.05, 8, pins) for x, pins in READ.values()])}


def identities(kind):
    hashes = rtl.identities(kind)
    check(set(hashes) == set(RTL), "wrong dense source set")
    return hashes


def identity_for(kind):
    return identities(kind)["m1_engine.v"]


def plan(kind, name):
    check(kind in rtl.IDS, "unknown dense engine")
    if name == "plain":
        return None, None, 0
    check((kind, name) in REPAIRS, "unknown repair")
    commands, lines = REPAIRS[kind, name]
    tcl = Path(flow.__file__).with_name("rebalance.tcl").read_text(encoding="utf-8")
    check(tcl.count("# PLAN") == 1, "changed repair script")
    return tcl.replace("# PLAN", commands), plugin(), len(lines)


def check_sources(folder, *, variant=None):
    folder = literal(folder)
    check(flow.resolve_work_root(folder) == folder, "unknown route")
    src = folder / "src"
    hashes = (variant.identities if variant else identities)(folder.name)
    check(set(hashes) == set(RTL), "unexpected design inputs")
    for name in set(flow.STATIC_SRC_FILES) | set(RTL):
        expected = hashes[name] if name in hashes else digest(ROOT / "src" / name)
        check(digest(literal(src / name)) == expected, "different source "+name)
    check(load(literal(src / "config_routed.json")) == unpack(E92 / "original.json.gz")["config"],
          "unmatched flow configuration")
    return hashes


def design(folder, *, variant=None):
    folder = literal(folder)
    hashes = check_sources(folder, variant=variant)
    net = literal(folder / "src/runs/routed/final" / FINAL["nl_v"])
    check(net.is_file() and net.stat().st_size > 0, "missing routed netlist")
    return folder, net, dict(engine=hashes["m1_engine.v"], sources=hashes, files={"nl_v": digest(net)})


def stage(kind, out, name="plain", *, variant=None):
    production = verify()
    tcl, extra, _ = (variant.plan if variant else plan)(kind, name)
    root = flow.resolve_work_root(literal(out))
    root.mkdir(parents=True, exist_ok=False)
    # The no_phase seed selects the same configuration as the held route.
    # Replace every Verilog file with the shared, canonical generator output.
    seed = root / "setup/no_phase"
    script = flow.stage_variant("no_phase", seed)
    folder = root / kind
    shutil.copytree(seed, folder)
    generated = (variant.sources if variant else rtl.sources)(kind)
    check(set(generated) == set(RTL), "unexpected generated files")
    for filename, code in generated.items():
        (folder / "src" / filename).write_bytes(code)
    old = seed.relative_to(ROOT).as_posix()
    new = folder.relative_to(ROOT).as_posix()
    runner = folder / script.name
    code = script.read_text(encoding="utf-8")
    check(code.count(old) == 1, "changed launcher")
    runner.write_bytes(code.replace(old, new).encode())
    if tcl:
        stage_buffers(folder, runner)
        (folder / "pin_repair.py").write_bytes(extra.encode())
        (folder / "pin_buffers.tcl").write_bytes(tcl.encode())
    check_sources(folder, variant=variant)
    check(verify() == production, "production drift")
    return folder, runner


def lint_command(folder):
    return ["docker", "run", "--rm", "--pull", "never", "--network", "none",
            "--cpus", "1", "--memory", "1500m", "--env", "HOME=/tmp",
            "--mount", f"type=bind,source={folder},target=/design,readonly",
            "--workdir", "/design/src", BENCH, "verilator", "--lint-only", "--top-module", TOP,
            *RTL, eq.SRAM_BB.name]


def run(kind, out, name, *, variant=None):
    production = verify()
    folder, runner = stage(kind, out, name, variant=variant)
    sources = check_sources(folder, variant=variant)
    run_cmd(lint_command(folder), folder, "lint", 120)
    print("Linted", kind, name, sources, flush=True)
    directory = "/workspace/" + folder.relative_to(ROOT).as_posix()
    command = ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--log-driver", "none",
               "--mount", f"type=bind,src={folder},target={directory}",
               "--mount", f"type=volume,source={flow.PDK_VOLUME},target=/pdk,readonly",
               "-w", directory, flow.LIBRELANE_IMAGE, "python3", f"{directory}/{runner.name}"]
    with (folder / "librelane_stdout.log").open("wb") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
    result = quality(load(folder / "src/runs/routed/final/metrics.json"))
    check(verify() == production and check_sources(folder, variant=variant) == sources, "route inputs changed")
    print(kind, name, result, flush=True)
    if result["status"] != "PASS_MEASURED_CHECKS":
        raise SystemExit("physical failure recorded")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--kind", required=True, choices=tuple(rtl.IDS))
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--plan", default="plain")
    args = cli.parse_args()
    run(args.kind, args.out, args.plan)
