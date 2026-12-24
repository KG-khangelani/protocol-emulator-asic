# SPDX-License-Identifier: Apache-2.0
"""Prove the six-frame threshold and pair training with the last-tick SPI target."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from experiments.serial_spi.run import compile_seven, REPAIRS
from experiments.spi_aperture.run import BENCH, replay
from experiments.spi_ceiling import run as ceiling
from experiments.spi_deadline import run as deadline
from experiments.token_stream.hdl import compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import firmware, limit, proof, workloads

EVIDENCE = ROOT / "evidence/E0117-uart-training/result.json"
REDUCED = ("split", "six", "tight")
BACKENDS = ("icarus", "verilated", "gates")


def sources():
    paths = [ROOT / "docs/specs/uart-training.md", ceiling.EVIDENCE, REPAIRS,
             ROOT / "experiments/serial_spi/run.py", BENCH]
    paths += [proof.HERE / n for n in ("firmware.py", "limit.py", "workloads.py", "proof.py",
                                       "cells.sv", "effects.sv", "projection.sv", "run.py")]
    return {**ceiling.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in paths}}


def collection():
    short = {"pin"+str(n): firmware.compile_train("pin", n) for n in range(5)}
    return dict(**firmware.programs(), **short, six=firmware.compile_train("split", 6))


def hardware(out, production, pdk, seven, programs, traces):
    jobs = proof.check_all(out, programs)
    build = compile_system(out, production, pdk, None, BENCH, "resident_pins")
    build["seven_netlist"] = compile_seven(out, production, pdk, seven, build["cells"])
    backends = {k: replay(out, k, traces) for k in BACKENDS}
    backends["min7"] = replay(out, "min7", {k: traces[k] for k in REDUCED})
    return dict(build=build, checks=jobs, backends=backends)


def audit(report):
    """Recompute the capacity tests and bind the joined workloads to both routes."""
    programs = collection()
    model = report["model"]
    digital = report["digital"]
    inputs, jobs = digital["build"], digital["checks"]
    check(set(jobs["waveforms"]) == set(programs) and
          report["minimum"] == limit.census(programs) and
          report["programs"] == {k: p.summary() for k, p in programs.items()}, "changed training set")
    route = json.loads(REPAIRS.read_bytes())["routes"]["seven-triple"]
    prior = json.loads(deadline.EVIDENCE.read_bytes())
    check(inputs["seven_netlist"] == route["files"]["nl_v"] and
          inputs["cells"] == prior["digital"]["build"]["cells"] and
          model["traces"]["tight"] == prior["model"]["traces"]["tight"], "route or SPI drift")
    for key, program in programs.items():
        job = jobs["waveforms"][key]
        check(job["status"] == "PASS" and job["mode"] == "prove" and
              job["binary_sha256"] == program.image["binary_sha256"] and
              job["profile_sha256"] == sha256(proof.profile(program)).hexdigest(), "bad proof "+key)
        params = program.params
        n = params["training"]
        output = workloads.levels(n, params["tx0"], params["tx1"])
        expected = bytes(output)
        wire = b"".join(bytes([x])*firmware.P for x in expected)+bytes([1]*4)
        cost = program.summary()
        check(model["observations"][key] ==
              dict(load=cost["load_edges"], cells=len(output), halt_edge=len(wire)-3,
                   bytes=[0x55]*n+[params["tx0"], params["tx1"]],
                   terminal=0xa0+(cost["words"]-1)%32, wire_sha256=sha256(wire).hexdigest())
              and model["traces"][key]["edges"] == len(wire)+cost["load_edges"], "framing "+key)
    check({k: r["first_mismatch"] for k, r in model["controls"].items()} ==
          {"duplicate": 74648, "early": 433, "pin_high": 3}, "lost timing control")
    table = {k: row["edges"] for k, row in model["traces"].items()}
    check(set(table) == set(programs) | {"controls", "tight"} and
          digital["backends"] == {**{b: table for b in BACKENDS}, "min7": {k: table[k] for k in REDUCED}},
          "incomplete gate comparison")
    check(set(jobs["projection"]) == {"prove", "cover", "bmc"}, "incomplete decoder check")
    for mode, job in jobs["projection"].items():
        baseline, code = proof.derivative(mutant=mode == "bmc")
        check(job["mode"] == mode and job["baseline_sha256"] == baseline and
              job["comparison_sha256"] == sha256(code.encode("ascii")).hexdigest() and
              job["status"] == ("FAIL" if mode == "bmc" else "PASS"), "decoder relation "+mode)
    pair, local = jobs["projection"], jobs["local"]
    check(len(pair["cover"]["reached_steps"]) == 4 and pair["bmc"]["counterexample_step"] == 2
          and local["proof"]["status"] == "PASS" and len(local["examples"]["reached_steps"]) == 5
          and local["drain"]["counterexample_step"] == 3 and local["loop"]["counterexample_step"] == 4,
          "lost local proof or controls")


def run(directory, *, pdk=None, seven=None, compare=False):
    check(bool(pdk) == bool(seven), "provide both PDK and seven-class netlist")
    production, bound = verify(), sources()
    out = fresh_output(directory)
    programs = collection()
    write_examples(out / "firmware", programs)
    result = dict(schema="uart-training-v1", production=production, inputs=bound,
                  minimum=limit.census(programs), programs={k: v.summary() for k, v in programs.items()},
                  model=workloads.model(out, programs))
    if pdk:
        result["digital"] = hardware(out, production, pdk, seven, programs, result["model"]["traces"])
        audit(result)
    result["status"] = "PASS_UART_TRAINING_DIGITAL" if pdk else "PASS_UART_TRAINING_MODEL"
    check(production == verify() and bound == sources(), "changed inputs")
    if compare:
        previous = json.loads(EVIDENCE.read_bytes())
        for k, v in result.items():
            if k != "status" or pdk:
                check(json_bytes(v) == json_bytes(previous[k]), "E0117 mismatch in "+k)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--seven-netlist", type=Path, help="E0096 seven-triple netlist")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, seven=args.seven_netlist, compare=args.compare)
