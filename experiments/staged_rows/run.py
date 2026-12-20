# SPDX-License-Identifier: Apache-2.0
"""G58. Validate the B2 ordering of scratch, TX and RX on the same edge."""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from experiments.dense_store import hdl as public, run as store
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.timed_rows import run as prior, synthesis
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import controls, hdl, proof, rtl, workloads

EVIDENCE = ROOT / "evidence/E0131-staged-rows"
STATUS = "PASS_STAGED_ROWS_RTL"
EDGES = 539415


def sources():
    files = [ROOT / "docs/specs/staged-rows.md", prior.EVIDENCE / "result.json",
             ROOT / ".rules.verible_lint", rtl.HERE / "data.svh", rtl.HERE / "compatible.sv"]
    files += [rtl.HERE / (n+".py") for n in ("run", "rtl", "model", "assembler", "workloads", "hdl",
                                          "controls", "proof")]
    return {**prior.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in files}}


def measure(out):
    old = synthesis.run()
    want = 614, 50
    if out:
        subprocess.run(["verible-verilog-lint", "--rules_config_search",
                        *(str(out / f) for f in rtl.sources())], cwd=ROOT, timeout=180, check=True)
        code = rtl.sources()["m1_engine.v"]
        actual = synthesis.measure(out / "generic", code, old["yosys"], True)
        check(actual == want, "unexpected engine cost")
    return dict(yosys=old["yosys"], command=old["command"], b1=old["engine_only"]["b1"],
                b2=dict(sha256=rtl.identities()["m1_engine.v"], cells=want[0], flop_bits=want[1]))


def experiment(*, out=None, eda=False):
    check(not eda or out is not None, "missing output")
    bound, lock = sources(), verify()
    record = workloads.vectors(out)
    clocks = record["trace"]["edges"]
    check(clocks == EDGES, "public trace count")
    general = dict(schema="staged-rows-v1", inputs=bound, production=lock, model=record)
    if out and not eda:
        return dict(**general, status="PASS_STAGED_ROWS_MODEL")
    built = dict(versions=store.versions(), sources=rtl.identities())
    benches = {n: dict(staged=clocks) for n in public.RTL}
    if eda:
        check(hdl.build(out) == built, "wrong B2 build")
        check(hdl.run(out, {"staged": record["trace"]}) == benches, "public replay")
    generic = measure(out)
    theorems = proof.run(out)
    rejected = {name: controls.run(name, out) for name in controls.CHANGES}
    check(lock == verify() and bound == sources(), "changed inputs")
    return dict(**general, status=STATUS, digital=dict(build=built, backends=benches), synthesis=generic,
                proofs=theorems, controls=rejected)


def replay_audit(folder=EVIDENCE):
    result = experiment()
    check(json_bytes(result) == (folder / "result.json").read_bytes(), "E0131 receipt mismatch")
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
            check(raw == (EVIDENCE / "result.json").read_bytes(), "G58 campaign mismatch")
        (folder / "result.json").write_bytes(raw)
        print(result["status"], EDGES, "public edges", flush=True)
