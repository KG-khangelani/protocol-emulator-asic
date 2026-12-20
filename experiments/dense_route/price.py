# SPDX-License-Identifier: Apache-2.0
"""Capture A1 and A2 or reconstruct the route comparison offline."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re

from experiments.four_op.lockstep import MACRO
from experiments.four_op import price as reference
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.routed_pareto import audit_routes, closures
from experiments.routed_pareto.audit_routes import E92, REFERENCE, sha
from experiments.routed_pareto.quality import metric
from experiments.routed_pareto.route_records import save, unpack
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import physical, proof, route

E119 = ROOT / "evidence/E0119-dense-route"
EXPECTED = {(kind, "plain") for kind in route.rtl.IDS} | set(route.REPAIRS)
FIELDS = ("ff", "standard_cells", "cells_um2", "sequential_um2", "wire_um", "macro_um2", "die_um2")


def libraries():
    """The fast SRAM model uses -55 C even though the flow names the corner m40C."""
    io = {"fast_1p32V_m40C": "fast_1p32V_3p6V_m40C", "slow_1p08V_125C": "slow_1p08V_3p0V_125C",
          "typ_1p20V_25C": "typ_1p2V_3p3V_25C"}
    base = route.flow.PDK_BASE + "/ihp-sg13cmos5l/libs.ref/sg13cmos5l_"
    return {"nom_"+k: [base+f"stdcell/lib/sg13cmos5l_stdcell_{k}.lib",
                       base+f"io/lib/sg13cmos5l_io_{v}.lib",
                       base+f"sram/lib/{MACRO}_{k.replace('m40C', 'm55C')}.lib"] for k, v in io.items()}


def read_libraries(folder):
    sta = closures.stage(folder / "src/runs/routed", "openroad-stapostpnr")
    return {k: re.findall(r"corner at '([^']+\.lib)'", (sta / k / "sta.log").read_text(encoding="utf-8"))
            for k in audit_routes.CORNERS}


def breakdown(raw):
    """Keep filler separate. The flow prints each class to about six significant figures."""
    prefix = "design__instance__area__class:"
    fields = {k[len(prefix):]: metric(raw, k, count=False) for k in raw if k.startswith(prefix)
              and k[len(prefix):] not in ("macro", "fill_cell")}
    check(all(v >= 0 for v in fields.values()) and
          abs(sum(fields.values())-metric(raw, "design__instance__area__stdcell", count=False)) <= 0.25,
          "inconsistent area classes")
    return dict(area_by_class_um2=fields, sequential_um2=fields["sequential_cell"],
                standard_cells=metric(raw, "design__instance__count__stdcell"))


def provenance(production):
    """Reconstruct the submitted full engine and E0096's closed seven-class comparison."""
    base = audit_routes.replay_audit(E92)
    older = closures.replay_audit(closures.E96)
    check(older["production"] == production and base["production_profile"] == production["profile_sha256"]
          and older["status"] == "PASS_REPAIRED_ROUTES", "incompatible production reference")
    for prior, path in ((base, E92), (older, closures.E96)):
        check(prior["librelane"] == route.flow.LIBRELANE_IMAGE and prior["pdk"] == route.flow.PDK_BASE and
              json_bytes(prior) == (path / "result.json").read_bytes(), "unmatched baseline "+path.name)
    selected = older["selected"][route.rtl.KEY]
    controls = {"full": (base["routes"][REFERENCE], audit_routes.submitted(), REFERENCE),
                "seven": (older["routes"][selected], unpack(closures.E96 / (selected+".json.gz")), selected)}
    for kind, (row, data, label) in controls.items():
        check(sha(data["metrics"].encode()) == row["metrics_sha256"] and
              row["quality"]["status"] == "PASS_MEASURED_CHECKS", "unconfirmed reference")
        row.update(breakdown(json.loads(data["metrics"])), label=label)
    inputs = dict(older["inputs"])
    paths = [ROOT / "docs/specs/dense-store.md", ROOT / "docs/specs/held-route.md",
             route.rtl.HERE / "rtl.py", route.rtl.HERE / "store.v", closures.E96 / "result.json",
             E92 / "original.json.gz", ROOT / "experiments/held_route/lockstep.py",
             ROOT / "experiments/held_route/physical.py"]
    paths += [ROOT / "experiments/four_op" / (k+".py") for k in ("qualify", "price", "lockstep")]
    paths += [Path(__file__).with_name(k+".py") for k in ("route", "interconnect", "reports", "physical",
                                                          "influence", "proof", "price")]
    inputs.update({p.relative_to(ROOT).as_posix(): digest(p) for p in paths})
    check(all(digest(ROOT / k) == v for k, v in inputs.items()), "changed provenance")
    return inputs, {kind: row for kind, (row, _, _) in controls.items()}


def compare(old, new):
    check(all(old[k] == new[k] for k in ("die_um2", "macro_um2")) and
          old["files"]["sdc"] == new["files"]["sdc"], "unmatched measurement")
    original = {k: old[k] for k in FIELDS}
    delta = {k: round(new[k]-old[k], 4) for k in FIELDS}
    percent = {k: round(100*v/old[k], 5) for k, v in delta.items()}
    percent["cells_plus_macro"] = round(100*delta["cells_um2"]/(old["cells_um2"]+old["macro_um2"]), 5)
    slacks = {corner: {k: round(new["quality"]["corners"][corner][k]-prior[k], 6)
                       for k in ("setup_ns", "hold_ns")} for corner, prior in old["quality"]["corners"].items()}
    return dict(reference=old["label"], original=original, original_by_class_um2=old["area_by_class_um2"],
                netlist=old["files"]["nl_v"], change=delta, percent=percent, slack_change_ns=slacks)


def campaign(records, production):
    check(set(records) == {k+"-"+p for k, p in EXPECTED} and
          all(label == data["variant"]+"-"+data["plan"] for label, data in records.items()),
          "missing or renamed dense attempt")
    reference.verify_starting_point(records)
    bare = records["seven-plain"]["read_wire_pf"]
    check({int(i) for i, cap in bare.items() if cap > 0.035} == set(route.READ),
          "different original heavy read wires")
    rows, winners = {}, {}
    for label, data in records.items():
        kind = data["variant"]
        check(data.get("libraries") == libraries(), "changed timing libraries")
        row = physical.assess(data)
        row.update(breakdown(json.loads(data["metrics"])))
        wires = data["read_wire_pf"]
        check(set(wires) == {str(i) for i in range(32)} and
              all(math.isfinite(v) and v > 0 for v in wires.values()), "invalid read-wire measurements")
        if kind == "seven" and data["plan"] == "read":
            expected = {fr"store.memory_data\[{bit}\]" for bit in route.READ}
            check({v["source"] for v in data["interconnect"]["edits"].values()} == expected and
                  all(wires[str(bit)] < bare[str(bit)] for bit in route.READ), "wrong read branches")
        check(row["ff"] == len(proof.inventory(kind)["paired"]), "different state count")
        check("proof" in data, "missing dense proof")
        result = proof.assess(data, production)
        if row["quality"]["status"] == "PASS_MEASURED_CHECKS":
            check(kind not in winners, "ambiguous physical closure")
            row["logic"] = result
            winners[kind] = label
        else:
            row["diagnostic"] = result
        rows[label] = row
    check(winners.keys() == route.rtl.IDS.keys(), "missing closed layout")
    for row in rows.values():
        original = rows[row["variant"]+"-plain"]
        check(original["native_connectivity_sha256"] == row["native_connectivity_sha256"] and
              original["long_branches"] == row["long_branches"], "changed pre-repair connectivity")
    full, seven = (rows[winners[k]]["sources"] for k in ("full", "seven"))
    check({k for k in full if full[k] != seven[k]} == {"m1_engine.v", "project.v"}, "unmatched dense store")
    return rows, winners


def replay_audit(folder):
    production = verify()
    inputs, prior = provenance(production)
    records = {p.name[:-8]: unpack(p) for p in sorted(Path(folder).glob("*.json.gz"))}
    routes, selected = campaign(records, production)
    comparison = {kind: compare(prior[kind], routes[label]) for kind, label in selected.items()}
    for kind, label in selected.items():
        initial = routes[kind+"-plain"]
        comparison[kind]["change_from_plain"] = {
            k: round(routes[label][k]-initial[k], 4) for k in (*FIELDS, "added_buffers", "antenna_diodes")}
    check(production == verify(), "production drift")
    return dict(schema="dense-routes-v1", status="PASS_DENSE_ROUTES", production=production, inputs=inputs,
                pdk=route.flow.PDK_BASE, librelane=route.flow.LIBRELANE_IMAGE, workbench=route.BENCH,
                routes=routes, selected=selected, comparison=comparison)


def collect(destination, attempts, verification):
    check(len(attempts) == len(EXPECTED) and {(k, p) for k, p, _ in attempts} == EXPECTED,
          "supply all completed attempts exactly once")
    production = verify()
    inputs, _ = provenance(production)
    out = fresh_output(destination)
    for kind, plan, parent in attempts:
        folder = route.literal(Path(parent) / kind)
        record = physical.collect(folder, plan)
        record["libraries"] = read_libraries(folder)
        path = folder / "src/runs/routed/final" / audit_routes.FINAL["spef"]
        text = path.read_bytes()
        check(sha(text) == record["files"]["spef"], "different nominal extraction")
        record["read_wire_pf"] = audit_routes.read_wires(text.decode())
        row = physical.assess(record)
        directory = "proof-"+kind if row["quality"]["status"] == "PASS_MEASURED_CHECKS" else "diagnose-"+kind+"-"+plan
        record["proof"] = proof.collect(folder, verification / directory)
        save(out / (kind+"-"+plan+".json.gz"), record)
    result = replay_audit(out)
    check(result["production"] == production and result["inputs"] == inputs, "inputs changed during collection")
    (out / "result.json").write_bytes(json_bytes(result))
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path)
    mode.add_argument("--check", type=Path, default=E119)
    cli.add_argument("--attempt", nargs=3, action="append", metavar=("KIND", "PLAN", "PARENT"))
    cli.add_argument("--verification", type=Path, default=ROOT / "build/dense")
    args = cli.parse_args()
    if bool(args.out) != bool(args.attempt):
        cli.error("--out and --attempt must be supplied together for capture")
    directory = collect(args.out, args.attempt, args.verification) if args.out else args.check
    result = replay_audit(directory)
    check(json_bytes(result) == (directory / "result.json").read_bytes(), "E0119 drift")
    print(result["status"], result["selected"])
    for key, value in result["comparison"].items():
        print(key, value["change"], value["percent"])
