# SPDX-License-Identifier: Apache-2.0
"""Compare the accepted B1 gates with three independent public campaigns."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.rows_route import price
from experiments.dense_gates import public
from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.traces import check
from experiments.rows_service import bridge, run as standalone
from experiments.timed_rows import hdl, rtl, run as core
from tools.assembler import json_bytes

EVIDENCE = price.E126
STATUS = "PASS_ROWS_PUBLIC_GATES"


def experiment(folder=EVIDENCE, *, out=None, pdk=None, netlist=None):
    check((out is None) == (pdk is None) == (netlist is None), "partial B1 inputs")
    source = Path(__file__).resolve()
    inputs = public.inputs(source, folder)
    physical = public.confirm(price, folder, "PASS_ROWS_ROUTE")
    selected = physical["selected"][price.route.KEY]
    modules = {"rows": (core, core.workloads.vectors), "standalone": (standalone, standalone.profiles.vectors),
               "bridge": (bridge, bridge.arm_cases.vectors)}
    cases, digests = {}, {}
    for name, (module, generate) in modules.items():
        record, digest = public.material(module)
        cases[name] = (record["model"], generate)
        digests[name] = digest

    def build(d, identity):
        return hdl.build(d, pdk=pdk, netlist=netlist, qualified=identity)

    total = sum(module.EDGES for module, _ in modules.values())
    result = public.qualify(physical["routes"][selected], rtl.identities(), cases, total,
                            out=out, build=build if out else None)
    if out:
        check(public.inputs(source, folder) == inputs
              and all(public.material(m)[1] == digests[k] for k, (m, _) in modules.items())
              and public.confirm(price, folder, "PASS_ROWS_ROUTE") == physical, "B1 drift")
    return dict(schema="rows-public-gates-v1", status=STATUS, inputs=inputs, selected=selected,
                workloads_sha256=digests, **result)


def replay_audit(folder=EVIDENCE):
    result = experiment(folder)
    check(json_bytes(result) == (folder / "gates.json").read_bytes(), "E0126 gate receipt mismatch")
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
