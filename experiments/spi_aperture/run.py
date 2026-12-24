# SPDX-License-Identifier: Apache-2.0
"""Compute the v1 instruction-set boundary for arbitrary early MOSI."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from experiments.four_op.run import BENCH
from experiments.protocol_pack.run import ROOT, digest, fresh_output, run_cmd
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from experiments.subset_frontier import run as frontier
from experiments.token_stream.hdl import compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import proof, strict_bound
from .programs import examples
from .search import decide
from .workloads import model

EVIDENCE = ROOT / "evidence/E0100-spi-aperture/result.json"


def sources():
    extra = [ROOT / "docs/specs/spi-aperture.md", frontier.EVIDENCE]
    extra += [proof.HERE / file for file in ("strict_bound.py", "strict.sv", "path.sv", "sync.sv",
                                            "search.py", "workloads.py", "proof.py", "programs.py", "run.py")]
    return {**frontier.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in extra}}


def replay(out, backend, traces):
    confirmed = {}
    for name, expected in sorted(traces.items()):
        path = out / (name+".hex")
        raw = bytes.fromhex(path.read_text(encoding="ascii"))
        check(hashlib.sha256(raw).hexdigest() == expected["vectors_sha256"] and
              len(raw) == expected["edges"]*6, "wrong replay inputs")
        sim = out / backend
        args = [str(sim)] if backend == "verilated" else ["vvp", str(sim)]
        label = backend+"-"+name
        run_cmd([*args, "+vectors="+str(path)], out, label, 2400)
        lines = (out / (label+".log")).read_text(encoding="utf-8").splitlines()
        check(lines.count(f"PIN_EDGES={expected['edges']}") == 1, "incomplete run " + label)
        confirmed[name] = expected["edges"]
        print(label, expected["edges"], flush=True)
    return confirmed


def hardware(out, programs, production, pdk, traces):
    lemmas = proof.links(out)
    strict = strict_bound.prove(out)
    witnesses = {}
    for name in ("step", "split", "guarded", "last"):
        image = programs[name].image
        jobs = {"stream": proof.witness}
        if name in proof.SHAPES:
            jobs["safety"] = proof.recovery
        witnesses[name] = {key + ("_cover" if cover else ""): fn(out, name, image, cover=cover)
                           for key, fn in jobs.items() for cover in (False, True)}
    built = compile_system(out, production, pdk, None, BENCH, "resident_pins")
    checks = {backend: replay(out, backend, traces) for backend in ("verilated", "icarus", "gates")}
    return dict(links=lemmas, strict=strict, witnesses=witnesses, build=built, backends=checks)


def run(directory, pdk=None, *, compare=False):
    bound, production = sources(), verify()
    programs = examples()
    prior = json.loads(frontier.EVIDENCE.read_bytes())
    check(prior["status"] == "PASS_SUBSET_FRONTIER_DIGITAL" and prior["inputs"] == frontier.sources()
          and prior["production"] == production and prior["digital"]["proofs"]["BURST"]["status"] == "PASS"
          and all(prior[k] == programs[k].summary() for k in ("step", "split")), "G26 witness changed")
    out = fresh_output(directory)
    write_examples(out / "firmware", programs)
    boundary, strict = decide(), strict_bound.certificate()
    check(strict["status"] == "EXCLUDED_K29_STRICT", "strict boundary unresolved")
    result = dict(schema="spi-aperture-v1", production=production, inputs=bound, minimum=boundary,
                  strict=strict, programs={k: v.summary() for k, v in programs.items()},
                  model=model(out, programs))
    print(boundary["intervals"], result["model"]["traces"], flush=True)
    if pdk:
        result["digital"] = hardware(out, programs, production, pdk, result["model"]["traces"])
    check(bound == sources() and production == verify(), "input drift")
    result["status"] = "PASS_SPI_APERTURE_DIGITAL" if pdk else "PASS_SPI_APERTURE_MODEL"
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        for name, row in result.items():
            if name != "status" or pdk:
                check(json_bytes(row) == json_bytes(expected[name]), "E0100 mismatch in " + name)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path, help="include induction, controls, RTL and gates")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, args.pdk_root, compare=args.compare)
