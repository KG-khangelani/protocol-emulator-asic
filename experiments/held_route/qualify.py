# SPDX-License-Identifier: Apache-2.0
"""Qualify one isolated layout against its staged RTL and public SPI fixtures."""
from __future__ import annotations

import argparse
from pathlib import Path
import runpy

from experiments.four_op import qualify as base
from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, run_cmd
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import E92, FINAL, load, sha
from experiments.routed_pareto.check_closed import check_vectors
from experiments.routed_pareto.route_records import unpack
from experiments.spi_ceiling import run as ceiling
from experiments.spi_window import hdl, run as window
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import route
from .engine import original

WINDOW = ("exact", "four", "adaptive", "compact", "omitted", "initial", "triple", "unchecked")
CEILING = ("hold", "loose")
BACKENDS = (route.NAME, route.NAME+"-gates")


def design(folder):
    folder = base.literal(folder)
    check(folder.name == route.NAME and base.flow.resolve_work_root(folder) == folder, "unknown held route")
    src = folder / "src"
    for name in base.flow.STATIC_SRC_FILES:
        check(digest(base.literal(src / name)) == digest(ROOT / "src" / name), "changed source "+name)
    identity = route.identity_for()
    check(identity == digest(base.literal(src / "m1_engine.v")), "changed held engine")
    check(load(base.literal(src / "config_routed.json")) == unpack(E92 / "original.json.gz")["config"],
          "unmatched configuration")
    gate = base.literal(src / "runs/routed/final" / FINAL["nl_v"])
    check(gate.is_file() and gate.stat().st_size > 0, "missing routed netlist")
    return folder, gate, dict(engine=identity, files={"nl_v": digest(gate)})


def references(production):
    """The four earlier split-phase fixtures are deliberately outside this ISA."""
    cells = runpy.run_path(str(ceiling.LOCK))["PDK_FILES"]
    extended = dict(engine=sha(original()), netlist=load(hdl.REPAIR)["routes"]["extended"]["files"]["nl_v"])
    traces, sources = {}, {}
    for experiment, status, labels in ((window, "PASS_SPI_WINDOW_DIGITAL", WINDOW),
                                       (ceiling, "PASS_SPI_CEILING_DIGITAL", CEILING)):
        path = experiment.EVIDENCE
        report = load(path)
        check(report["status"] == status and report["production"] == production and
              report["inputs"] == experiment.sources(), "wrong digital source "+path.parent.name)
        digital = report["digital"]
        build = digital["build"]
        route_info = build["alternatives"]["extension"] if experiment is window else build["route"]
        check(route_info == extended and build["cells"] == cells, "different physical reference or library")
        for name in labels:
            backends = ("icarus", "verilated", "gates")
            if name in window.EXTENDED:
                backends = ("extension", "extension_gates")
            elif name in ("four", "exact"):
                backends += ("four", "four_gates")
            trace = report["model"][name]["trace"]
            check(all(digital["backends"][k][name] == trace["edges"] > 0 for k in backends),
                  "unconfirmed digital source for "+name)
            traces[name] = trace
        sources[path.parent.name] = digest(path)
    return dict(sources=sources, traces=traces, cell_sha256=cells)


def compile_design(folder, gate, out, pdk, production, cells):
    models = prepare_models(out, production)
    common = ["-DFUNCTIONAL", "-DSYNTHESIS", f"-I{folder/'src'}"]
    common += [str(models / name) for name in sorted(production["model_sha256"])]
    library = []
    for name, expected in cells.items():
        path = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name
        check(digest(path) == expected, "wrong PDK model "+name)
        library.append(str(path))
    rtl = [str(folder / "src" / name) for name in base.RTL]
    for backend, sources in zip(BACKENDS, (rtl, ["-DSIM", *library, str(gate)])):
        run_cmd(["iverilog", "-g2012", "-s", "resident_pins", "-o", str(out / backend),
                 *common, *sources, str(hdl.BENCH)], out, "compile-"+backend, 180)


def replay_result(data, production):
    refs = references(production)
    cases = {name: trace["edges"] for name, trace in refs["traces"].items()}
    return dict(status="PASS_HELD_GATE_REPLAY", variant=route.NAME, engine_sha256=data["engine"],
                netlist_sha256=data["files"]["nl_v"], production_profile=production["profile_sha256"],
                backends={b: cases.copy() for b in BACKENDS}, **refs)


def run(folder, destination, *, pdk=None, earlier=None, held=None):
    production = verify()
    folder, gate, data = design(folder)
    check((pdk is None) == (earlier is None) == (held is None), "supply PDK and both vector folders together")
    out = fresh_output(base.literal(destination))
    if pdk is None:
        # The same E0077 comparison as E0108, with no assumed constant state.
        name, result = "equivalence", base.equivalence(folder, gate, data, out, trimmed=True)
    else:
        name, result = "replay", replay_result(data, production)
        traces = result["traces"]
        paths = {k: (earlier if k in WINDOW else held).resolve() / (k+".hex") for k in traces}
        for k, path in paths.items():
            check_vectors(path, traces[k])
        compile_design(folder, gate, out, pdk, production, result["cell_sha256"])
        for b in BACKENDS:
            check(base.split_replay(out, b, paths, traces) == result["backends"][b], "incomplete replay "+b)
        for k, path in paths.items():
            check_vectors(path, traces[k])
        check(result == replay_result(data, production), "digital reference changed")
    check(design(folder)[2] == data and verify() == production, "design changed during qualification")
    (out / (name+".json")).write_bytes(json_bytes(result))
    print(name, result.get("status", "PROVEN_AND_MUTANT_CAUGHT"), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--window", type=Path, help="E0112 vector directory")
    cli.add_argument("--ceiling", type=Path, help="E0113 vector directory")
    args = cli.parse_args()
    run(args.folder, args.out, pdk=args.pdk_root, earlier=args.window, held=args.ceiling)
