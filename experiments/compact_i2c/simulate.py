# SPDX-License-Identifier: Apache-2.0
"""Run just the compact matrix with the pinned G55 hardware and bus transport."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, run_cmd
from experiments.resident_io.traces import check
from experiments.rows_i2c import simulate as prior
from experiments.timed_choice.assembler import bind
from . import cases

MODULE = "COCOTB_TEST_MODULES=test_compact_i2c_public"


def inputs():
    lock = prior.inputs()
    files = [cases.PROGRAM, Path(cases.__file__), Path(__file__),
             ROOT/"test/test_compact_i2c_public.py", ROOT/"docs/specs/compact-i2c.md"]
    lock["sources"].update({p.relative_to(ROOT).as_posix(): digest(p) for p in files})
    return lock


def invoke(cmd, folder, label, limit, env):
    """Select only the compact cocotb module, retaining G55's build and result checks."""
    original = "COCOTB_TEST_MODULES=test_rows_i2c_public"
    check(cmd.count(original) == 1 and env.pop("ROWS_I2C_BUS") == "1", "changed G55 backend")
    cmd[cmd.index(original)] = MODULE
    env["COMPACT_I2C_BUS"] = "1"
    return run_cmd(cmd, folder, label, limit, env)


run = bind(prior.run, inputs=inputs, check_stage=bind(prior.check_stage, inputs=inputs),
           backend=bind(prior.backend, cases=cases.cases, run_cmd=invoke))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--smoke", action="store_true")
    cli.add_argument("--only", choices=prior.RTL)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--netlist", type=Path)
    cli.add_argument("--qualified")
    args = cli.parse_args()
    gate = None
    if any((args.pdk_root, args.netlist, args.qualified)):
        if args.only or not all((args.pdk_root, args.netlist, args.qualified)):
            cli.error("the gate run needs --pdk-root, --netlist and --qualified, without --only")
        gate = (args.pdk_root.resolve(), args.netlist.resolve(), args.qualified)
    run(args.out, smoke=args.smoke, only=args.only, gate=gate)
