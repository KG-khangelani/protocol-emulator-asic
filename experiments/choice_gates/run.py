# SPDX-License-Identifier: Apache-2.0
"""A3 functional gates on the complete G49 public sequence including all the retry histories."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.choice_route import price
from experiments.dense_gates import public
from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.traces import check
from experiments.timed_choice import hdl, rtl, run as choice, workloads
from tools.assembler import json_bytes

EVIDENCE = price.E122
STATUS = "PASS_CHOICE_PUBLIC_GATES"


def experiment(folder=EVIDENCE, *, out=None, pdk=None, netlist=None):
    check((out is None) == (pdk is None) == (netlist is None), "partial A3 inputs")
    source = Path(__file__).resolve()
    inputs = public.inputs(source, folder)
    physical = public.confirm(price, folder, "PASS_CHOICE_ROUTE")
    row, digest = public.material(choice)
    selected = physical["selected"]
    cases = {"choice": (row["model"], lambda d: workloads.run(d, workloads.suite()))}

    def build(d, identity):
        return hdl.build(d, pdk=pdk, netlist=netlist, qualified=identity)

    result = public.qualify(physical["routes"][selected], rtl.identities(), cases, choice.EDGES,
                            out=out, build=build if out else None)
    if out:
        check(public.inputs(source, folder) == inputs and public.material(choice)[1] == digest
              and public.confirm(price, folder, "PASS_CHOICE_ROUTE") == physical, "A3 drift")
    return dict(schema="choice-public-gates-v1", status=STATUS, inputs=inputs, selected=selected,
                workload_sha256=digest, **result)


def replay_audit(folder=EVIDENCE):
    result = experiment(folder)
    check(json_bytes(result) == (folder / "gates.json").read_bytes(), "E0122 gate receipt mismatch")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--netlist", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    if args.out:
        if not (args.netlist and args.pdk_root):
            cli.error("use --netlist and --pdk-root with --out")
        dest = fresh_output(args.out)
        receipt = experiment(out=dest, pdk=args.pdk_root, netlist=args.netlist)
        public.write(dest, EVIDENCE, receipt, args.compare)
    elif args.netlist or args.pdk_root or args.compare:
        cli.error("gate inputs require --out")
    else:
        print("VERIFIED", replay_audit()["status"])
