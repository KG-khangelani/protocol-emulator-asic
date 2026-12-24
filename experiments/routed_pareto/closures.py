# SPDX-License-Identifier: Apache-2.0
"""Collect E0096 from completed routes or recheck the compact record offline."""
from __future__ import annotations

import argparse
from pathlib import Path
import re

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import run_routed_pareto as flow
from .audit_routes import E72, E91, E92, FINAL, TOP, capture as capture_original, load, require, sha
from .check_closed import E95, MODES, jobs
from .close import EXTENDED, PLANS, SEVEN, plugin, script
from .route_records import assess_route, capture, save, unpack, verify_equivalence

E96 = ROOT / "evidence/E0096-repaired-routes"
DEFAULT = {
    "seven": ("rebalance-seven-b", 1),
    "seven-pair": ("rebalance-seven-c", 2),
    "seven-triple": ("rebalance-seven-d", 3),
    "extended": ("rebalance-extended-b", 21),
}
LABELS = {SEVEN: ("seven", "min7"), EXTENDED: ("extended", "council")}
NATIVE_PINS = [f"A_ADDR[{i}]" for i in range(7)] + ["A_WEN", "A_DIN[15]"]
# Canonical connectivity-audit.json from the two E0075 runs. Each binds
# the exact global-routing ODB and the ODB after the original nine buffers.
NATIVE_REPORT_SHA256 = {
    SEVEN: "16d3f3f310e85cc5c1c68b6a3ff07eb69671e0850469d63cf618c2c43aab9382",
    EXTENDED: "f080878d9c301b86f73d1fdfab4568be00b5fe344e7b800105df85959d581b27",
}


def settings(key):
    """Inspect actual resolved values in addition to the staged configuration."""
    return dict(PDK_ROOT=flow.PDK_BASE, PDK="ihp-sg13cmos5l", STD_CELL_LIBRARY="sg13cmos5l_stdcell",
                DIE_AREA=[0, 0, 1724.16, 710.64], RT_MAX_LAYER="Metal4", CLOCK_PERIOD=20,
                CLOCK_PORT="clk", MAX_FANOUT_CONSTRAINT=8, MAX_TRANSITION_CONSTRAINT=None,
                MAX_CAPACITANCE_CONSTRAINT=None, RUN_LVS=True, RUN_KLAYOUT_DRC=True,
                RUN_KLAYOUT_XOR=False, RUN_MAGIC_DRC=False, RUN_LINTER=key == EXTENDED)


def provenance():
    production = verify()
    resident, baseline, rate = load(E91), load(E92 / "result.json"), load(E95)
    require(len(production["files_sha256"]) == 20 and
            production == resident["production"] == rate["production"] and
            production["profile_sha256"] == baseline["production_profile"], "production drift")
    require(resident["status"] == "PASS_RESIDENT_IO_DIGITAL" and
            rate["status"] == "PASS_LINE_RATE_DIGITAL" and
            resident["hardware"]["build"]["cell_sha256"] == rate["build"]["cells"],
            "inconsistent replay sources")
    require(baseline["librelane"] == flow.LIBRELANE_IMAGE and baseline["pdk"] == flow.PDK_BASE,
            "different physical flow")
    inputs = {}
    for prior in (resident, baseline, rate):
        for name, expected in prior["inputs"].items():
            path = (ROOT / name).resolve()
            require(path.is_relative_to(ROOT) and digest(path) == expected, f"changed input {name}")
            inputs[name] = expected
    for key in LABELS:
        record = unpack(E92 / f"{key}.json.gz")
        row = baseline["routes"][key]
        require(sha(json_bytes(record)) == row["capture_sha256"] and
                row["quality"]["status"] == "FAIL_MEASURED_CHECKS", "wrong E0092 baseline")
    extra = [E72, E91, E92 / "result.json", E95, ROOT / "docs/specs/route-repairs.md",
             ROOT / "experiments/formal_eqy/gen_formal_stdcells.py"]
    extra.extend(Path(__file__).with_name(name) for name in
                 ("close.py", "rebalance.tcl", "check_closed.py", "closures.py", "route_records.py"))
    inputs.update({p.resolve().relative_to(ROOT).as_posix(): digest(p) for p in extra})
    return inputs, production, resident, rate


def stage(run, suffix):
    matches = list(run.glob("*-" + suffix))
    require(len(matches) == 1, "ambiguous stage " + suffix)
    return matches[0]


def native_stage(run):
    global_route = stage(run, "openroad-globalrouting")
    original = stage(run, "project-buffersraminputs")
    native = load(original / "connectivity-audit.json")
    for step, name in ((global_route, "before"), (original, "after")):
        require(digest(step / f"{TOP}.odb") == native[name+"_odb_sha256"], "SRAM audit ODB mismatch")
    return global_route, original, native


def check_archives(directory):
    """Optional check against the original E0075 run directories."""
    for key, expected in NATIVE_REPORT_SHA256.items():
        folder = directory / key
        require(capture_original(folder) == unpack(E92 / f"{key}.json.gz"), "unknown archived route")
        _, _, native = native_stage(folder / "src/runs/routed")
        require(sha(json_bytes(native)) == expected, "unknown archived SRAM audit")


def read_physical(plan, parent, count):
    key = PLANS[plan][0]
    folder = flow.resolve_variant_dir(key, parent / key)
    engine = load(E72)["variants"][key]["m1_engine_sha256"]
    data = capture(folder, engine, script=script(plan), plugin=plugin())
    run = folder / "src/runs/routed"
    resolved = load(run / "resolved.json")
    data["resolved"] = {k: resolved[k] for k in settings(key)}
    data["expected_buffers"] = count
    global_route, original, native = native_stage(run)
    repair = stage(run, "experiment-pinbuffers")
    require(load(original / "state_out.json")["odb"] == load(repair / "state_in.json")["odb"],
            "repair did not consume the audited ODB")
    data["native"] = native
    data["steps"] = [int(p.name.split("-")[0]) for p in (global_route, original, repair)]
    # Global antenna repair can report zero, then detailed routing can
    # introduce a new antenna and push an eight-load source over its limit.
    logs = {"global": stage(run, "openroad-repairantennas") / "1-openroad-diodeinsertion/openroad-diodeinsertion.log",
            "detailed": stage(run, "openroad-detailedrouting") / "openroad-detailedrouting.log"}
    data["antennas"] = {
        name: [line for line in path.read_text(encoding="utf-8").splitlines()
               if line.startswith(("[INFO GRT-0012]", "[INFO GRT-0015]", "[INFO ANT-0001]", "[INFO ANT-0002]"))]
        for name, path in logs.items()}
    return data


def receipt(directory, name):
    """Read only the named command log. Never execute a recorded command."""
    record = load(directory / (name + ".json"))
    path = directory / (name + ".log")
    require(record["status"] == "PASS_COMMAND" and record["returncode"] == 0 and
            record["log_sha256"] == digest(path), "failed or stale replay log " + name)
    return record["command"], path.read_text(encoding="utf-8").splitlines()


def read_logic(key, directory, parent):
    """Keep the short solver and replay logs. Check the full observations here."""
    suffix, label = LABELS[key]
    proof, replay = directory / ("equiv-" + suffix), directory / ("closed-" + suffix)
    eq, gate = load(proof / "equivalence.json"), load(replay / "replay.json")
    require(digest(proof / "cells.v") == eq["model_sha256"] and
            digest(proof / "mutant.v") == eq["control"]["netlist_sha256"], "wrong proof artifacts")
    statuses, aliases = {}, {}
    for name in ("routed", "mutant"):
        statuses[name] = (proof / f"status_{name}.txt").read_text(encoding="utf-8")
        source = (proof / f"equiv_{name}.ys").read_text(encoding="utf-8")
        aliases[name] = [line for line in source.splitlines() if line.startswith("equiv_add ")]
    folder = flow.resolve_variant_dir(key, parent / key).relative_to(ROOT).as_posix()
    required = {label: "m1_engine.v", label+"_gates": "runs/routed/final/" + FINAL["nl_v"],
                "rate": "runs/routed/final/" + FINAL["nl_v"]}
    binaries = {}
    for name, source in required.items():
        args, _ = receipt(replay, "compile-" + name)
        require(args[0] == "iverilog" and sum(s.endswith(f"/{folder}/src/{source}") for s in args) == 1,
                "wrong compilation source " + name)
        binaries[name] = args[args.index("-o")+1]
    logs, observations = {}, {}
    for backend in (label, label+"_gates"):
        raw = bytes.fromhex((replay / f"{backend}-observation.hex").read_text(encoding="ascii"))
        observations[backend] = dict(size=len(raw), sha256=sha(raw))
        args, logs["record-"+backend] = receipt(replay, "record-"+backend)
        require(args[:2] == ["vvp", binaries[backend]] and args[-1].endswith(f"/{backend}-observation.hex"),
                "wrong SPI observation backend")
    for group, cases in jobs(key, load(E91), load(E95)).items():
        for name, case in cases.items():
            args, logs[name] = receipt(replay, name)
            binary = binaries["rate" if group == "rate" else label+"_gates"]
            mode = [f"+mode={MODES[case.get('feedback', 'none')]}"] if group == "rate" else []
            require(args[:2] == ["vvp", binary] and args[2].startswith("+vectors=") and
                    args[2].endswith("/" + name + ".hex") and args[3:] == mode, "wrong replay " + name)
    return dict(equivalence=eq, solver=statuses, aliases=aliases,
                replay=gate, observations=observations, logs=logs)


def verify_logic(key, data, resident, rate):
    eq, gate = data["equivalence"], data["replay"]
    summary = verify_equivalence(eq, data)
    for which, name in (("actual", "routed"), ("control", "mutant")):
        row = eq[which]
        aliases = data["aliases"][name]
        require(len(aliases) == len(set(aliases)) == row["alias_dffs_paired"] and
                aliases == data["aliases"]["routed"], "inconsistent DFF pairings")
        tally = row["equiv_cells_total"], row["equiv_cells_proven"], row["equiv_cells_unproven"]
        log = data["solver"][name]
        parsed = re.findall(r"Found (\d+) \$equiv cells in equiv:\s+"
                            r"Of those cells (\d+) are proven and (\d+) are unproven\.", log)
        require(parsed == [tuple(map(str, tally))] and row["name"] == name and
                row["expect_pass"] is (which == "actual"), "solver tally mismatch")
        marker = ("Equivalence successfully proven!" if which == "actual" else
                  f"ERROR: Found {tally[2]} unproven $equiv cells in 'equiv_status -assert'.")
        require(log.strip().endswith(marker), "missing solver conclusion")
    require("sg13cmos5l_inv_1 -> sg13cmos5l_buf_1" in eq["mutation"], "wrong mutation")
    label = LABELS[key][1]
    build = resident["hardware"]["build"]
    comparison = resident["hardware"]["comparison"][label]
    expected = {group: {k: r["edges"] for k, r in rows.items()}
                for group, rows in jobs(key, resident, rate).items()}
    reference = dict(status="PASS_REPAIRED_GATE_REPLAY", engine=data["engine"],
                     netlist=data["files"]["nl_v"], cell_sha256=build["cell_sha256"],
                     comparison=comparison, checked=expected, rate_result=digest(E95))
    require(build["variants"][label]["engine_sha256"] == data["engine"] and
            json_bytes(gate) == json_bytes(reference), "gate replay mismatch")
    require(comparison["cases"] == 331 and comparison["backends"] == [label, label+"_gates"],
            "incomplete SPI comparison")
    observation = dict(size=3*comparison["edges"], sha256=comparison["observations_sha256"])
    require(data["observations"] == {k: observation for k in comparison["backends"]},
            "changed SPI observations")
    markers = {"record-"+k: f"PIN_EDGES={comparison['edges']}" for k in comparison["backends"]}
    for group, cases in expected.items():
        prefix = "PIN_EDGES " if group == "rate" else "PIN_EDGES="
        markers.update({name: prefix + str(n) for name, n in cases.items()})
    require(set(data["logs"]) == set(markers) and all(
        [s for s in data["logs"][name] if s.startswith("PIN_EDGES")] == [marker]
        for name, marker in markers.items()), "incomplete gate replay logs")
    return dict(**summary, spi_comparison=comparison,
                gate_edges={group: sum(rows.values()) for group, rows in expected.items()})


def assess_physical(plan, data):
    key = PLANS[plan][0]
    engine = load(E72)["variants"][key]["m1_engine_sha256"]
    count = data["expected_buffers"]
    require(type(count) is int and count > 0 and (plan not in DEFAULT or count == DEFAULT[plan][1]),
            "wrong expected buffer count")
    require(json_bytes(data["resolved"]) == json_bytes(settings(key)), "changed resolved constraints")
    native, steps = data["native"], data["steps"]
    require(native["status"] == "PASS_NINE_NATIVE_BUFFERS_COLLAPSE_TO_ORIGINAL_CONNECTIVITY" and
            native["added_buffers"] == 9 and [c["pin"] for c in native["connections"]] == NATIVE_PINS
            and steps == list(range(steps[0], steps[0]+3)), "unverified SRAM buffer stage")
    for step in ("project-checksrampower", "openroad-irdropreport"):
        require(not any("[ERROR" in line for line in data["power"][step]), "unresolved rail fault")
    row = assess_route(data, key, engine, baseline=key, count=count, script=script(plan), plugin=plugin())
    reported = {line.split()[1].split("/")[0] for pins in row["pin_violations"].values()
                for line in pins if line.startswith("fanout ")}
    require(reported == set(data["fanout"]) and
            all(len(info["loads"]) == 9 for info in data["fanout"].values()) and
            sum(row["diodes_in_fanout"].values()) <= row["antenna_diodes"],
            "missing or inconsistent fanout components")
    counts = {}
    for stage, marker in (("global", "[INFO GRT-0012] Found "), ("detailed", "[INFO ANT-0002] Found ")):
        lines = data["antennas"][stage]
        require(any(line.startswith(marker) for line in lines), "missing antenna stage")
        counts[stage] = sum(int(n) for n in re.findall(r"Inserted (\d+) diodes?\.", "\n".join(lines)))
    require(sum(counts.values()) == row["antenna_diodes"], "diode insertions disagree with netlist")
    original = load(E92 / "result.json")["routes"][key]
    require(row["ff"] == original["ff"] and row["cells_um2"] > 0 and row["wire_um"] > 0 and
            all(re.fullmatch("[0-9a-f]{64}", v) for v in row["files"].values()),
            "inconsistent design measurements")
    row.update(variant=key, native_odb=native["after_odb_sha256"], diode_insertions=counts,
               matched_native_stage=sha(json_bytes(native)) == NATIVE_REPORT_SHA256[key])
    return row


def replay_audit(directory):
    inputs, production, resident, rate = provenance()
    require({f.name for f in directory.glob("*.json.gz")} == {f"{p}.json.gz" for p in PLANS},
            "missing or unrecognized route attempts")
    routes, selected = {}, {}
    for plan, (key, _) in PLANS.items():
        data = unpack(directory / f"{plan}.json.gz")
        row = assess_physical(plan, data)
        if row["quality"]["status"] == "PASS_MEASURED_CHECKS":
            require(key not in selected, "ambiguous passing repair")
            row["logic"] = verify_logic(key, data, resident, rate)
            selected[key] = plan
        else:
            require("equivalence" not in data and "replay" not in data, "failed route presented as closed")
        routes[plan] = row
    require(set(selected) == set(LABELS), "missing passing repair")
    require(production == verify(), "production changed during audit")
    return dict(schema="repaired-routes-v1", status="PASS_REPAIRED_ROUTES", production=production,
                librelane=flow.LIBRELANE_IMAGE, pdk=flow.PDK_BASE, inputs=inputs,
                original_native_audits=NATIVE_REPORT_SHA256, selected=selected, routes=routes)


def collect(out, roots, verification):
    require(set(roots) == set(PLANS), "supply a directory and buffer count for each plan")
    before = provenance()[0]
    out = fresh_output(out)
    for plan, (parent, count) in roots.items():
        key = PLANS[plan][0]
        data = read_physical(plan, parent, count)
        row = assess_physical(plan, data)
        if row["quality"]["status"] == "PASS_MEASURED_CHECKS":
            data.update(read_logic(key, verification, parent))
        save(out / f"{plan}.json.gz", data)
    result = replay_audit(out)
    require(before == result["inputs"], "input drift during collection")
    (out / "result.json").write_bytes(json_bytes(result))
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path, help="collect the completed runs to a new directory below build/")
    mode.add_argument("--check", type=Path, default=E96, help="offline check of an existing capture")
    cli.add_argument("--archives", type=Path, help="also check E0075 run directories and pre-repair ODBs")
    cli.add_argument("--work", type=Path, default=flow.ROUTED_WORK_ROOT)
    cli.add_argument("--verification", type=Path, default=ROOT / "build")
    cli.add_argument("--route", action="append", nargs=3, metavar=("PLAN", "PARENT_DIRECTORY", "COUNT"),
                     help="override or add a completed plan during collection")
    args = cli.parse_args()
    if args.archives:
        check_archives(args.archives)
        print("Verified both original E0075 native SRAM audits and ODBs.")
    roots = {p: (args.work / d, count) for p, (d, count) in DEFAULT.items()}
    for plan, folder, count in args.route or []:
        if not args.out or plan not in PLANS:
            cli.error("--route requires --out and a known plan")
        roots[plan] = Path(folder), int(count)
    directory = collect(args.out, roots, args.verification) if args.out else args.check
    result = replay_audit(directory)
    require(json_bytes(result) == (directory / "result.json").read_bytes(), "E0096 drift")
    for name, row in result["routes"].items():
        match = "matched" if row["matched_native_stage"] else "changed"
        print(name, row["quality"]["status"], row["quality"]["worst"], "native stage", match)
    print(result["status"], result["selected"])


if __name__ == "__main__":
    main()
