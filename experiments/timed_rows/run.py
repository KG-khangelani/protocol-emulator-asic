# SPDX-License-Identifier: Apache-2.0
"""G52. Audit retained timed-row evidence or repeat the complete digital campaign."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.dense_store import hdl as public, run as store
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.timed_choice import run as choice
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import controls, fields, hdl, proof, rtl, synthesis, workloads

EVIDENCE = ROOT / "evidence/E0124-timed-rows"
STATUS = "PASS_TIMED_ROWS_RTL"
EDGES = 114313


def sources():
    files = [ROOT / "docs/specs/timed-rows.md", choice.EVIDENCE / "result.json", fields.BENCH, fields.TIMERS,
             rtl.ENGINE, rtl.HERE / "hold.svh", rtl.HERE / "reference.svh", proof.base.HERE / "store.svh"]
    files += [d / name for d in (proof.choice.HERE, proof.base.HERE) for name in ("stage.py", "top.svh")]
    files += [rtl.HERE / (n+".py") for n in ("run", "rtl", "model", "assembler", "workloads", "hdl",
                                          "controls", "fields", "proof", "synthesis")]
    return {**choice.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in files}}


def experiment(*, out=None, eda=False):
    check(not eda or out is not None, "missing output")
    bound, lock = sources(), verify()
    record = workloads.vectors(out)
    clocks = record["trace"]["edges"]
    check(clocks == EDGES, "public trace count")
    data = fields.vectors(out)
    check(data["edges"] == 638976 and data["valid"] == 50632, "field coverage")
    if out and not eda:
        return dict(schema="timed-rows-v1", status="PASS_TIMED_ROWS_MODEL", inputs=bound,
                    production=lock, model=record, codes=data)
    built = dict(versions=store.versions(), sources=rtl.identities())
    benches = {n: dict(rows=clocks) for n in public.RTL}
    codes = {n: data["edges"] for n in public.RTL}
    if eda:
        check(hdl.build(out) == built, "wrong B1 build")
        check(hdl.run(out, {"rows": record["trace"]}) == benches, "public replay")
        check(fields.simulate(out, data) == codes, "coding coverage")
    timers = fields.timers(out)
    generic = synthesis.run(out)
    theorems = proof.run(out)
    rejected = {name: controls.run(name, out) for name in controls.CHANGES}
    check(lock == verify() and bound == sources(), "changed inputs")
    return dict(schema="timed-rows-v1", status=STATUS, inputs=bound, production=lock, model=record,
                codes=data, digital=dict(build=built, backends=benches, field_edges=codes, verilator=timers),
                synthesis=generic, proofs=theorems, controls=rejected)


def replay_audit(folder=EVIDENCE):
    result = experiment()
    check(json_bytes(result) == (folder / "result.json").read_bytes(), "E0124 receipt mismatch")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--eda", action="store_true")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    if args.out is None:
        if args.eda or args.compare:
            cli.error("use --out with --eda or --compare")
        print("VERIFIED", replay_audit()["status"])
    else:
        if args.compare and not args.eda:
            cli.error("use --eda to compare the complete hardware record")
        folder = fresh_output(args.out)
        result = experiment(out=folder, eda=args.eda)
        raw = json_bytes(result)
        if args.compare:
            check(raw == (EVIDENCE / "result.json").read_bytes(), "G52 campaign mismatch")
        (folder / "result.json").write_bytes(raw)
        print(result["status"], EDGES, "public edges", flush=True)
