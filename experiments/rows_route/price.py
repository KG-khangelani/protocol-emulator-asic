# SPDX-License-Identifier: Apache-2.0
"""Capture B1 and compare it with the selected E0119 seven-class layout."""
from __future__ import annotations

import argparse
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
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import feedback, measure, route

E126 = ROOT / "evidence/E0126-rows-route"
PLANS = {"plain"} | {name for kind, name in route.REPAIRS if kind == route.KEY}


def baseline(production):
    """Require a reproducible, electrically closed A2 layout with the identical loader."""
    prior = dense.replay_audit(dense.E119)
    report = dense.E119 / "result.json"
    check(json_bytes(prior) == report.read_bytes() and prior["status"] == "PASS_DENSE_ROUTES" and
          prior["production"] == production, "unconfirmed A2 control")
    label = prior["selected"]["seven"]
    old = prior["routes"][label]
    sources = route.identities(route.KEY)
    check(old["quality"]["status"] == "PASS_MEASURED_CHECKS" and old["id"] == 0xa2 and old["ff"] == 219 and
          set(sources) == set(old["sources"]) and
          {k for k in sources if sources[k] != old["sources"][k]} == {"project.v", "m1_engine.v"},
          "different reference system")
    files = [report, ROOT / "docs/specs/timed-rows.md", route.rows.ENGINE, feedback.SOURCE, Path(__file__)]
    files += [Path(m.__file__) for m in (route.rows, route, measure, feedback, area, timing)]
    inputs = dict(prior["inputs"])
    inputs.update({p.relative_to(ROOT).as_posix(): digest(p) for p in files})
    return inputs, dict(label=label, **old)


def campaign(records, production):
    check(set(records) == {route.KEY+"-"+name for name in PLANS} and
          all(d["variant"] == route.KEY and k == route.KEY+"-"+d["plan"] for k, d in records.items()),
          "missing or renamed B1 attempt")
    verify_starting_point(records)
    expected = route.inventory(route.KEY)
    rows, selected = {}, {}
    plain = records[route.KEY+"-plain"]["interconnect"]
    for label, data in records.items():
        row = physical.assess(data, variant=route)
        row.update(dense.breakdown(json.loads(data["metrics"])))
        row["router"] = measure.iterations(data["router"], row)
        row["standalone_sta"] = timing.assess(data, row, require_men_pin=False)
        check(row["id"] == 0xb1 and row["ff"] == len(expected["paired"]) and
              row["native_connectivity_sha256"] == plain["before"] and
              data["interconnect"]["long_nets"] == plain["long_nets"], "different B1 state or native layout")
        wires = data["read_wire_pf"]
        check(set(wires) == {str(i) for i in range(32)} and
              all(math.isfinite(v) and v > 0 for v in wires.values()), "incomplete read-wire measurements")
        check("proof" in data, "missing B1 proof")
        logic = proof.assess(data, production, variant=route)
        if row["quality"]["status"] == "PASS_MEASURED_CHECKS":
            check(not selected, "ambiguous B1 selection")
            row["logic"] = logic
            row["feedback"] = feedback.assess(data, row)
            selected[route.KEY] = label
        else:
            row["diagnostic"] = logic
        rows[label] = row
    check(selected, "no B1 electrical closure")
    return rows, selected


def replay_audit(folder):
    production = verify()
    inputs, old = baseline(production)
    records = {p.name[:-8]: unpack(p) for p in sorted(Path(folder).glob("*.json.gz"))}
    rows, selected = campaign(records, production)
    winner, original = rows[selected[route.KEY]], rows[route.KEY+"-plain"]
    accounting = measure.analyze(old, rows, records, selected[route.KEY])
    delta = dense.compare(old, winner)
    check(delta["change"]["ff"] == -62, "unexpected difference in live bits")
    delta["change_from_plain"] = {k: round(winner[k]-original[k], 4)
                                   for k in (*dense.FIELDS, "added_buffers", "antenna_diodes")}
    check(production == verify(), "production drift")
    return dict(schema="rows-route-v1", status="PASS_ROWS_ROUTE", production=production, inputs=inputs,
                pdk=route.dense.flow.PDK_BASE, librelane=route.dense.flow.LIBRELANE_IMAGE,
                workbench=route.dense.BENCH, routes=rows, selected=selected, comparison={route.KEY: delta},
                accounting=accounting)


def collect(destination, attempts, verification, reference):
    check(len(attempts) == len(PLANS) and {k for k, _ in attempts} == PLANS, "supply each B1 trial once")
    production = verify()
    inputs, old = baseline(production)
    out = fresh_output(destination)
    for plan, parent in attempts:
        folder = route.dense.literal(Path(parent) / route.KEY)
        data = physical.collect(folder, plan, variant=route)
        data["router"] = measure.router(folder)
        data["synthesis"] = area.mapped(folder, route)
        if plan == "plain":
            data["reference"] = measure.reference(reference, old)
        data["timing"] = timing.collect(folder, data)
        text = (folder / "src/runs/routed/final" / FINAL["spef"]).read_bytes()
        check(sha(text) == data["files"]["spef"], "different nominal extraction")
        data["read_wire_pf"] = read_wires(text.decode())
        row = physical.assess(data, variant=route)
        passed = row["quality"]["status"] == "PASS_MEASURED_CHECKS"
        name = "proof-"+route.KEY if passed else "diagnose-"+route.KEY+"-"+plan
        data["proof"] = proof.collect(folder, verification / name, variant=route)
        if passed:
            data["feedback"] = feedback.collect(folder, verification / name / "cells.v")
        save(out / (route.KEY+"-"+plan+".json.gz"), data)
    result = replay_audit(out)
    check(result["production"] == production and result["inputs"] == inputs, "B1 inputs changed during capture")
    (out / "result.json").write_bytes(json_bytes(result))
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path)
    mode.add_argument("--check", type=Path, default=E126)
    cli.add_argument("--attempt", nargs=2, action="append", metavar=("PLAN", "PARENT"))
    cli.add_argument("--verification", type=Path, default=ROOT / "build/rows")
    cli.add_argument("--reference", type=Path, default=ROOT / "build/routed_pareto/dense-seven-b/seven")
    args = cli.parse_args()
    if bool(args.out) != bool(args.attempt):
        cli.error("--out and --attempt must be supplied together for capture")
    directory = collect(args.out, args.attempt, args.verification, args.reference) if args.out else args.check
    result = replay_audit(directory)
    check(json_bytes(result) == (directory / "result.json").read_bytes(), "E0126 drift")
    print(result["status"], result["selected"])
    print(result["comparison"][route.KEY])
