# SPDX-License-Identifier: Apache-2.0
"""Reconstruct the physical price of A3, compared with A2 under the G47 flow."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re

from experiments.choice_formal import run as formal
from experiments.dense_route import physical, price as dense, proof
from experiments.four_op.price import verify_starting_point
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import CORNERS, FINAL, load, read_wires, sha
from experiments.routed_pareto.route_records import save, unpack
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import area, endpoint, relief, route, timing

E122 = ROOT / "evidence/E0122-choice-route"
PLANS = {"plain"} | {plan for kind, plan in route.REPAIRS if kind == route.KEY}


def reference(production):
    """Require the measured A2, the exact A3 formal projection and the same closed flow."""
    prior = dense.replay_audit(dense.E119)
    old = dense.E119 / "result.json"
    check(json_bytes(prior) == old.read_bytes() and prior["status"] == "PASS_DENSE_ROUTES" and
          prior["production"] == production and prior["pdk"] == route.flow.PDK_BASE and
          prior["librelane"] == route.flow.LIBRELANE_IMAGE and prior["workbench"] == route.BENCH,
          "incompatible physical baseline")
    selected = prior["selected"]["seven"]
    a2 = prior["routes"][selected]
    proof_record = formal.replay_audit()
    frame = proof_record["inputs"]
    source = route.identities(route.KEY)
    digital = formal.EVIDENCE.with_name("result.json")
    simulation = load(digital)
    check(simulation["status"] == "PASS_TIMED_CHOICE_RTL" and simulation["production"] == production and
          simulation["digital"]["build"]["sources"] == source and
          simulation["foundation"]["sha256"] == digest(formal.EVIDENCE), "unmatched public RTL test")
    check(a2["id"] == 0xa2 and route.rtl.IDS[route.KEY] == 0xa3 and
          proof_record["status"] == formal.STATUS and frame["profile_sha256"] == production["profile_sha256"]
          and frame["model_sha256"] == production["model_sha256"] and frame["a2_sha256"] == a2["sources"]
          and frame["a3_sha256"] == source and set(source) == set(a2["sources"]) and
          {k for k in source if source[k] != a2["sources"][k]} == {"project.v", "m1_engine.v"},
          "wrong paired engines or unchanged peripherals")
    files = [old, formal.EVIDENCE, digital, Path(formal.__file__), Path(route.a3.__file__), E122 / "development.json",
             ROOT / "docs/specs/timed-choice.md", ROOT / "test/test_choice_route.py"]
    files += [Path(__file__).with_name(name+".py") for name in
              ("area", "route", "proof", "price", "relief", "endpoint", "timing")]
    files += sorted(dense.E119.glob("*.json.gz"))
    inputs = {**prior["inputs"], **{f.relative_to(ROOT).as_posix(): digest(f) for f in files}}
    check(all(digest(ROOT / name) == code for name, code in inputs.items()), "changed physical input")
    labels = {"seven-plain", selected}
    full = prior["selected"]["full"]
    context = dict(prior["routes"][full], label=full)
    return inputs, selected, {k: prior["routes"][k] for k in sorted(labels)}, context


def launcher(folder, plan, log_sha256):
    """Reconstruct the precise launcher and omit the absolute host path from the archive."""
    local = folder.relative_to(ROOT).as_posix()
    runner = folder / "_run_librelane.py"
    control = "flow_cls = Flow.factory.get('SramPortsClassic')"
    if plan != "plain":
        control = "import pin_repair\nflow_cls = Flow.factory.get('IsolatedPins')"
    script = f"""import sys
from pathlib import Path
vdir = Path("/workspace/{local}")
sys.path.insert(0, str(vdir))
import librelane_plugin_sram
from librelane.flows import Flow
{control}
flow = flow_cls(
    str(vdir / 'src/config_routed.json'),
    pdk_root='{route.flow.PDK_BASE}',
    pdk='ihp-sg13cmos5l',
    scl='sg13cmos5l_stdcell',
)
flow.start(tag='routed', overwrite=True)
"""
    command = [k.replace(f"src={folder},", "src=<stage>,") for k in route.command(folder, runner)]
    check(re.fullmatch("[0-9a-f]{64}", log_sha256) and re.fullmatch("choice-[A-Za-z0-9_-]+", folder.parent.name),
          "invalid route receipt")
    return dict(command=command, stage=folder.parent.name, returncode=0, log_sha256=log_sha256,
                runner_sha256=sha(script.encode()))


def measured(folder, plan, verification):
    record = physical.collect(folder, plan, variant=route)
    launcher_data = launcher(folder, plan, digest(folder / "librelane_stdout.log"))
    runner = folder / "_run_librelane.py"
    actual = load(folder / "route.json")
    check(actual == dict(command=route.command(folder, runner), returncode=0,
                         log_sha256=launcher_data["log_sha256"], runner_sha256=digest(runner),
                         sources=record["sources"]) and digest(runner) == launcher_data["runner_sha256"],
          "incomplete or different launcher")
    record["launcher"] = launcher_data
    wires = (folder / "src/runs/routed/final" / FINAL["spef"]).read_bytes()
    check(sha(wires) == record["files"]["spef"], "wrong SPEF")
    record["read_wire_pf"] = read_wires(wires.decode())
    stage = verification / ("proof-"+plan)
    record["proof"] = proof.collect(folder, stage, variant=route)
    record["endpoint"] = {str(i): endpoint.collect(stage, i) for i in endpoint.CASES}
    record["timing"] = timing.collect(folder, record)
    if plan == "plain":
        record["survey"] = relief.collect(folder)
    return record


def positive(row):
    return all(corner[side] > 0 for corner in row["quality"]["corners"].values()
               for side in ("setup_ns", "hold_ns"))


def campaign(records, production):
    check(set(records) == {"a3-"+p for p in PLANS} and all(
        k == "a3-"+d["plan"] and d["variant"] == route.KEY for k, d in records.items()),
        "missing or renamed A3 attempt")
    verify_starting_point(records)
    plain = records["a3-plain"]
    rows, selected, stages = {}, [], set()
    for label, data in records.items():
        plan = data["plan"]
        receipt = data["launcher"]
        folder = route.flow.ROUTED_WORK_ROOT / receipt["stage"] / route.KEY
        check(receipt["stage"] not in stages and
              receipt == launcher(folder, plan, receipt["log_sha256"]), "wrong physical execution")
        stages.add(receipt["stage"])
        row = physical.assess(data, variant=route)
        row.update(dense.breakdown(json.loads(data["metrics"])))
        check(row["ff"] == len(route.inventory(route.KEY)["paired"]) and
              all(data["interconnect"][k] == plain["interconnect"][k] for k in ("before", "long_nets")),
              "wrong register count or changed checkpoint")
        wires = data["read_wire_pf"]
        check(set(wires) == {str(i) for i in range(32)} and
              all(math.isfinite(v) and v > 0 for v in wires.values()), "wrong read-wire measurements")
        row["max_read_wire_pf"] = max(wires.values())
        row["standalone"] = timing.assess(data, row)
        logic = proof.assess(data, production, variant=route)
        check(set(data["endpoint"]) == {str(i) for i in endpoint.CASES}, "missing endpoint probe")
        launch = 24 if plan == "plain" else 27
        check(row["critical_memory_pins"][CORNERS[1]]["setup"] == [f"A_DOUT[{launch}]"] and
              row["standalone"]["slow_setup_endpoint"] == "store.read_present"
              and logic["influence"]["read_xor"]["A_DOUT"] == 1 << launch,
              "changed slow setup endpoints")
        logic["fetch_valid"] = {str(i): endpoint.assess(data["endpoint"][str(i)], i)
                                for i in endpoint.CASES}
        if row["quality"]["status"] == "PASS_MEASURED_CHECKS":
            check(positive(row), "A3 timing margin exhausted")
            row["logic"] = logic
            selected.append(label)
        else:
            row["diagnostic"] = logic
        rows[label] = row
    check(len(selected) == 1, "need one passing A3 route")
    return rows, selected[0]


def reconstruct(folder):
    production = verify()
    inputs, old, prior, full = reference(production)
    records = {p.name[:-8]: unpack(p) for p in sorted(Path(folder).glob("*.json.gz"))}
    measurements = records.pop("area")
    rows, selected = campaign(records, production)
    check(positive(prior[old]), "A2 timing margin exhausted")
    baseline = {k: unpack(dense.E119 / (k+".json.gz")) for k in prior}
    geometry = area.analyze(measurements, {**baseline, **records}, {**prior, **rows})
    check(set(measurements["a2_timing"]) == set(prior), "missing paired STA")
    old_sta = {k: timing.assess(dict(d, timing=measurements["a2_timing"][k]), prior[k])
               for k, d in baseline.items()}
    survey = relief.analyze(records["a3-plain"], records["a3-relief"])
    comparison = {"full_dense": dict(dense.compare(full, rows[selected]), candidate=selected)}
    for name, before, after in (("selected", old, selected), ("plain", "seven-plain", "a3-plain")):
        change = dense.compare(dict(prior[before], label=before), rows[after])
        costs = geometry["routed"]
        change.update(candidate=after,
                      routed_lef_change_um2=round(costs[after]["lef_um2"]-costs[before]["lef_um2"], 6),
                      growth_change_um2=round(costs[after]["growth_um2"]-costs[before]["growth_um2"], 6))
        comparison[name] = change
    check(production == verify(), "production drift")
    return dict(schema="choice-route-v1", status="PASS_CHOICE_ROUTE", production=production, inputs=inputs,
                pdk=route.flow.PDK_BASE, librelane=route.flow.LIBRELANE_IMAGE, workbench=route.BENCH,
                routes=rows, selected=selected, comparison=comparison, geometry=geometry, survey=survey,
                a2_standalone=old_sta, area_capture_sha256=sha(json_bytes(measurements)))


def replay_audit(folder=E122):
    folder = Path(folder)
    result = reconstruct(folder)
    check(json_bytes(result) == (folder / "result.json").read_bytes(), "E0122 drift")
    return result


def collect(destination, attempts, verification, a2, a2_closed):
    check(len(attempts) == len(PLANS) and {p for p, _ in attempts} == PLANS, "supply every attempt once")
    production = verify()
    inputs, selected, prior, _ = reference(production)
    out = fresh_output(destination)
    stages = []
    for plan, parent in attempts:
        folder = route.literal(Path(parent) / route.KEY)
        data = measured(folder, plan, verification)
        save(out / ("a3-"+plan+".json.gz"), data)
        stages.append(folder)
    measurements = area.capture(a2, stages, prior["seven-plain"], variant=route)
    measurements["a2_timing"] = {
        key: timing.collect(route.literal(folder), unpack(dense.E119 / (key+".json.gz")))
        for key, folder in {"seven-plain": a2, selected: a2_closed}.items()}
    save(out / "area.json.gz", measurements)
    result = reconstruct(out)
    check(result["production"] == production and result["inputs"] == inputs, "changed capture inputs")
    (out / "result.json").write_bytes(json_bytes(result))
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path)
    mode.add_argument("--check", type=Path, default=E122)
    cli.add_argument("--attempt", nargs=2, action="append", metavar=("PLAN", "PARENT"))
    cli.add_argument("--verification", type=Path, default=ROOT / "build/choice_route")
    cli.add_argument("--a2-plain", type=Path, default=route.flow.ROUTED_WORK_ROOT / "dense-seven-a/seven")
    cli.add_argument("--a2-closed", type=Path, default=route.flow.ROUTED_WORK_ROOT / "dense-seven-b/seven")
    args = cli.parse_args()
    if bool(args.out) != bool(args.attempt):
        cli.error("--out and --attempt are required together for capture")
    path = (collect(args.out, args.attempt, args.verification, args.a2_plain, args.a2_closed)
            if args.out else args.check)
    record = replay_audit(path)
    print(record["status"], record["selected"], record["comparison"]["selected"]["change"])
