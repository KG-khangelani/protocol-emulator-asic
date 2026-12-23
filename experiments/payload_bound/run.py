# SPDX-License-Identifier: Apache-2.0
"""G57. Are both reply choices recoverable from the B1 state at a forced release?"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.dense_formal import run as base
from experiments.dense_store import hdl as digital, run as dense
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.timed_rows import hdl, proof as prior, rtl, run as rows
from tools.assembler import json_bytes
from tools.production_sram import sha, verify

from . import controls, proof, results, witness

HERE = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence/E0130-payload-bound"
STATUS = "PASS_B1_PAYLOAD_EXCLUSION"
EDGES = 20018


def inputs(production):
    path = rows.EVIDENCE / "result.json"
    record = json.loads(path.read_bytes())
    check(record["status"] == rows.STATUS and record["production"] == production and
          record["inputs"] == rows.sources() and record["proofs"] == prior.run() and
          record["digital"]["build"]["sources"] == rtl.identities(), "B1 contract or proof changed")
    files = [HERE / f for f in ("pair.sv", "cut.svh", "proof.py", "results.py", "run.py",
                                "controls.py", "witness.py")]
    files += [path, ROOT / "docs/specs/payload-exchange.md", ROOT / "test/test_payload_bound.py",
              Path(base.__file__), Path(proof.stage.__file__), Path(digital.__file__), digital.BENCH]
    return dict(files={p.relative_to(ROOT).as_posix(): digest(p) for p in files},
                b1=rtl.identities(), dependencies_sha256=sha(json_bytes(record["inputs"])),
                b1_memory_proof_sha256=record["proofs"]["memory"]["smt2_sha256"])


def check_controls(out, data):
    check((out / "limited.asm").read_bytes() == controls.source().encode(), "changed control image")
    digital.inspect(out / "pairs.hex", data["trace"])
    for name, raw in rtl.sources().items():
        check((out / name).read_bytes() == raw, "different simulated B1")
    for backend in digital.RTL:
        rows_seen = (out / f"{backend}-pairs.log").read_text(encoding="utf-8").splitlines()
        check([s for s in rows_seen if s.startswith("DENSE PUBLIC")] ==
              [f"DENSE PUBLIC edges={EDGES}"], "incomplete replay")


def experiment(out=None, *, execute=False):
    if execute:
        check(out is not None, "no output")
    production = verify()
    bound = inputs(production)
    theory = witness.certify()
    public = controls.vectors(out if execute else None)
    check(public["trace"]["edges"] == EDGES and public["words"] == 143, "changed experiments")
    observed = results.run(public["probes"], out, execute=execute)
    built = dict(sources=rtl.identities(), versions=dense.versions())
    runs = {name: dict(pairs=EDGES) for name in digital.RTL}
    if execute:
        check(hdl.build(out) == built, "different build")
        check(hdl.run(out, {"pairs": public["trace"]}) == runs, "wrong simulated controls")
    if out:
        check_controls(out, public)
    check(production == verify() and inputs(production) == bound, "changed inputs")
    return dict(schema="b1-payload-bound-v1", status=STATUS, device=rtl.ID, production=production,
                inputs=bound, verdict="NO_FIXED_B1_IMAGE", witness=theory, formal=observed,
                control=public, simulation=dict(build=built, backends=runs))


def replay_audit(folder=EVIDENCE):
    """Recreate the compact record, checking raw logs and traces on a full build."""
    folder = Path(folder)
    raw = any((folder / n).exists() for n in ("projection", *proof.NEGATIVE, "pairs.hex"))
    observed = experiment(folder if raw else None)
    check(json_bytes(observed) == (folder / "result.json").read_bytes(), "E0130 receipt mismatch")
    return observed


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path)
    mode.add_argument("--check", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    if args.compare and not args.out:
        cli.error("use --out with --compare")
    if args.out:
        out = fresh_output(args.out)
        record = experiment(out, execute=True)
        blob = json_bytes(record)
        if args.compare:
            check(blob == (EVIDENCE / "result.json").read_bytes(), "different result")
        (out / "result.json").write_bytes(blob)
        folder = out
    else:
        folder = args.check or EVIDENCE
    result = replay_audit(folder)
    print(result["status"], result["verdict"], result["witness"]["two_drives_distinct"])


if __name__ == "__main__":
    main()
