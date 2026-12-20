# SPDX-License-Identifier: Apache-2.0
"""Stage a second implementation under the original physical conditions."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from experiments.four_op import route as base
from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from experiments.routed_pareto.close import plugin, run_flow
from experiments.routed_pareto.repair import stage_buffers
from .engine import engine, KEYS

REPAIRS = {
    # The trimmed controller reproduced the original high address slew.
    ("four", "address"): base.REPAIRS["four", "address"],
    # The split route failed slew on the high write bit at all corners
    # and read capacitance on the same bit at fast and typical corners.
    ("split5", "data31"): ("""e96_isolate [list [e96_pick store.program_memory {A_DIN[31]}]] 433.38 436.05 4
e96_read_net 31 426.05""", 2),
}
# The first repair moved a fast-corner capacitance violation to DOUT26.
# Apply the G18 threshold to that layout's remaining high-wire loads.
# Only DOUT26 and DOUT30 exceed 0.040 pF of extracted wire capacitance.
REPAIRS["split5", "wide"] = (REPAIRS["split5", "data31"][0]+"""
e96_read_net 26 369.85
e96_read_net 30 414.81""", 4)
# Rerouting cleared all read limits but pushed DIN23 past the slow slew
# limit by 0.010147 ns. Isolate the SRAM load on that NOR2 output.
REPAIRS["split5", "write23"] = (REPAIRS["split5", "wide"][0]+"""
e96_isolate [list [e96_pick store.program_memory {A_DIN[23]}]] 343.46 436.05 4""", 5)


def identity_for(key):
    return sha256(engine(key)).hexdigest()


def plan(key, name):
    check(key in KEYS, "unknown controller")
    if name == "plain":
        return None, None, 0
    check((key, name) in REPAIRS, "unknown repair plan")
    commands, count = REPAIRS[key, name]
    template = Path(base.flow.__file__).with_name("rebalance.tcl").read_text(encoding="utf-8")
    return template.replace("# PLAN", commands), plugin(), count


def stage(out, key, name):
    tcl, step, _ = plan(key, name)
    folder, launcher, lock = base.stage(out, key)
    target = folder / "src/m1_engine.v"
    check(digest(target) == base.identity_for(key), "changed reference")
    target.write_bytes(engine(key))
    check(digest(target) == identity_for(key), "failed to stage reduction")
    if tcl:
        stage_buffers(folder, launcher)
        (folder / "pin_repair.py").write_bytes(step.encode())
        (folder / "pin_buffers.tcl").write_bytes(tcl.encode())
    return folder, launcher, lock


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--design", choices=KEYS, required=True)
    cli.add_argument("--plan", default="plain")
    cli.add_argument("--stage-only", action="store_true")
    args = cli.parse_args()
    design, launcher, production = stage(args.out, args.design, args.plan)
    print("Staged", design, identity_for(args.design))
    if not args.stage_only:
        run_flow(design, launcher, production)
