# SPDX-License-Identifier: Apache-2.0
"""Measure the physical cost of B2 forwarding relative to B1."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path

from experiments.choice_route import area, timing
from experiments.dense_route import physical, price as dense, proof
from experiments.four_op.price import verify_starting_point
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import FINAL, read_wires, sha
from experiments.routed_pareto.route_records import save, unpack
from experiments.rows_route import feedback, measure, price as prior
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import paths, route, transfer

E133 = ROOT / "evidence/E0133-staged-route"
PLANS = {"plain"} | {name for kind, name in route.REPAIRS if kind == route.KEY}


def baseline(production):
    """Reconstruct B1, including its matched seven-class comparison."""
    result = prior.replay_audit(prior.E126)
    report = prior.E126 / "result.json"
    check(json_bytes(result) == report.read_bytes() and result["status"] == "PASS_ROWS_ROUTE" and
          result["production"] == production, "unconfirmed B1 baseline")
    label = result["selected"]["b1"]
    old = result["routes"][label]
    control = unpack(prior.E126 / (label+".json.gz"))
    sources = route.identities(route.KEY)
    check(old["capture_sha256"] == sha(json_bytes(control)) and
          old["quality"]["status"] == "PASS_MEASURED_CHECKS" and old["id"] == 0xb1 and old["ff"] == 157 and
          set(old["sources"]) == set(sources) and
          {k for k in sources if sources[k] != old["sources"][k]} == set(route.CHANGED),
          "different reference system")
    files = [report, ROOT / "docs/specs/staged-rows.md", Path(__file__), transfer.SOURCE]
    files += [Path(m.__file__) for m in (route, route.staged, paths, transfer)]
    inputs = dict(result["inputs"])
    inputs.update({p.relative_to(ROOT).as_posix(): digest(p) for p in files})
    return inputs, dict(label=label, **old), control


def accounting(old, control, rows, records, winner):
    """Hold the register total fixed and price the logic and layout terms separately."""
    tables = control["reference"]["tables"]
    area.verify_tables(tables)
    plain = records["b2-plain"]
    mapping = plain["synthesis"]
    check(all(control["synthesis"]["stats"][k] == mapping["stats"][k] for k in ("creator", "invocation")),
          "different synthesis commands")
    original = area.count_cells(dict(plain["checks"]["netgen"]["devices"][0]), rows["b2-plain"])
    reference = measure.tally(old, control, control["synthesis"], tables)
    trials = {}
    for label, data in records.items():
        check(data["synthesis"] == mapping, "different mapping on retry")
        counts = Counter(original)
        counts.update("sg13cmos5l_buf_"+str(edit["size"]) for edit in data["interconnect"]["edits"].values())
        counts["sg13cmos5l_antennanp"] += data["diodes"]-plain["diodes"]
        devices = dict(data["checks"]["netgen"]["devices"][0])
        check(counts == Counter(area.count_cells(devices, rows[label])), "unexplained layout edits")
        trials[label] = measure.tally(rows[label], data, mapping, tables)
    fields = ("registers_um2", "mapped_other_um2", "layout_growth_um2")
    delta = {k: round(trials[winner][k]-reference[k], 6) for k in fields}
    check(delta["registers_um2"] == 0 and
          abs(sum(delta.values())-trials[winner]["routed_lef_um2"]+reference["routed_lef_um2"]) <= 1e-6,
          "unreconciled area")
    return dict(reference=reference, trials=trials, change=delta, pdk_files=area.PDK_FILES)


def campaign(records, production, old, control):
    check(set(records) == {"b2-"+name for name in PLANS} and
          all(d["variant"] == route.KEY and k == "b2-"+d["plan"] for k, d in records.items()),
          "missing or renamed B2 attempt")
    verify_starting_point(records)
    ref = records["b2-plain"]["control"]
    check(ref["paths"]["q"] == control["feedback"]["q"], "changed baseline flip-flops")
    comparison = dict(paths=paths.assess(ref["paths"], old), transfer=transfer.assess(ref["transfer"], control))
    plain = records["b2-plain"]["interconnect"]
    rows, selected = {}, {}
    for label, data in records.items():
        row = physical.assess(data, variant=route)
        row.update(dense.breakdown(json.loads(data["metrics"])))
        row["router"] = measure.iterations(data["router"], row)
        row["standalone_sta"] = timing.assess(data, row, require_men_pin=False)
        check(row["id"] == 0xb2 and row["ff"] == len(route.inventory(route.KEY)["paired"]) and
              row["native_connectivity_sha256"] == plain["before"] and
              data["interconnect"]["long_nets"] == plain["long_nets"], "different B2 state or native layout")
        wires = data["read_wire_pf"]
        check(set(wires) == {str(i) for i in range(32)} and
              all(math.isfinite(v) and v > 0 for v in wires.values()), "incomplete read-wire measurements")
        check("proof" in data, "missing B2 proof")
        logic = proof.assess(data, production, variant=route)
        row["feedback"] = transfer.check_feedback(data["feedback"], data, control)
        row["paths"] = paths.assess(data["paths"], row)
        row["transfer"] = transfer.assess(data["transfer"], data)
        if row["quality"]["status"] == "PASS_MEASURED_CHECKS":
            check(not selected, "ambiguous B2 selection")
            row["logic"] = logic
            selected[route.KEY] = label
        else:
            row["diagnostic"] = logic
        rows[label] = row
    check(selected, "no B2 electrical closure")
    return rows, selected, comparison


def replay_audit(folder):
    production = verify()
    inputs, old, control = baseline(production)
    records = {p.name[:-8]: unpack(p) for p in sorted(Path(folder).glob("*.json.gz"))}
    rows, selected, comparison = campaign(records, production, old, control)
    label = selected[route.KEY]
    delta = dense.compare(old, rows[label])
    check(delta["change"]["ff"] == 0, "changed live bits")
    delta["change_from_plain"] = {k: round(rows[label][k]-rows["b2-plain"][k], 4)
                                   for k in (*dense.FIELDS, "added_buffers", "antenna_diodes")}
    detail = accounting(old, control, rows, records, label)
    check(production == verify(), "production drift")
    return dict(schema="staged-route-v1", status="PASS_STAGED_ROUTE", production=production, inputs=inputs,
                pdk=route.dense.flow.PDK_BASE, librelane=route.dense.flow.LIBRELANE_IMAGE,
                workbench=route.dense.BENCH, routes=rows, selected=selected, comparison={route.KEY: delta},
                accounting=detail, control=comparison)


def collect(destination, attempts, verification, reference, reference_proof):
    check(len(attempts) == len(PLANS) and {k for k, _ in attempts} == PLANS, "supply each B2 trial once")
    production = verify()
    inputs, old, _ = baseline(production)
    ref, ref_net, design = route.b1.design(reference)
    check(old["sources"] == design["sources"] and old["files"]["nl_v"] == design["files"]["nl_v"],
          "wrong B1 gate control")
    out = fresh_output(destination)
    for plan, parent in attempts:
        folder = route.dense.literal(Path(parent) / route.KEY)
        data = physical.collect(folder, plan, variant=route)
        data["router"] = measure.router(folder)
        data["synthesis"] = area.mapped(folder, route)
        if plan == "plain":
            data["control"] = dict(paths=paths.collect(ref, old),
                                   transfer=transfer.run(ref_net, reference_proof / "cells.v", route.b1.KEY))
        data["timing"] = timing.collect(folder, data)
        final = folder / "src/runs/routed/final"
        text = (final / FINAL["spef"]).read_bytes()
        check(sha(text) == data["files"]["spef"], "different nominal extraction")
        data["read_wire_pf"] = read_wires(text.decode())
        row = physical.assess(data, variant=route)
        passed = row["quality"]["status"] == "PASS_MEASURED_CHECKS"
        name = "proof-b2" if passed else "diagnose-b2-"+plan
        data["proof"] = proof.collect(folder, verification / name, variant=route)
        cells, net = verification / name / "cells.v", final / FINAL["nl_v"]
        data["paths"] = paths.collect(folder, row)
        data["transfer"] = transfer.run(net, cells, route.KEY)
        data["feedback"] = feedback.observe(net, cells)
        save(out / ("b2-"+plan+".json.gz"), data)
    result = replay_audit(out)
    check(result["production"] == production and result["inputs"] == inputs, "B2 inputs changed during capture")
    (out / "result.json").write_bytes(json_bytes(result))
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path)
    mode.add_argument("--check", type=Path, default=E133)
    cli.add_argument("--attempt", nargs=2, action="append", metavar=("PLAN", "PARENT"))
    cli.add_argument("--verification", type=Path, default=ROOT / "build/staged")
    cli.add_argument("--reference", type=Path, default=ROOT / "build/routed_pareto/rows-a/b1")
    cli.add_argument("--reference-proof", type=Path, default=ROOT / "build/rows/proof-b1")
    args = cli.parse_args()
    if bool(args.out) != bool(args.attempt):
        cli.error("--out and --attempt must be supplied together for capture")
    directory = collect(args.out, args.attempt, args.verification, args.reference,
                        args.reference_proof) if args.out else args.check
    result = replay_audit(directory)
    check(json_bytes(result) == (directory / "result.json").read_bytes(), "E0133 drift")
    print(result["status"], result["selected"])
    print(result["comparison"][route.KEY])
