# SPDX-License-Identifier: Apache-2.0
"""A constructive minimum within the nine v1 operation classes."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import runpy

from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, run_cmd
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from experiments.token_stream.hdl import compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import proof
from .programs import examples
from .subset import GROUPS, HERE, ISA, census, identity, reduced
from .workloads import model

EVIDENCE = ROOT / "evidence/E0097-four-opcode-controller/result.json"
BENCH = HERE.parent / "resident_io/pins.sv"


def sources():
    from experiments.resident_io.run import sources as underlying
    result = underlying()
    extra = [ISA, ROOT / "docs/specs/four-operations.md", HERE.parent / "token_stream/hdl.py"]
    extra += [HERE / name for name in ("programs.py", "subset.py", "proof.py", "run.py", "workloads.py",
                                      "pair.sv", "necessity.sv", "stream.sv", "strengthen.svh")]
    for p in extra:
        result[p.relative_to(ROOT).as_posix()] = digest(p)
    return result


def compile_reduced(out, production, *, gate=None, pdk=None):
    version = "four-gates" if gate else "four"
    if gate:
        lock = runpy.run_path(str(ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"))
        sources = ["-DSIM"]
        for name, sha in lock["PDK_FILES"].items():
            path = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name
            lock["checked"](path.read_bytes(), sha, name)
            sources.append(str(path))
        sources.append(str(gate.resolve()))
        models = prepare_models(out, production)
    else:
        rtl = out / "four.v"
        rtl.write_bytes(reduced())
        check(digest(rtl) == identity(), "unstable engine")
        sources = [str(rtl) if k == "m1_engine.v" else str(ROOT / "src" / k)
                   for k in sorted(production["source_sha256"])]
        models = out / "models"
    sram = [str(models / name) for name in sorted(production["model_sha256"])]
    run_cmd(["iverilog", "-g2012", "-s", "resident_pins", "-o", str(out / version),
             "-DFUNCTIONAL", "-DSYNTHESIS", f"-I{ROOT/'src'}", *sram, *sources, str(BENCH)],
            out, "compile-"+version, 180)


def replay(out, vector_dir, traces, backend):
    extra = ("reject",) if backend.startswith("four") else ("split",)
    cases = ("spi", "events", "uart") + extra + (("pairs",) if backend == "verilated" else ())
    report = {}
    for case in cases:
        path = vector_dir / (case+".hex")
        raw = bytes.fromhex(path.read_text(encoding="ascii"))
        record = traces[case]
        check(hashlib.sha256(raw).hexdigest() == record["vectors_sha256"]
              and len(raw) == 6*record["edges"], f"bad stimulus {case}")
        label = backend+"-"+case
        command = [str(out / backend)] if backend == "verilated" else ["vvp", str(out / backend)]
        command += [f"+vectors={path}"]
        if case == "pairs":
            command.append("+pairs")
        run_cmd(command, out, label, 2400)
        lines = (out / (label + ".log")).read_text(encoding="utf-8").splitlines()
        check(lines.count(f"PIN_EDGES={record['edges']}") == 1, "incomplete replay " + label)
        report[case] = record["edges"]
        if case == "pairs":
            for name in ("BYTE_PAIRS", "WIDTH_SCHEDULES"):
                check(lines.count(name + "=65536") == 1, "missing sweep " + name)
                report[name] = 65536
        print(label, report[case], flush=True)
    return report


def hardware(out, program, production, pdk, traces):
    built = compile_system(out, production, pdk, None, BENCH, "resident_pins")
    compile_reduced(out, production)
    backends = {k: replay(out, out, traces, k) for k in ("four", "verilated", "icarus", "gates")}
    proofs = {k: proof.requirement(out, k) for k in GROUPS}
    controls = {k: proof.requirement(out, k, control=True) for k in GROUPS}
    proofs["projection"] = proof.projection(out)
    controls["alias"] = proof.projection(out, alias=True)
    for name in ("recovery", "stream"):
        for covered in (False, True):
            key = name + ("_cover" if covered else "")
            proofs[key] = getattr(proof, name)(out, program, cover=covered)
    proofs["exchange"] = proof.exchange(out, program)
    return dict(build=built, backends=backends, proofs=proofs, expected_failures=controls)


def run(directory, pdk=None, *, compare=False):
    production, inputs = verify(), sources()
    check(len(production["files_sha256"]) == 20, "wrong production profile")
    out = fresh_output(directory)
    programs = examples()
    write_examples(out / "firmware", programs)
    images = {k: v.image for k, v in programs.items()}
    result = dict(schema="four-operations-v1", production=production, inputs=inputs,
                  operations=census(), engine_sha256=identity(),
                  programs={k: v.summary() for k, v in programs.items()}, model=model(out, images))
    print(result["operations"], result["model"]["controls"], flush=True)
    if pdk:
        result["digital"] = hardware(out, images["spi"], production, pdk, result["model"]["traces"])
    check(sources() == inputs and production == verify(), "input drift")
    result["status"] = "PASS_FOUR_OPERATION_DIGITAL" if pdk else "PASS_FOUR_OPERATION_MODEL"
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        for k, v in result.items():
            if k == "status" and not pdk:
                continue
            check(json_bytes(v) == json_bytes(expected[k]), "E0097 mismatch in " + k)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path, help="include proofs, controls, RTL and submitted gates")
    cli.add_argument("--compare", action="store_true")
    opts = cli.parse_args()
    run(opts.out, opts.pdk_root, compare=opts.compare)
