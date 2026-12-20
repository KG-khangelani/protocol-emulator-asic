# SPDX-License-Identifier: Apache-2.0
"""G48. Rebuild aligned byte programs, their public tests and the timing failure matrix."""
from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from experiments.dense_store import hdl, model, rtl, run as store
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io import run as earlier
from experiments.resident_io.traces import check
from experiments.serial_spi import run as serial
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import bounds, paths, proof, sweep, workloads

HERE = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence/E0120-byte-reply"
STATUS = "PASS_BYTE_REPLY_ALIGNED"
EDGES = 880129
# Each entry selects a generated ROM, actual decoder, solver job, maximum depth and
# (when appropriate) exact counterexample or first witness steps.
TASKS = {
    "stream": ("compact", "seven", "prove", 12, ()),
    "stream_full": ("compact", "full", "prove", 12, ()),
    "explicit": ("explicit", "seven", "prove", 12, ()),
    "previous": ("previous", "seven", "prove", 12, ()),
    "safety": ("compact", "seven", "prove", 25, ()),
    "safety_hit": ("compact", "seven", "cover", 250, (184, 207)),
    "hit": ("compact", "seven", "cover", 1200, (428, 695, 1135)),
    "wrong": ("compact", "seven", "bmc", 200, (177,)),
}


def sources():
    files = [ROOT / "docs/specs/byte-reply.md", earlier.EVIDENCE, serial.EVIDENCE,
             store.EVIDENCE / "result.json", HERE / "BOUNDS.md", sweep.BENCH]
    files += [HERE / (name+".py") for name in ("run", "firmware", "bounds", "paths", "workloads", "proof", "sweep")]
    return {**earlier.sources(), **store.sources(), **serial.sources(),
            **{p.relative_to(ROOT).as_posix(): digest(p) for p in files}}


def run_proofs(programs, out):
    results = {}
    for name, (image, kind, mode, depth, steps) in TASKS.items():
        p = programs[kind][image]
        fail = steps[0] if mode == "bmc" else None
        covers = len(steps) if mode == "cover" else 0
        expectation = dict(status="FAIL" if fail else "PASS", mode=mode, depth=depth,
                           engine="smtbmc bitwuzla" if mode == "prove" else "btor btormc",
                           binary_sha256=proof.rom(p, fail)["binary_sha256"],
                           engine_sha256=rtl.identities(kind)["m1_engine.v"],
                           monitor_sha256=sha256(proof.monitor(p)).hexdigest())
        if fail:
            expectation["counterexample_step"] = fail
        if covers:
            expectation["reached_steps"] = list(steps)
        if out:
            got = proof.job(out, p, name, mode, depth, safety=name.startswith("safety"),
                            covers=covers, step=fail, kind=kind)
            check(got == expectation, ("unexpected proof", name, got))
        results[name] = expectation
    return results


def hardware(kind, row, program, raw, out):
    edges = row["trace"]["edges"]
    check(edges == EDGES, "wrong public length")
    tr = model.Trace(kind)
    tr.load("sweep", program.image)
    matrix = dict(load=tr.summary(), measurements=sweep.analyze(program, raw))
    built = dict(versions=store.versions(), sources=rtl.identities(kind))
    replays = {name: dict(byte=edges) for name in hdl.RTL}
    if out:
        check(hdl.build(out, kind) == built, "different build")
        check(hdl.run(out, {"byte": row["trace"]}) == replays, "incomplete simulation")
        other = out / "glitches"
        other.mkdir()
        check(sweep.run(other, kind, program, predicted=raw) == matrix, "wrong disturbance responses")
    return dict(build=built, backends=replays, verilator=matrix)


def experiment(*, out=None, eda=False, folder=EVIDENCE):
    """Without out, compute the expected receipts and check the retained raw sweep."""
    production, inputs = verify(), sources()
    check(not eda or out is not None, "missing EDA destination")
    parent = json.loads((store.EVIDENCE / "result.json").read_bytes())
    check(parent["production"] == production and parent["inputs"] == store.sources(), "E0118 drift")
    programs = {kind: workloads.suite(kind) for kind in rtl.IDS}
    cases = {n: paths.evaluate(p) for n, p in programs["seven"].items()}
    check(all(programs["full"][n].image["words"] == p.image["words"] for n, p in programs["seven"].items()),
          "changed ISA subset")
    costs = bounds.audit()
    low = costs["pressure"]
    check(cases["compact"]["words"] == low["aligned_floor"] == 250 and low["center_with_arms_floor"] == 265
          and cases["explicit"]["max_pc_before_ready"] == 254, "extremal fixture missing")
    raw = sweep.predict(programs["seven"]["compact"])
    if out is None:
        check(gzip.decompress((folder / "flips.bin.gz").read_bytes()) == raw, "retained sweep differs")
    models, digital = {}, {}
    for kind, group in programs.items():
        d = None
        if out:
            d = out / kind
            d.mkdir()
        models[kind] = workloads.run(kind, d, group)
        digital[kind] = hardware(kind, models[kind], group["compact"], raw, d if eda else None)
    check(models["full"]["batches"] == models["seven"]["batches"], "different campaign")
    findings = run_proofs(programs, out if eda else None)
    check(verify() == production and inputs == sources(), "G48 inputs changed")
    if out:
        (out / "flips.bin.gz").write_bytes(gzip.compress(raw, mtime=0))
    return dict(schema="byte-reply-v1", status=STATUS, inputs=inputs, production=production,
                bounds=costs, programs=cases, model=models, digital=digital, proofs=findings)


def replay_audit(folder=EVIDENCE):
    expected = experiment(folder=folder)
    check(json_bytes(expected) == (folder / "result.json").read_bytes(), "E0120 receipt mismatch")
    return expected


def run(directory, *, eda=False, compare=False):
    out = fresh_output(directory)
    result = experiment(out=out, eda=eda)
    if compare:
        check(json_bytes(result) == (EVIDENCE / "result.json").read_bytes(), "E0120 mismatch")
        check(gzip.decompress((EVIDENCE / "flips.bin.gz").read_bytes()) ==
              gzip.decompress((out / "flips.bin.gz").read_bytes()), "different raw timing rows")
    if not eda:
        result = {k: v for k, v in result.items() if k not in ("digital", "proofs")}
        result["status"] = "PASS_BYTE_REPLY_MODEL"
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], EDGES, "public clocks and 32768 disturbances per design", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--eda", action="store_true", help="both RTL simulators, both timing sweeps and eight solver jobs")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    if args.out is None:
        if args.eda or args.compare:
            cli.error("use a fresh --out under build/")
        print("VERIFIED", replay_audit()["status"])
    else:
        run(args.out, eda=args.eda, compare=args.compare)
