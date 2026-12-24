# SPDX-License-Identifier: Apache-2.0
"""Prove one reduced layout against its RTL, or replay its public pins."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import runpy

from experiments.formal_eqy import run_eqy as eq
from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, run_cmd
from experiments.routed_pareto import run_routed_pareto as flow
from experiments.routed_pareto.audit_routes import E92, FINAL, load, require, sha
from experiments.routed_pareto.check_closed import check_vectors
from experiments.routed_pareto.route_records import unpack, verify_equivalence
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import invariants, route, run as four

KEYS = ("four", "split5")
E97 = four.EVIDENCE
E99 = ROOT / "evidence/E0099-subset-frontier/result.json"
E100 = ROOT / "evidence/E0100-spi-aperture/result.json"
E103 = ROOT / "evidence/E0103-spi-deadline/result.json"
STATES = {E97: "PASS_FOUR_OPERATION_DIGITAL", E99: "PASS_SUBSET_FRONTIER_DIGITAL",
          E100: "PASS_SPI_APERTURE_DIGITAL", E103: "PASS_SPI_DEADLINE_DIGITAL"}
RTL = ("project.v", "m1_engine.v", "m1_program_store.v", "m1_data_store.v", "m1_input_sync.v")


def literal(path):
    """E0077 writes workspace-relative filenames into a Yosys script."""
    full = ROOT / path
    require(full.resolve() == full and full.is_relative_to(ROOT) and
            re.fullmatch(r"[A-Za-z0-9_./-]+", full.relative_to(ROOT).as_posix()),
            "expected a literal path inside the worktree")
    return full


def design(folder, *, variant=route):
    """Only accept the two isolated engines. Never source a staged script."""
    folder = literal(folder)
    key = folder.name
    require(key in KEYS and flow.resolve_work_root(folder) == folder, "unknown minimum route")
    src = folder / "src"
    for name in flow.STATIC_SRC_FILES:
        require(digest(literal(src / name)) == digest(ROOT / "src" / name), "changed source " + name)
    identity = variant.identity_for(key)
    require(sha(variant.engine(key)) == identity == digest(literal(src / "m1_engine.v")), "wrong engine")
    require(load(literal(src / "config_routed.json")) == unpack(E92 / "original.json.gz")["config"],
            "unmatched configuration")
    gate = literal(src / "runs/routed/final" / FINAL["nl_v"])
    require(gate.is_file() and gate.stat().st_size > 0, "missing routed netlist")
    return folder, gate, dict(engine=identity, files={"nl_v": digest(gate)})


def equivalence(folder, gate, data, out, *, trimmed=False):
    src = [folder / "src" / name for name in RTL]
    mutant, cells = out / "mutant.v", out / "cells.v"
    mutation = eq.make_single_gate_mutant(gate, mutant)
    library = eq.generate_formal_stdcell_lib(eq.extract_used_cells([gate, mutant]), cells)

    if trimmed:
        comparison = {}
        for field, name, nl in (("actual", "routed", gate), ("control", "mutant", mutant)):
            comparison[field] = eq.run_yosys_equiv(name, src, nl, cells, out, expect_pass=field == "actual")
            comparison[field].pop("runtime_s")
    else:
        comparison = invariants.compare(folder.name, src, gate, mutant, cells, out)
    record = dict(variant=folder.name, engine_sha256=data["engine"], model_sha256=digest(cells),
                  cell_types=len(library), mutation=mutation, **comparison)
    print(verify_equivalence(record, data), flush=True)
    return record


def references(key, production, *, extra=False, deadline=False):
    """Bind every case to a completed digital run and the public cell models."""
    require(key in KEYS and (not extra or key == "split5"), "unexpected replay selection")
    require(not deadline or extra, "deadline replay requires the aperture comparison")
    cases = {E97: ("spi", "events", "uart", "reject")} if key == "four" else {E99: ("split",)}
    if extra:
        cases[E100] = ("guarded", "last")
    if deadline:
        cases[E103] = ("tight", "controls")
    baseline = load(E97)
    require(baseline["status"] == STATES[E97] and baseline["production"] == production and
            baseline["engine_sha256"] == route.identity_for("four"), "wrong E0097 reference")
    cells = baseline["digital"]["build"]["cells"]
    traces, sources = {}, {}
    for path, names in cases.items():
        record = load(path)
        require(record["status"] == STATES[path] and record["production"] == production,
                f"unqualified replay source {path.name}")
        require(record["digital"]["build"]["cells"] == cells, "different gate models")
        backend = "four" if path == E97 else "gates"
        for name in names:
            row = record["model"]["traces"][name]
            require(record["digital"]["backends"][backend][name] == row["edges"] > 0,
                    "unconfirmed source replay " + name)
            traces[name] = row
        sources[path.parent.name] = digest(path)
    return dict(sources=sources, traces=traces, cell_sha256=cells)


def compile_split(folder, gate, out, pdk, production, cells):
    """Use the exact staged split RTL and its own netlist with the same testbench."""
    models = prepare_models(out, production)
    sram = [str(models / name) for name in sorted(production["model_sha256"])]
    # Preserve the model order of the public replay (UDP before cells).
    lock = runpy.run_path(str(ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"))
    require(cells == lock["PDK_FILES"], "wrong E0099 library")
    library = []
    for name, expected in lock["PDK_FILES"].items():
        path = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name
        require(digest(path) == expected, "wrong PDK model " + name)
        library.append(str(path))
    for backend, sources in (("split5", [str(folder / "src" / name) for name in RTL]),
                             ("split5-gates", ["-DSIM", *library, str(gate)])):
        run_cmd(["iverilog", "-g2012", "-s", "resident_pins", "-o", str(out / backend),
                 "-DFUNCTIONAL", "-DSYNTHESIS", f"-I{folder/'src'}", *sram, *sources, str(four.BENCH)],
                out, "compile-" + backend, 180)


def split_replay(out, backend, paths, traces):
    checked = {}
    for name, path in paths.items():
        n = check_vectors(path, traces[name])
        label = backend + "-" + name
        run_cmd(["vvp", str(out / backend), "+vectors=" + str(path)], out, label, 2400)
        lines = (out / (label + ".log")).read_text(encoding="utf-8").splitlines()
        require(lines.count(f"PIN_EDGES={n}") == 1, "incomplete " + label)
        checked[name] = n
        print(label, n, flush=True)
    return checked


def replay(folder, gate, data, out, production, vectors, pdk, extra, deadline=None):
    key = folder.name
    options = dict(extra=extra is not None, deadline=deadline is not None)
    refs = references(key, production, **options)
    traces = refs["traces"]
    folders = dict(guarded=extra, last=extra, tight=deadline, controls=deadline)
    paths = {n: folders.get(n, vectors).resolve() / (n+".hex") for n in traces}
    expected = {n: check_vectors(path, traces[n]) for n, path in paths.items()}
    if key == "four":
        four.compile_reduced(out, production, gate=gate, pdk=pdk)
        backends = {"four-gates": four.replay(out, vectors.resolve(), traces, "four-gates")}
    else:
        compile_split(folder, gate, out, pdk, production, refs["cell_sha256"])
        backends = {name: split_replay(out, name, paths, traces) for name in ("split5", "split5-gates")}
    require(all(rows == expected for rows in backends.values()), "incomplete minimum replay")
    for name, path in paths.items():
        check_vectors(path, traces[name])
    require(references(key, production, **options) == refs, "replay references changed")
    return dict(status="PASS_MINIMUM_GATE_REPLAY", variant=key, engine_sha256=data["engine"],
                netlist_sha256=data["files"]["nl_v"], production_profile=production["profile_sha256"],
                backends=backends, **refs)


def run(folder, destination, *, vectors=None, pdk=None, extra=None, deadline=None, trimmed=False):
    production = verify()
    if trimmed:
        from experiments.trimmed import route as variant
    else:
        variant = route
    folder, gate, data = design(folder, variant=variant)
    require((vectors is None) == (pdk is None), "supply both --pdk-root and --vectors for replay")
    require(extra is None or (pdk is not None and folder.name == "split5"), "--extra requires split5 replay")
    require(deadline is None or extra is not None, "--deadline needs --extra")
    out = fresh_output(literal(destination))
    if pdk is None:
        name, result = "equivalence", equivalence(folder, gate, data, out, trimmed=trimmed)
    else:
        name = "replay"
        result = replay(folder, gate, data, out, production, vectors, pdk, extra, deadline)
    require(design(folder, variant=variant)[2] == data and verify() == production, "design changed during qualification")
    (out / (name + ".json")).write_bytes(json_bytes(result))
    print(folder.name, name, result.get("status", "PROVEN_AND_MUTANT_CAUGHT"), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path, help="replay instead of proving equivalence")
    cli.add_argument("--vectors", type=Path, help="E0097 four or E0099 split public traces")
    cli.add_argument("--extra", type=Path, help="also exercise the E0100 guarded and last traces on split5")
    cli.add_argument("--deadline", type=Path, help="add E0103 timing and failing controls to --extra")
    cli.add_argument("--trimmed", action="store_true", help="verify the separate G36 implementation")
    args = cli.parse_args()
    run(args.folder, args.out, vectors=args.vectors, pdk=args.pdk_root, extra=args.extra,
        deadline=args.deadline, trimmed=args.trimmed)
