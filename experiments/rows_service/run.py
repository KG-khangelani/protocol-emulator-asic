# SPDX-License-Identifier: Apache-2.0
"""G53, standalone. Measure and try to refute 18-sample release and 19-sample halt on B1."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.dense_store import hdl as public, run as store
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.timed_rows import hdl, run as rows, rtl
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import pairs, profiles, verification

HERE = verification.HERE
EVIDENCE = ROOT / "evidence/E0125-rows-standalone"
STATUS = "PASS_ROWS_STANDALONE_RTL"
EDGES = 569090

# Program, monitor, mode, depth, expected witness steps.
JOBS = {
    "causality": (None, "latency", "prove", 4, ()),
    "fork": (None, "latency", "cover", 4, (1,)),
    "stationary": ("spi", "stationary", "prove", 24, ()),
    "tight": ("spi", "stationary", "cover", 58, (21, 21, 36, 36)),
    "release17": ("spi", "stationary", "bmc", 30, (21,)),
    "halt18": ("spi", "stationary", "bmc", 30, (22,)),
    "unguarded": ("unguarded", "stationary", "bmc", 60, (41,)),
    "stream": ("spi", "stream", "prove", 12, ()),
    "retry": ("spi", "stream", "cover", 300, (261, 268, 281)),
    "earlier": ("earlier", "stream", "bmc", 270, (39,)),
    "training": ("uart", "training", "prove", 5, ()),
}


def sources():
    paths = [rows.EVIDENCE / "result.json", ROOT / "docs/specs/spi-deadline.md",
             ROOT / "docs/specs/uart-training.md", ROOT / "docs/specs/rows-standalone.md"]
    paths += [HERE / f for f in ("run.py", "standalone.py", "profiles.py", "verification.py", "pairs.py",
                              "pairs.sv", "core.svh", "stationary.sv", "latency.sv", "stream.sv", "training.sv")]
    return {**rows.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in paths}}


def formal(programs, out=None):
    results = {}
    for name, (key, top, mode, depth, steps) in JOBS.items():
        flags = ""
        if top == "stationary":
            flags = f"-DDROP={17 if name == 'release17' else 18} -DSTOP={18 if name == 'halt18' else 19}"
        params = dict(flags=flags, covers=len(steps) if mode == "cover" else 0,
                      step=steps[0] if mode == "bmc" else None)
        image = programs[key].image if key else None
        want = verification.job(None, name, image, top, mode, depth, **params)
        if mode == "cover":
            want["reached_steps"] = list(steps)
        if mode == "bmc":
            want["counterexample_step"] = steps[0]
        if out:
            actual = verification.job(out, name, image, top, mode, depth, **params)
            check(want == actual, ("changed B1 outcome", name, actual))
        results[name] = want
    return results


def experiment(*, out=None, eda=False):
    check(not eda or out is not None, "missing output")
    bound, lock = sources(), verify()
    programs = profiles.suite()
    record = profiles.vectors(out, programs)
    check(record["trace"]["edges"] == EDGES, "missing public edges")
    summaries = {}
    for name, p in programs.items():
        summaries[name] = dict(words=len(p.image["words"]), binary_sha256=p.image["binary_sha256"],
                               source_sha256=p.image["source_sha256"], parameters=p.params)
        if out:
            (out / (name+".asm")).write_bytes(p.source.encode("ascii"))
    general = dict(schema="rows-standalone-v1", inputs=bound, production=lock, programs=summaries, model=record)
    if out and not eda:
        return dict(**general, status="PASS_ROWS_STANDALONE_MODEL")
    built = dict(versions=store.versions(), sources=rtl.identities())
    checks = {n: dict(standalone=EDGES) for n in public.RTL}
    if eda:
        check(hdl.build(out) == built, "wrong B1 circuit")
        check(hdl.run(out, {"standalone": record["trace"]}) == checks, "public mismatch")
    matrix = pairs.run(programs["spi"], out)
    results = formal(programs, out)
    check(lock == verify() and sources() == bound, "B1 standalone drift")
    return dict(**general, status=STATUS, proofs=results, digital=dict(build=built, backends=checks, pairs=matrix))


def replay_audit(folder=EVIDENCE):
    result = experiment()
    check(json_bytes(result) == (folder / "result.json").read_bytes(), "E0125 record mismatch")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--eda", action="store_true")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    if args.out:
        if args.compare and not args.eda:
            cli.error("use --eda to compare the full record")
        folder = fresh_output(args.out)
        result = experiment(out=folder, eda=args.eda)
        blob = json_bytes(result)
        if args.compare:
            check(blob == (EVIDENCE / "result.json").read_bytes(), "E0125 comparison failed")
        (folder / "result.json").write_bytes(blob)
        print(result["status"], EDGES, "public clocks", flush=True)
    elif args.eda or args.compare:
        cli.error("specify a fresh directory using --out")
    else:
        print("VERIFIED", replay_audit()["status"])
