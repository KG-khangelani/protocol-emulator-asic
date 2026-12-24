# SPDX-License-Identifier: Apache-2.0
"""Check a complete serial decision, service, abort and rearm on one v1."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output, run_cmd
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from experiments.spi_aperture.run import BENCH, replay
from experiments.spi_profiles import catalog
from experiments.token_stream.hdl import compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import proof, workloads

EVIDENCE = ROOT / "evidence/E0104-serial-spi/result.json"
REPAIRS = ROOT / "evidence/E0096-repaired-routes/result.json"


def sources():
    paths = [ROOT / "docs/specs/serial-spi.md", catalog.EVIDENCE, REPAIRS]
    paths += [proof.HERE / name for name in ("firmware.py", "workloads.py", "proof.py", "bridge.sv", "run.py")]
    return {**catalog.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in paths}}


def compile_seven(out, production, pdk, seven, cells):
    record = json.loads(REPAIRS.read_bytes())
    selected = record["routes"]["seven-triple"]
    check(record["status"] == "PASS_REPAIRED_ROUTES" and record["production"] == production
          and selected["quality"]["status"] == "PASS_MEASURED_CHECKS"
          and digest(seven) == selected["files"]["nl_v"], "unqualified seven-class netlist")
    models = [str(out / "models" / name) for name in sorted(production["model_sha256"])]
    libs = [str(pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name) for name in cells]
    run_cmd(["iverilog", "-g2012", "-s", "resident_pins", "-o", str(out / "min7"),
             "-DFUNCTIONAL", "-DSYNTHESIS", "-DSIM", f"-I{ROOT/'src'}", *models, *libs,
             str(seven.resolve()), str(BENCH)], out, "compile-min7", 180)
    check(digest(seven) == selected["files"]["nl_v"], "netlist changed during compilation")
    return selected["files"]["nl_v"]


def hardware(out, production, pdk, seven, program, traces):
    checks = proof.run(out, program)
    build = compile_system(out, production, pdk, None, BENCH, "resident_pins")
    build["seven_netlist"] = compile_seven(out, production, pdk, seven, build["cells"])
    backends = {k: replay(out, k, traces) for k in ("verilated", "icarus", "gates", "min7")}
    return dict(build=build, backends=backends, proofs=checks)


def run(directory, *, pdk=None, seven=None, compare=False):
    check(bool(pdk) == bool(seven), "supply both a PDK root and E0096 netlist, or neither")
    production, bound = verify(), sources()
    catalog.verify_catalogue(catalog.portfolio(), json.loads(catalog.prior.EVIDENCE.read_bytes()),
                             production, record=json.loads(catalog.EVIDENCE.read_bytes()))
    out = fresh_output(directory)
    programs = workloads.programs()
    write_examples(out / "firmware", programs)
    model = workloads.model(out, programs)
    result = dict(schema="serial-spi-v1", production=production, inputs=bound, model=model,
                  programs={k: v.summary() for k, v in programs.items()})
    if pdk:
        result["digital"] = hardware(out, production, pdk, seven, programs["parity"], model["traces"])
    result["status"] = "PASS_SERIAL_SPI_DIGITAL" if pdk else "PASS_SERIAL_SPI_MODEL"
    check(production == verify() and bound == sources(), "input drift")
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        for key, row in result.items():
            if key != "status" or pdk:
                check(json_bytes(row) == json_bytes(expected[key]), "E0104 mismatch in " + key)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--seven-netlist", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, seven=args.seven_netlist, compare=args.compare)
