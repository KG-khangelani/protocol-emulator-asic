# SPDX-License-Identifier: Apache-2.0
"""E0118. Reconstruct public vectors, run both simulators, or audit the retained comparison."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.dense_formal import run as formal
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.uart_training import limit, run as training
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import controls, hdl, proof, rtl, workloads

EVIDENCE = ROOT / "evidence/E0118-dense-store"
STATUS = "PASS_DENSE_STORE_RTL"
LOCK = ROOT / "tools/workbench/toolchain.lock.json"
EDGES = {"full": 205221, "seven": 187785}


def sources():
    paths = [ROOT / "docs/specs/dense-store.md", ROOT / "tools/od128_sim.py", training.EVIDENCE,
             rtl.OLD, LOCK, hdl.ORDER, hdl.BENCH, rtl.HERE / "store.v"]
    paths += [rtl.HERE / (n+".py") for n in ("rtl", "assembler", "firmware", "model", "workloads", "memory",
                                           "controls", "proof", "run", "hdl")]
    return {**training.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in paths}}


def versions():
    tools = json.loads(LOCK.read_bytes())["developer_workbench"]["tools"]
    return {name: tools[name]["expected_output"] for name in ("iverilog", "vvp", "verilator")}


def foundations(folder):
    record = formal.replay_audit(folder)
    check(record["status"] == formal.STATUS and record["index_bits"] == 8, "missing store proof")
    inputs = record["inputs"]
    check(inputs["generated_sha256"] == {k: rtl.identities(k) for k in rtl.IDS}, "formal source mismatch")
    old = json.loads(training.EVIDENCE.read_bytes())
    check(old["inputs"] == training.sources() and old["production"] == verify(), "E0117 drift")
    training.audit(old)
    return dict(formal_sha256=digest(folder / "formal.json"), tasks={k: v["status"]
                for k, v in record["tasks"].items()}, sharp_12=limit.fixed_positions(12, 255),
                sharp_13=limit.fixed_positions(13, 255))


def digital(kind, row, out):
    """Run actual checks if out is given. Otherwise reconstruct the exact required receipt."""
    edges = row["trace"]["edges"]
    check(edges == EDGES[kind], "changed public length")
    built = dict(versions=versions(), sources=rtl.identities(kind))
    seen = {k: dict(store=edges) for k in hdl.RTL}
    theorem = dict(status="PASS", mode="prove", engine="smtbmc bitwuzla", depth=4,
                   binary_sha256=row["programs"]["train"]["binary_sha256"], sources=proof.identity(kind))
    if out:
        check(hdl.build(out, kind) == built, "wrong simulation tools or sources")
        check(hdl.run(out, {"store": row["trace"]}) == seen, "replay incomplete")
        check(proof.prove(out, kind, workloads.targets(kind)["train"]) == theorem, "long ROM proof")
    return dict(build=built, backends=seen, long_rom=theorem)


def experiment(*, folder=EVIDENCE, out=None, eda=False):
    lock, bound = verify(), sources()
    basis = foundations(folder)
    model, results = {}, {}
    for kind in rtl.IDS:
        work = None
        if out:
            work = out / kind
            work.mkdir()
        model[kind] = workloads.model(kind, work)
        results[kind] = digital(kind, model[kind], work if eda else None)
    check(model["full"]["legacy"] == model["seven"]["legacy"], "lower-half comparison drift")
    probes = {n: controls.experiment(n)[1] for n in controls.CHANGES}
    if eda:
        check(out is not None, "no hardware directory")
        for name in probes:
            check(controls.run(out, name) == probes[name], "counterexample changed")
    check(lock == verify() and bound == sources() and basis == foundations(folder), "experiment inputs changed")
    return dict(schema="dense-store-v1", status=STATUS, production=lock, inputs=bound, foundations=basis,
                model=model, digital=results, controls=probes)


def replay_audit(folder=EVIDENCE):
    """Compare regenerated contracts and required verdicts to the recorded bytes."""
    expected = experiment(folder=folder)
    check(json_bytes(expected) == (folder / "result.json").read_bytes(), "dense store receipt mismatch")
    return expected


def run(directory, *, eda=False, compare=False):
    out = fresh_output(directory)
    result = experiment(out=out, eda=eda)
    if compare:
        check(json_bytes(result) == (EVIDENCE / "result.json").read_bytes(), "E0118 comparison")
    if not eda:
        # An offline replay must never masquerade as fresh RTL observations.
        result = {k: v for k, v in result.items() if k not in ("digital", "controls")}
        result["status"] = "PASS_DENSE_STORE_MODEL"
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], sum(EDGES.values()), "edges", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--eda", action="store_true", help="run both simulators, ROM proofs and negative controls")
    cli.add_argument("--compare", action="store_true", help="compare to retained public record")
    args = cli.parse_args()
    if args.out is None:
        if args.eda or args.compare:
            cli.error("specify a fresh --out under build/ for a new run")
        print("VERIFIED", replay_audit()["status"])
    else:
        run(args.out, eda=args.eda, compare=args.compare)
