# SPDX-License-Identifier: Apache-2.0
"""Reconstruct the complete 512-subset decision and reproduce both witnesses."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from experiments.four_op import run as four
from experiments.four_op.programs import spi
from experiments.protocol_pack.run import ROOT, digest, fresh_output, run_cmd
from experiments.resident_io.formal import exchange
from experiments.resident_io.traces import check
from experiments.token_stream.hdl import compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import proof
from .census import classify, coverage
from .program import spi as separated
from .workloads import model

EVIDENCE = ROOT / "evidence/E0099-subset-frontier/result.json"


def sources():
    extra = [ROOT / "docs/specs/subset-frontier.md", four.EVIDENCE]
    extra += [proof.HERE / name for name in ("program.py", "census.py", "workloads.py", "proof.py",
                                            "exclude.sv", "run.py")]
    return {**four.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in extra}}


def replay(out, traces, backend):
    observed = {}
    cases = ("step", "split") + (("pairs",) if backend == "verilated" else ())
    for case in cases:
        path = out / (case+".hex")
        raw = bytes.fromhex(path.read_text(encoding="ascii"))
        rec = traces[case]
        check(len(raw) == 6*rec["edges"] and hashlib.sha256(raw).hexdigest() == rec["vectors_sha256"],
              "wrong stimulus")
        args = [str(out / backend)] if backend == "verilated" else ["vvp", str(out / backend)]
        args.append("+vectors=" + str(path))
        if case == "pairs":
            args.append("+pairs")
        label = backend+"-"+case
        run_cmd(args, out, label, 2400)
        lines = (out / (label+".log")).read_text(encoding="utf-8").splitlines()
        check(lines.count(f"PIN_EDGES={rec['edges']}") == 1, label)
        observed[case] = rec["edges"]
        if case == "pairs":
            for name in ("BYTE_PAIRS", "WIDTH_SCHEDULES"):
                check(lines.count(name+"=65536") == 1, name)
                observed[name] = 65536
        print(label, observed[case], flush=True)
    return observed


def hardware(out, image, production, pdk, traces):
    results, failures = {}, {}
    for control, records in ((False, results), (True, failures)):
        records["input"] = proof.inputs(out, control=control)
        for name in proof.CONTROLS:
            records[name] = proof.exclusion(out, name, control=control)
    for name in ("stream", "recovery"):
        for cover in (False, True):
            results[name + ("_cover" if cover else "")] = proof.constructive(out, image, name, cover=cover)
    built = compile_system(out, production, pdk, None, four.BENCH, "resident_pins")
    cases = {name: replay(out, traces, name) for name in ("verilated", "icarus", "gates")}
    results["exchange"] = exchange(out, image)
    return dict(proofs=results, expected_failures=failures, build=built, backends=cases)


def run(directory, pdk=None, *, compare=False):
    production, bound = verify(), sources()
    prior = json.loads(four.EVIDENCE.read_bytes())
    step, split = spi(), separated()
    check(prior["status"] == "PASS_FOUR_OPERATION_DIGITAL" and prior["production"] == production
          and prior["inputs"] == four.sources() and prior["programs"]["spi"] == step.summary()
          and prior["digital"]["proofs"]["NO_HALT"]["status"] == "PASS", "wrong E0097 witness")
    out = fresh_output(directory)
    step.write(out / "step")
    split.write(out / "split")
    table, positions = classify(), coverage()
    print(table["totals"], positions, flush=True)
    result = dict(schema="subset-frontier-v1", production=production, inputs=bound,
                  operations=table, burst_positions=positions, step=step.summary(), split=split.summary(),
                  model=model(out, step.image, split.image))
    print(result["model"]["controls"], flush=True)
    if pdk:
        result["digital"] = hardware(out, split.image, production, pdk, result["model"]["traces"])
    check(bound == sources() and production == verify(), "input drift")
    result["status"] = "PASS_SUBSET_FRONTIER_DIGITAL" if pdk else "PASS_SUBSET_FRONTIER_MODEL"
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        for name, row in result.items():
            if name != "status" or pdk:
                check(json_bytes(row) == json_bytes(expected[name]), "E0099 mismatch in " + name)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path, help="include proof, RTL, controls and gate replay")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, args.pdk_root, compare=args.compare)
