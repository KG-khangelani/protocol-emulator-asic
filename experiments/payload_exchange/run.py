# SPDX-License-Identifier: Apache-2.0
"""G58. Run the two-way byte exchange on B2 RTL and check the retained E0132 record."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.dense_store import hdl as public
from experiments.payload_bound import run as bound
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.staged_rows import hdl, rtl, run as engine
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import certificate, firmware, pairs, workloads

HERE = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence/E0132-payload-exchange"
STATUS = "PASS_PAYLOAD_EXCHANGE_RTL"


def sources():
    files = [ROOT / "docs/specs/payload-exchange.md", engine.EVIDENCE / "result.json",
             bound.EVIDENCE / "result.json", HERE / "pairs.cpp"]
    files += [HERE / (n+".py") for n in ("firmware", "peer", "pairs", "workloads", "certificate", "run")]
    return {**engine.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in files}}


def experiment(*, out=None, eda=False):
    check(not eda or out is not None, "missing output")
    inputs, lock = sources(), verify()
    record = workloads.vectors(out)
    edges = record["trace"]["edges"]
    programs = {f"p{p}": dict(words=len(firmware.assemble(p).image["words"]),
                              binary_sha256=firmware.assemble(p).image["binary_sha256"]) for p in (16, 434)}
    general = dict(schema="payload-exchange-v1", inputs=inputs, production=lock, programs=programs,
                   lifetimes=certificate.programs(), model=record)
    if out and not eda:
        return dict(**general, status="PASS_PAYLOAD_EXCHANGE_MODEL")
    built = dict(versions=recorded_versions(), sources=rtl.identities())
    benches = {n: dict(exchange=edges) for n in public.RTL}
    if eda:
        check(hdl.build(out) == built, "wrong B2 build")
        check(hdl.run(out, {"exchange": record["trace"]}) == benches, "public replay")
    exhaustive = pairs.run(out if eda else None)
    check(lock == verify() and inputs == sources(), "changed inputs")
    return dict(**general, status=STATUS, digital=dict(build=built, backends=benches), pairs=exhaustive)


def recorded_versions():
    """The simulator versions belong to the E0131 receipt, which uses the locked workbench tools."""
    return json.loads((engine.EVIDENCE / "result.json").read_bytes())["digital"]["build"]["versions"]


def replay_audit(folder=EVIDENCE):
    result = experiment()
    check(json_bytes(result) == (folder / "result.json").read_bytes(), "E0132 receipt mismatch")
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
        print(result["status"], result["model"]["trace"]["edges"], "public edges", flush=True)
