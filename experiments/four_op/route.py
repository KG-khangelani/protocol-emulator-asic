# SPDX-License-Identifier: Apache-2.0
"""Route an isolated, decoder-only reduction on the common E0075 floorplan."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import shutil

from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from experiments.routed_pareto import run_routed_pareto as flow
from experiments.routed_pareto.audit_routes import E92, load
from experiments.routed_pareto.close import plugin, run_flow
from experiments.routed_pareto.repair import stage_buffers
from experiments.routed_pareto.route_records import unpack
from tools.production_sram import verify
from .split import engine as split_engine
from .subset import reduced

KEY = "four"
DESIGNS = {KEY: reduced, "split5": split_engine}
REPAIRS = {
    # Slow-corner slew on the address load after the initial four-class route.
    ("four", "address"): (
        "e96_isolate [list [e96_pick store.program_memory {A_ADDR[7]}]] 213.59 436.05 4", 1),
}
# The address repair met slew but antenna repair gave _4797_ a ninth
# load. Drive its eastern cluster together, leaving two local sinks.
REPAIRS["four", "east"] = (REPAIRS["four", "address"][0] + """
e96_isolate [list [e96_pick _5227_ A] [e96_pick _5236_ A] [e96_pick _5253_ B] \
    [e96_pick _5304_ A] [e96_pick _5309_ A] [e96_pick _5311_ A]] 205.92 608.58 4""", 2)
# The first split layout exceeded capacitance on the high data bit at
# all corners and slew on all 32 write-mask pins at the slow corner.
REPAIRS["split5", "mask"] = ("""e96_read_net 31 426.05
foreach {i x} {0 48.28 4 93.24 8 138.20 12 183.16 16 273.80 20 318.76 24 363.72 28 408.68} {
    set bits {}
    for {set j $i} {$j < $i+4} {incr j} {
        lappend bits [e96_pick store.program_memory [format {A_BM[%d]} $j]]
    }
    e96_isolate $bits $x 436.05 8
}""", 9)


def engine(key):
    check(key in DESIGNS, "expected a minimum controller")
    return DESIGNS[key]()


def identity_for(key):
    return hashlib.sha256(engine(key)).hexdigest()


def plan(key, name):
    check(key in DESIGNS, "unknown controller")
    if name == "plain":
        return None, None, 0
    check((key, name) in REPAIRS, "unknown repair plan")
    commands, count = REPAIRS[key, name]
    template = Path(flow.__file__).with_name("rebalance.tcl").read_text(encoding="utf-8")
    return template.replace("# PLAN", commands), plugin(), count


def stage(out, key=KEY, name="plain"):
    """Reuse the staging code and replace the generated engine in a new folder."""
    lock = verify()
    tcl, step, _ = plan(key, name)
    root = flow.resolve_work_root(out)
    root.mkdir(parents=True, exist_ok=False)
    seed = root / "setup/no_phase"
    script = flow.stage_variant("no_phase", seed)
    folder = root / key
    shutil.copytree(seed, folder)
    src = folder / "src"
    (src / "m1_engine.v").write_bytes(engine(key))
    check(digest(src / "m1_engine.v") == identity_for(key), "staged engine mismatch")
    expected = unpack(E92 / "original.json.gz")["config"]
    check(load(src / "config_routed.json") == expected, "unmatched flow config")
    runner = folder / script.name
    old_path = seed.relative_to(flow.ROOT).as_posix()
    new_path = folder.relative_to(flow.ROOT).as_posix()
    code = script.read_text(encoding="utf-8")
    check(code.count(old_path) == 1, "unexpected runner")
    runner.write_bytes(code.replace(old_path, new_path).encode())
    if tcl:
        stage_buffers(folder, runner)
        (folder / "pin_repair.py").write_bytes(step.encode())
        (folder / "pin_buffers.tcl").write_bytes(tcl.encode())
    check(lock == verify(), "production drift")
    return folder, runner, lock


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--design", choices=DESIGNS, default=KEY)
    cli.add_argument("--plan", default="plain")
    cli.add_argument("--stage-only", action="store_true")
    args = cli.parse_args()
    design, launcher, baseline = stage(args.out, args.design, args.plan)
    print("Staged", design, identity_for(args.design))
    if not args.stage_only:
        run_flow(design, launcher, baseline)
