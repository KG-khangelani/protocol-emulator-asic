# SPDX-License-Identifier: Apache-2.0
"""G47. Run all retained A1 and A2 public campaigns on the two electrically accepted netlists."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.byte_reply import run as byte
from experiments.center_layout import run as center
from experiments.dense_route import price
from experiments.dense_store import hdl, rtl, run as store
from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from . import public

EVIDENCE = price.E119
STATUS = "PASS_DENSE_PUBLIC_GATES"
EDGES = {"full": 205221+880129, "seven": 187785+880129+418625}


def records():
    return {k: public.material(m) for k, m in (("store", store), ("byte", byte), ("center", center))}


def programs(kind, rows):
    check(kind in EDGES, "unknown circuit")
    cases = {
        "store": (rows["store"][0]["model"][kind], lambda d: store.workloads.model(kind, d)),
        "byte": (rows["byte"][0]["model"][kind], lambda d: byte.workloads.run(kind, d, byte.workloads.suite(kind))),
    }
    if kind == "seven":
        cases["center"] = (rows["center"][0]["resident"], center.vectors)
    return cases


def experiment(folder=EVIDENCE, *, out=None, pdk=None, netlists=None):
    check((out is None) == (pdk is None) == (netlists is None), "partial replay")
    meta = public.inputs(Path(__file__).resolve(), folder)
    physical = public.confirm(price, folder, "PASS_DENSE_ROUTES")
    data = records()

    def one(kind):
        binding = physical["routes"][physical["selected"][kind]]
        path = build = None
        if out:
            path = out / kind
            path.mkdir()

            def build(d, identity):
                check(hdl.netlist_id(kind) == identity, "unexpected physical selector")
                return hdl.build(d, kind, pdk=pdk, netlist=netlists[kind])

        return public.qualify(binding, rtl.identities(kind), programs(kind, data), EDGES[kind],
                              out=path, build=build)

    if out:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict(zip(EDGES, pool.map(one, EDGES), strict=True))
        check(records() == data and public.confirm(price, folder, "PASS_DENSE_ROUTES") == physical
              and public.inputs(Path(__file__).resolve(), folder) == meta, "G47 inputs changed")
    else:
        results = {kind: one(kind) for kind in EDGES}
    return dict(schema="dense-public-gates-v1", status=STATUS, inputs=meta, selected=physical["selected"],
                workload_sha256={n: t[1] for n, t in data.items()}, gates=results,
                edges_per_backend=sum(EDGES.values()))


def replay_audit(folder=EVIDENCE):
    result = experiment(folder)
    check(json_bytes(result) == (folder / "gates.json").read_bytes(), "E0119 gate receipt mismatch")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--full", type=Path)
    cli.add_argument("--seven", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    if args.out:
        if not all([args.full, args.seven, args.pdk_root]):
            cli.error("--out requires --full --seven --pdk-root")
        dest = fresh_output(args.out)
        report = experiment(out=dest, pdk=args.pdk_root, netlists=dict(full=args.full, seven=args.seven))
        public.write(dest, EVIDENCE, report, args.compare)
    elif args.full or args.seven or args.pdk_root or args.compare:
        cli.error("use --out with gate inputs")
    else:
        print("VERIFIED", replay_audit()["status"])
