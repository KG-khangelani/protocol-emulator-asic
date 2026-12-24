# SPDX-License-Identifier: Apache-2.0
"""G53. Rebuild the B1 timed decision graphs, adversarial peers and cross-protocol traces."""
from __future__ import annotations

import argparse
import gzip
from pathlib import Path
from types import SimpleNamespace

from experiments.byte_reply import sweep
from experiments.dense_store import hdl as public, run as store
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.timed_choice import paths, run as reference
from experiments.timed_choice.assembler import bind
from experiments.timed_rows import hdl, model, rtl
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import arm_cases, arm_proof, certificate, probe_check, run as standalone, verification

HERE = verification.HERE
EVIDENCE = ROOT / "evidence/E0128-rows-bridge"
STATUS = "PASS_ROWS_BRIDGE_RTL"
EDGES = 1779061

# A second set of proofs generalizes the clock widths. Directed covers
# retain the previous alternating 15 and 16 clocks to compare step numbers.
STREAM = {"eight": ("eight", "prove", 12, (), 15), "nine": ("nine", "prove", 12, (), 15),
          "wide8": ("eight", "prove", 12, (), 7), "wide9": ("nine", "prove", 12, (), 7),
          "early": ("nine", "bmc", 240, (193,), 15),
          "retry": ("nine", "cover", 1200, (444, 711, 1167), 15)}
SAFETY = {"safe": ("prove", 24, 20, False, ()), "close": ("cover", 235, 20, False, (199, 211)),
          "drop19": ("bmc", 235, 19, False, (211,)), "fall20": ("bmc", 235, 20, True, (212,)),
          "fall36": ("prove", 40, 36, True, ())}


def sources():
    files = [HERE / n for n in ("arm_cases.py", "arm_proof.py", "arm_safe.sv", "arm_stream.sv", "bridge.py",
                               "certificate.py", "coincidence.sv", "firmware.py", "probe_check.py")]
    files += [ROOT / "docs/specs/rows-bridge.md", standalone.EVIDENCE / "result.json",
              reference.EVIDENCE / "flips.bin.gz"]
    return {**standalone.sources(), **{f.relative_to(ROOT).as_posix(): digest(f) for f in files}}


def obligations(programs, out=None):
    results = {}

    def attest(name, mode, steps, execute):
        expected = execute(None)
        if mode == "cover":
            expected["reached_steps"] = list(steps)
        if mode == "bmc":
            expected["counterexample_step"] = steps[0]
        if out:
            seen = execute(out)
            check(seen == expected, ("unexpected verdict", name, seen))
        results[name] = expected

    for name, (key, mode, depth, steps, minimum) in STREAM.items():
        def serial(folder):
            return arm_proof.stream(programs[key], folder, name, mode, depth,
                                    fail=steps[0] if mode == "bmc" else None, minimum=minimum)

        attest(name, mode, steps, serial)
    for name, (mode, depth, limit, late, steps) in SAFETY.items():
        def safety(folder):
            image = programs["falling" if late else "nine"].image
            flags = f"-DLIMIT={limit}"+(" -DFALL_ONLY" if late else "")
            return verification.job(folder, name, image, "arm_safe", mode, depth, flags=flags,
                                    step=steps[0] if mode == "bmc" else None,
                                    covers=len(steps) if mode == "cover" else 0)

        attest(name, mode, steps, safety)
    for name, (mode, depth, steps) in probe_check.probes.JOBS.items():
        def observer(folder):
            p = programs["coincidence"]
            image = probe_check.wrong(p) if mode == "bmc" else p.image
            return verification.job(folder, name, image, "coincidence", mode, depth, extra=probe_check.include(p),
                                    step=steps[0] if mode == "bmc" else None,
                                    covers=len(steps) if mode == "cover" else 0)

        attest(name, mode, steps, observer)
    return results


def glitches(program, out=None):
    expected = paths.predict(program)
    actual = gzip.decompress((reference.EVIDENCE / "flips.bin.gz").read_bytes())
    check(actual == expected, "wrong reference sweep")
    tr = model.Trace()
    tr.load("sweep", program.image)
    result = dict(load=tr.summary(), measurements=sweep.analyze(program, expected))
    if out:
        d = out / "glitches"
        d.mkdir()
        execute = bind(sweep.run, rtl=SimpleNamespace(sources=hdl.files), Trace=model.Trace)
        check(execute(d, "rows", program, predicted=expected) == result, "B1 disturbance mismatch")
    return result


def experiment(*, out=None, eda=False):
    check(not eda or out is not None, "missing output")
    inputs, production = sources(), verify()
    programs = arm_cases.suite()
    info = {k: certificate.evaluate(p) for k, p in programs.items() if k not in ("coincidence", "falling")}
    bounds = certificate.price()
    for case in info.values():
        check(case["words"] == bounds[str(case["bits"])]["words"], "not the full pressure case")
    record = arm_cases.vectors(out, programs)
    check(record["trace"]["edges"] == EDGES, "public trace count")
    if out:
        for name, program in programs.items():
            (out / (name+".asm")).write_bytes(program.text.encode("ascii"))
    general = dict(schema="rows-bridge-v1", inputs=inputs, production=production,
                   programs=info, bounds=bounds, model=record)
    if out and not eda:
        return dict(**general, status="PASS_ROWS_BRIDGE_MODEL")
    built = dict(versions=store.versions(), sources=rtl.identities())
    receipts = {name: dict(bridge=EDGES) for name in public.RTL}
    if eda:
        check(hdl.build(out) == built, "unexpected build")
        check(hdl.run(out, {"bridge": record["trace"]}) == receipts, "B1 bridge mismatch")
    measured = glitches(programs["eight"], out)
    proofs = obligations(programs, out)
    check(inputs == sources() and production == verify(), "B1 inputs changed")
    return dict(**general, status=STATUS, proofs=proofs,
                digital=dict(build=built, backends=receipts, verilator=measured))


def replay_audit(folder=EVIDENCE):
    result = experiment()
    check(json_bytes(result) == (folder / "result.json").read_bytes(), "E0128 receipt mismatch")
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
        dest = fresh_output(args.out)
        results = experiment(out=dest, eda=args.eda)
        blob = json_bytes(results)
        if args.compare:
            check(blob == (EVIDENCE / "result.json").read_bytes(), "different G53 comparison")
        (dest / "result.json").write_bytes(blob)
        print(results["status"], EDGES, "public clocks", flush=True)
    elif args.eda or args.compare:
        cli.error("supply --out with a fresh directory")
    else:
        print("VERIFIED", replay_audit()["status"])
