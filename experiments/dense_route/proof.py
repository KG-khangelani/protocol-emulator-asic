# SPDX-License-Identifier: Apache-2.0
"""Compare a staged dense system and its routed implementation in two ways."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

from experiments.four_op import lockstep as sat, price as reference, qualify
from experiments.held_route.lockstep import inventory as held_inventory
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import CORNERS, TOP, load, sha
from experiments.routed_pareto.closures import stage
from experiments.routed_pareto.route_records import verify_equivalence
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import influence, reports, route


@contextmanager
def offline(proof):
    """Keep the frozen E0077 and direct SAT runners local, even on a fresh host."""
    def execute(cmd, **kwargs):
        check(cmd[:3] == ["docker", "run", "--rm"], "unexpected solver command")
        flags = ["--pull", "never"]
        args = cmd[3:]
        if args[:1] == ["-v"]:
            check(args[1] == f"{ROOT}:/workspace", "unknown solver mount")
            flags += ["--network", "none", "--cpus", "1", "--memory", "1500m",
                      "--mount", f"type=bind,source={ROOT},target=/workspace,readonly",
                      "--mount", f"type=bind,source={proof},target=/workspace/{proof.relative_to(ROOT).as_posix()}"]
            args = args[2:]
        else:
            check(args[:2] == ["--network", "none"], "network enabled")
        args = [route.BENCH if arg == qualify.eq.WORKBENCH_IMAGE else arg for arg in args]
        check(sum(arg in (route.BENCH, route.flow.LIBRELANE_IMAGE) for arg in args) == 1, "unknown tool image")
        return subprocess.run([*cmd[:3], *flags, *args], **kwargs)

    # Redirect only these three single-process Python helpers, never the stdlib.
    helpers = (sat, qualify.eq, sys.modules[qualify.eq.generate_formal_stdcell_lib.__module__])
    check(all(h.subprocess is subprocess for h in helpers), "unexpected solver runtime")
    try:
        for helper in helpers:
            helper.subprocess = SimpleNamespace(run=execute, STDOUT=subprocess.STDOUT)
        yield
    finally:
        for helper in helpers:
            helper.subprocess = subprocess


def inventory(kind, *, variant=route):
    """Count the dense loader and the controller state independently of synthesis."""
    if variant is not route:
        return variant.inventory(kind)
    live = set(held_inventory([])["paired"])
    live -= {f"store.word_valid[{i}]" for i in range(128)}
    live |= {"program_bank[4]", "load_error"} | {f"initialized_count[{i}]" for i in range(8)}
    live |= {"engine.phase_active", "engine.phase_prepared", "engine.shift_period[0]"}
    upper = {f"engine.shift_period[{i}]" for i in range(1, 16)}
    if kind == "full":
        live |= upper | {"engine.shift_tx_slot"}
        upper = set()
    check(len(live) == {"full": 235, "seven": 219}[kind], "unexpected state count")
    return dict(paired=sorted(live), rtl_only=sorted(upper), reset_zero=True,
                zero=dict(gate=[], gold=list(range(len(live), len(live)+len(upper)))))


def match(kind, gold, gate, *, variant=route):
    relation = inventory(kind, variant=variant)
    watches = {}
    for side, bits in (("gold", gold), ("gate", gate)):
        aliases = {n: q for q, group in bits.items() for n in group}
        check(len(aliases) == sum(map(len, bits.values())), "ambiguous Q alias")
        ordered = relation["paired"] + (relation["rtl_only"] if side == "gold" else [])
        check(set(ordered) <= aliases.keys(), f"missing {side} Q aliases {set(ordered)-aliases.keys()}")
        watches[side] = [aliases[n] for n in ordered]
        check(len(ordered) == len(bits) and set(watches[side]) == set(bits), "unwatched Q "+side)
    return watches, relation


def pair(kind, path, stem, *, variant=route):
    gold, gate = (load(path / f"state-{n}.json")["modules"][TOP] for n in ("gold", stem))
    watches, relation = match(kind, sat.state(gold), sat.state(gate), variant=variant)
    modules = dict(gold=sat.instrument(gold, watches["gold"]), gate=sat.instrument(gate, watches["gate"]))
    return dict(modules=modules), sat.miter(watches, relation), relation


def validate(result, kind, ids, *, variant=route):
    """Recheck the miter, solver programs and exact obligations from retained transcripts."""
    check(ids["netlist_sha256"] != ids["mutant_sha256"] and
          all(re.fullmatch("[a-f0-9]{64}", h) for h in ids.values()), "invalid direct inputs")
    relation = inventory(kind, variant=variant)
    bits = len(relation["paired"])
    sizes = dict(gate=bits, gold=bits+len(relation["rtl_only"]))
    bench = sat.miter({k: range(n) for k, n in sizes.items()}, relation)
    jobs = {}
    for name in sat.obligations(relation):
        job = result["jobs"][name]
        check(re.fullmatch("[a-f0-9]{64}", job["log_sha256"]), "invalid SAT log hash")
        fields = sat.inspect_job(name, job["transcript"], relation)
        jobs[name] = dict(log_sha256=job["log_sha256"], transcript=job["transcript"], **fields)
    expected = dict(status="PASS_RESET_LOCKSTEP", variant=kind, **ids, relation=relation, jobs=jobs,
                    miter_sha256=sha(bench.encode()),
                    scripts={k: sha(sat.solve_script(k, relation).encode()) for k in ("gate", "mutant")})
    check(json_bytes(result) == json_bytes(expected), "inconsistent direct comparison")
    return dict(status=expected["status"], state_bits=sizes, zero_bits={k: len(v) for k, v in relation["zero"].items()},
                public_outputs=24, sram_inputs=sum(sat.OUTPUTS.values())-24, shared_read_data=32,
                mutant_differences=jobs["control"]["differences"])


def identities(design, production, eq):
    return dict(engine_sha256=design["engine"], netlist_sha256=design["files"]["nl_v"],
                rtl_sha256=sha(json_bytes(design["sources"])), model_sha256=eq["model_sha256"],
                mutant_sha256=eq["control"]["netlist_sha256"], production_profile=production["profile_sha256"])


def mode_mutant(text, *, variant=route):
    """Replace the first inverter reached through buffers from the loader mode pin."""
    cells = re.findall(r"sg13cmos5l_(?:inv|buf)_\d+\s+\w+\s+\([^;]*\);", text)
    # Another technology mapping may expose an inverter on a different
    # public loader selector. A1 and A2 always use the mode bit.
    start = getattr(variant, "CONTROL_PIN", "ui_in[7]")
    check(start in ("ui_in[7]", "ui_in[6]", "ui_in[5]"), "invalid loader selector")
    paths = {start: []}
    for _ in range(len(cells)+1):
        prior = dict(paths)
        for cell in cells:
            pins = dict(re.findall(r"\.(\w+)\(([^)]+)\)", cell))
            if pins.get("A") not in prior:
                continue
            path = [*prior[pins["A"]], cell]
            if cell.startswith("sg13cmos5l_inv_"):
                check(set(pins) == {"A", "Y"} and text.count(cell) == 1, "ambiguous mode inverter")
                replacement = cell.replace("sg13cmos5l_inv_", "sg13cmos5l_buf_", 1).replace(".Y(", ".X(")
                return text.replace(cell, replacement, 1), path
            if "X" in pins:
                paths.setdefault(pins["X"], path)
        if prior == paths:
            break
    raise ValueError("no mode inverter control")


def equivalence(folder, net, design, out, *, variant=route):
    eq = qualify.eq
    mutant, cells = out / "mutant.v", out / "cells.v"
    text, path = mode_mutant(net.read_bytes().decode(), variant=variant)
    mutant.write_bytes(text.encode())
    library = eq.generate_formal_stdcell_lib(eq.extract_used_cells([net, mutant]), cells)
    sources = [folder / "src" / name for name in qualify.RTL]
    record = dict(variant=folder.name, engine_sha256=design["engine"], model_sha256=digest(cells),
                  cell_types=len(library), mode_path=path)
    for field, name, source in (("actual", "routed", net), ("control", "mutant", mutant)):
        result = eq.run_yosys_equiv(name, sources, source, cells, out, expect_pass=field == "actual")
        result.pop("runtime_s")
        record[field] = result
    print(verify_equivalence(record, design), flush=True)
    return record


def probe_bit(folder):
    sta = stage(folder / "src/runs/routed", "openroad-stapostpnr")
    return influence.probe(reports.first_path(sta / CORNERS[1] / "max.rpt"))


def run(folder, destination, *, variant=route):
    production = verify()
    folder, net, design = variant.design(folder)
    kind = folder.name
    out = fresh_output(qualify.literal(destination))
    with offline(out):
        eq = equivalence(folder, net, design, out, variant=variant)
        (out / "equivalence.json").write_bytes(json_bytes(eq))
        ids = identities(design, production, eq)
        sat.yosys(out, "prepare", sat.prepare(folder, net, out / "cells.v"))
        for stem in ("gate", "mutant"):
            modules, miter, relation = pair(kind, out, stem, variant=variant)
            (out / (stem+".json")).write_bytes(json.dumps(modules).encode())
            (out / (stem+"-pair.v")).write_bytes(miter.encode())
            sat.yosys(out, stem, sat.solve_script(stem, relation))
        bits = len(relation["paired"])
        index = probe_bit(folder)
        influence.run(out, bits, index)
        print(influence.assess(influence.collect(out, bits, index), bits, index), flush=True)
    check(verify() == production and variant.design(folder)[2] == design and
          digest(out / "cells.v") == ids["model_sha256"] and digest(out / "mutant.v") == ids["mutant_sha256"]
          and digest(out / "gate-pair.v") == digest(out / "mutant-pair.v"), "changed proof inputs")
    result = dict(status="PASS_RESET_LOCKSTEP", variant=kind, **ids, relation=relation,
                  miter_sha256=digest(out / "gate-pair.v"),
                  scripts={k: digest(out / (k+".ys")) for k in ("gate", "mutant")},
                  jobs={k: sat.receipt(out / (k+".txt"), k, relation) for k in sat.obligations(relation)})
    print(validate(result, kind, ids, variant=variant), flush=True)
    (out / "lockstep.json").write_bytes(json_bytes(result))


def collect(folder, directory, *, variant=route):
    """Check actual solver inputs against the layout before compacting the jobs."""
    folder, gate, _ = variant.design(folder)
    out = qualify.literal(directory)
    cells, mutant = out / "cells.v", out / "mutant.v"
    eq, direct = load(out / "equivalence.json"), load(out / "lockstep.json")
    mutated, path = mode_mutant(gate.read_bytes().decode(), variant=variant)
    check(path == eq["mode_path"] and mutated.encode() == mutant.read_bytes() and
          digest(mutant) == eq["control"]["netlist_sha256"] and digest(cells) == eq["model_sha256"],
          "unmatched proof inputs")
    models = sorted(qualify.eq.extract_used_cells([gate, mutant]))
    check(sorted(re.findall(r"^module (\w+)", cells.read_text(encoding="utf-8"), re.M)) == models,
          "missing functional model")
    aliases, solver = {}, {}
    for name in ("routed", "mutant"):
        script = (out / f"equiv_{name}.ys").read_text(encoding="utf-8")
        aliases[name] = reference.proof_sources(script, folder.relative_to(ROOT).as_posix(), out, name)
        verdict = f"/workspace/{out.relative_to(ROOT).as_posix()}/status_{name}.txt"
        check(script.count("equiv_make gold gate equiv\n") == 1 and
              script.endswith(f"opt_clean\nequiv_induct -seq 1\nequiv_simple\ntee -o {verdict} equiv_status -assert\n"),
              "changed equivalence procedure")
        solver[name] = (out / f"status_{name}.txt").read_text(encoding="utf-8")
    check((out / "prepare.ys").read_bytes() == sat.prepare(folder, gate, cells).encode(), "wrong direct inputs")
    for stem in ("gate", "mutant"):
        modules, miter, relation = pair(folder.name, out, stem, variant=variant)
        check(load(out / (stem+".json")) == modules and direct["relation"] == relation and
              (out / (stem+"-pair.v")).read_bytes() == miter.encode() and
              (out / (stem+".ys")).read_bytes() == sat.solve_script(stem, relation).encode(),
              "changed direct SAT data")
    check(direct["jobs"] == {n: sat.receipt(out / (n+".txt"), n, relation) for n in sat.obligations(relation)},
          "changed solver receipt")
    return dict(equivalence=eq, models=models, aliases=aliases, solver=solver, lockstep=direct,
                influence=influence.collect(out, len(relation["paired"]), probe_bit(folder)))


def assess(data, production, *, variant=route):
    system = data["proof"]
    kind, eq = data["variant"], system["equivalence"]
    counts = verify_equivalence(eq, data)
    path, models = eq["mode_path"], system["models"]
    inverter = path[-1].split()[0]
    check(eq["variant"] == kind and mode_mutant("\n".join(path), variant=variant)[1] == path and
          models == sorted(set(models)) and len(models) == eq["cell_types"] and
          {inverter, inverter.replace("_inv_", "_buf_"), "sg13cmos5l_dfrbpq_1"} <= set(models),
          "wrong mode inverter or library")
    for field, name in (("actual", "routed"), ("control", "mutant")):
        row, aliases, log = eq[field], system["aliases"][name], system["solver"][name]
        check(len(aliases) == len(set(aliases)) == row["alias_dffs_paired"] and
              aliases == system["aliases"]["routed"] and
              all(re.fullmatch(r"equiv_add \\\S+_gold \\\S+_gate", s) for s in aliases),
              "unconfirmed equivalence aliases")
        numbers = tuple(row["equiv_cells_"+k] for k in ("total", "proven", "unproven"))
        found = re.findall(r"Found (\d+) \$equiv cells in equiv:\s+"
                           r"Of those cells (\d+) are proven and (\d+) are unproven\.", log)
        end = ("Equivalence successfully proven!" if field == "actual" else
               f"ERROR: Found {numbers[2]} unproven $equiv cells in 'equiv_status -assert'.")
        check(row["name"] == name and row["expect_pass"] is (field == "actual") and
              found == [tuple(map(str, numbers))] and log.strip().endswith(end), "unconfirmed solver verdict")
    direct = validate(system["lockstep"], kind, identities(data, production, eq), variant=variant)
    index = influence.probe(data["checks"]["paths"][CORNERS[1]]["setup"])
    dependence = influence.assess(system["influence"], direct["state_bits"]["gate"], index)
    return dict(**counts, direct=direct, mode_inverter=path[-1].split()[1], inverter_cell=inverter, cell_types=len(models),
                influence=dependence)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    run(args.folder, args.out)
