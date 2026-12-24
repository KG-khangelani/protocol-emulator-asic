# SPDX-License-Identifier: Apache-2.0
"""G49. Reconstruct or rerun arbitrary serial commands and independent timed pin decisions."""
from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from experiments.byte_reply import run as aligned, sweep
from experiments.choice_formal import run as formal
from experiments.dense_store import hdl as public, run as store
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import hdl, model, paths, probes, proof, rtl, witnesses, workloads

HERE = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence/E0121-timed-choice"
STATUS = "PASS_TIMED_CHOICE_RTL"
EDGES = 1485002
TASKS = {
    "nine": ("nine", "prove", 12, ()),
    "eight": ("eight", "prove", 12, ()),
    "safe": ("nine", "prove", 25, ()),
    "reach": ("nine", "cover", 1200, (444, 711, 1167)),
    "safe_reach": ("nine", "cover", 250, (200, 223)),
    "early": ("nine", "bmc", 240, (193,)),
}


def sources():
    files = [ROOT / "docs/specs/timed-choice.md", aligned.EVIDENCE / "result.json",
             aligned.EVIDENCE / "flips.bin.gz", probes.SOURCE]
    files += [HERE / (n+".py") for n in ("run", "rtl", "model", "assembler", "firmware", "paths", "workloads",
                                          "hdl", "proof", "probes", "witnesses")]
    return {**aligned.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in files}}


def obligations(programs, out=None):
    results = {}
    for name, (image, mode, depth, steps) in TASKS.items():
        prg = programs[image]
        fail = steps[0] if mode == "bmc" else None
        covers = len(steps) if mode == "cover" else 0
        want = dict(status="FAIL" if fail else "PASS", mode=mode, depth=depth,
                    engine="smtbmc bitwuzla" if mode == "prove" else "btor btormc",
                    engine_sha256=rtl.identities()["m1_engine.v"],
                    binary_sha256=proof.rom(prg, fail)["binary_sha256"],
                    monitor_sha256=sha256(proof.monitor(prg)).hexdigest())
        if covers:
            want["reached_steps"] = list(steps)
        if fail:
            want["counterexample_step"] = fail
        if out:
            got = proof.job(out, prg, name, mode, depth, kind="choice", safety=name.startswith("safe"),
                            covers=covers, step=fail)
            check(got == want, ("unexpected timed-choice verdict", name, got))
        results[name] = want
    for name in probes.JOBS:
        results[name] = probes.task(programs["coincidence"], name, out=out)
    return results


def hardware(record, program, raw, out=None):
    edges = record["trace"]["edges"]
    check(edges == EDGES, "wrong A3 clock count")
    tr = model.Trace()
    tr.load("sweep", program.image)
    matrix = dict(load=tr.summary(), measurements=sweep.analyze(program, raw))
    built = dict(versions=store.versions(), sources=rtl.identities())
    seen = {name: dict(choice=edges) for name in public.RTL}
    if out:
        check(hdl.build(out) == built, "unexpected A3 tools or sources")
        check(public.run(out, {"choice": record["trace"]}) == seen, "incomplete public campaign")
        d = out / "glitches"
        d.mkdir()
        check(hdl.disturbances(d, program) == matrix, "A3 sweep failure")
    return dict(build=built, backends=seen, verilator=matrix)


def compare_rows(program, raw):
    earlier = json.loads((aligned.EVIDENCE / "result.json").read_bytes())
    check(earlier["status"] == aligned.STATUS and earlier["inputs"] == aligned.sources()
          and earlier["production"] == verify(), "E0120 inputs changed")
    data = aligned.workloads.suite("seven")["compact"]
    check((program.period, program.table, program.image["payloads"]) ==
          (data.period, data.table, data.image["payloads"]), "unmatched comparison")
    before = gzip.decompress((aligned.EVIDENCE / "flips.bin.gz").read_bytes())
    check(before == sweep.predict(data), "earlier sweep changed")
    old = sweep.analyze(data, before)
    check(all(earlier["digital"][k]["verilator"]["measurements"] == old for k in ("seven", "full")),
          "unconfirmed earlier measurements")
    after = sweep.analyze(program, raw)
    check(before[::5] == raw[::5] and before[1::5] == raw[1::5], "unmatched stimulus order")
    check(after["off_center"] == {"on_time_same": 30720} and after["maximum_ready_delay"] == 0,
          "off-center input dependence")
    return dict(previous_sha256=old["sha256"], earlier_off_center=old["off_center"],
                identical_records=sum(before[i:i+5] == raw[i:i+5] for i in range(0, len(raw), 5)))


def experiment(*, folder=EVIDENCE, out=None, eda=False):
    check(not eda or out is not None, "missing output")
    inputs, production = sources(), verify()
    integrated = formal.replay_audit(folder)
    check(integrated["status"] == formal.STATUS, "A3 top proof")
    foundation = dict(sha256=digest(folder / "formal.json"), status=formal.STATUS,
                      state_bits=integrated["architectural_state_bits"],
                      tasks={n: r["status"] for n, r in integrated["tasks"].items()})
    programs = workloads.suite()
    cases = {n: paths.evaluate(p) for n, p in programs.items() if p.period}
    ceiling = paths.bounds()
    for info in cases.values():
        peak = ceiling[str(info["bits"])]
        check(info["widths"] == peak["maximum"] and info["words"] == peak["words"], "width witness")
    raw = paths.predict(programs["eight"])
    comparison = compare_rows(programs["eight"], raw)
    if out is None:
        check(gzip.decompress((folder / "flips.bin.gz").read_bytes()) == raw, "different A3 sweep")
    record = workloads.run(out, programs)
    eda_out = out if eda else None
    digital = hardware(record, programs["eight"], raw, eda_out)
    results = obligations(programs, eda_out)
    examples = witnesses.audit(eda_out)
    check(production == verify() and inputs == sources() and formal.replay_audit(folder) == integrated, "G49 drift")
    if out:
        (out / "flips.bin.gz").write_bytes(gzip.compress(raw, mtime=0))
    return dict(schema="timed-choice-v1", status=STATUS, inputs=inputs, production=production, foundation=foundation,
                bounds=ceiling, programs=cases, model=record, digital=digital, comparison=comparison,
                proofs=results, witnesses=examples)


def replay_audit(folder=EVIDENCE):
    expected = experiment(folder=folder)
    check(json_bytes(expected) == (folder / "result.json").read_bytes(), "E0121 receipt mismatch")
    return expected


def run(directory, *, eda=False, compare=False):
    out = fresh_output(directory)
    result = experiment(out=out, eda=eda)
    if compare:
        check(json_bytes(result) == (EVIDENCE / "result.json").read_bytes(), "E0121 mismatch")
        check(gzip.decompress((EVIDENCE / "flips.bin.gz").read_bytes()) ==
              gzip.decompress((out / "flips.bin.gz").read_bytes()), "different raw timing rows")
    if not eda:
        result = {k: v for k, v in result.items() if k not in ("digital", "proofs", "witnesses")}
        result["status"] = "PASS_TIMED_CHOICE_MODEL"
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], EDGES, "public clocks and 32768 single-tick disturbances", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--eda", action="store_true", help="both RTL simulators, matched sweep and nine program jobs")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    if args.out is None:
        if args.eda or args.compare:
            cli.error("use a fresh --out under build/")
        print("VERIFIED", replay_audit()["status"])
    else:
        run(args.out, eda=args.eda, compare=args.compare)
