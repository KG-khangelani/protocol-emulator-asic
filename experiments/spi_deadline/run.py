# SPDX-License-Identifier: Apache-2.0
"""Close the integer deadline at the one-reliable-tick limit."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from experiments.spi_aperture import run as earlier
from experiments.token_stream.hdl import compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import exclude, proof, workloads
from .firmware import compile_tight

EVIDENCE = ROOT / "evidence/E0103-spi-deadline/result.json"


def sources():
    paths = [ROOT / "docs/specs/spi-deadline.md", earlier.EVIDENCE]
    paths += [proof.HERE / n for n in ("exclude.py", "firmware.py", "workloads.py", "proof.py",
                                      "rules.sv", "run.py")]
    return {**earlier.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in paths}}


def hardware(out, production, pdk, image, traces):
    rules = proof.lemmas(out)
    jobs = {"stream": proof.stream, "safety": proof.recovery}
    checks = {label + ("_cover" if cover else ""): fn(out, image, cover=cover)
              for label, fn in jobs.items() for cover in (False, True)}
    control = proof.recovery(out, image, control=True)
    build = compile_system(out, production, pdk, None, earlier.BENCH, "resident_pins")
    backends = {k: earlier.replay(out, k, traces) for k in ("verilated", "icarus", "gates")}
    return dict(build=build, backends=backends, witnesses=dict(tight=checks), rules=rules, control=control)


def run(directory, *, pdk=None, compare=False):
    production, bound = verify(), sources()
    prior = json.loads(earlier.EVIDENCE.read_bytes())
    check(prior["inputs"] == earlier.sources() and prior["production"] == production
          and prior["status"] == "PASS_SPI_APERTURE_DIGITAL"
          and all(prior["digital"]["strict"][k]["status"] == "PASS" for k in ("twin", "transition")),
          "G27 reference changed")
    out = fresh_output(directory)
    programs = dict(tight=compile_tight(), initial=compile_tight(timeout=70),
                    omitted=compile_tight(omit_low=True), short=compile_tight(timeout=12))
    write_examples(out / "firmware", programs)
    lower = exclude.certificate()
    check(lower["status"] == "EXCLUDED_K29_STATIONARY_21" and lower["unexcluded"] == 0,
          "unresolved exclusion")
    model = workloads.model(out, programs)
    print(lower["status"], model["traces"], flush=True)
    result = dict(schema="spi-deadline-v1", production=production, inputs=bound, lower=lower, model=model,
                  programs={k: v.summary() for k, v in programs.items()})
    if pdk:
        result["digital"] = hardware(out, production, pdk, programs["tight"].image, model["traces"])
    result["status"] = "PASS_SPI_DEADLINE_DIGITAL" if pdk else "PASS_SPI_DEADLINE_MODEL"
    check(production == verify() and bound == sources(), "input drift")
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        for k, v in result.items():
            if k != "status" or pdk:
                check(json_bytes(v) == json_bytes(expected[k]), "E0103 mismatch in " + k)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, compare=args.compare)
