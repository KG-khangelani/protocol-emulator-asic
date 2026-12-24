# SPDX-License-Identifier: Apache-2.0
"""Capture the minimum-controller comparison or recheck its compact evidence offline."""
from __future__ import annotations

import argparse
from pathlib import Path
import re

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.routed_pareto import closures, run_routed_pareto as flow
from experiments.routed_pareto.audit_routes import E92, FINAL, REFERENCE, load, require, sha
from experiments.routed_pareto.route_records import assess_route, capture, save, unpack, verify_equivalence
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import invariants, lockstep, qualify, route, solver_receipt, split
from .qualify import E97, E99, E100, E103, KEYS

E98 = ROOT / "evidence/E0098-four-opcode-route"
HERE = Path(__file__).resolve().parent
PLAIN = {(key, "plain") for key in KEYS}


def provenance(production, extra, deadline=False):
    prior = load(E92 / "result.json")
    require(len(production["files_sha256"]) == 20 and
            prior["production_profile"] == production["profile_sha256"] and
            prior["pdk"] == flow.PDK_BASE and prior["librelane"] == flow.LIBRELANE_IMAGE,
            "different physical baseline")
    for label in ("original", "buffered"):
        raw = unpack(E92 / f"{label}.json.gz")
        require(sha(json_bytes(raw)) == prior["routes"][label]["capture_sha256"], "changed GPIO baseline")
    require(prior["routes"][REFERENCE]["files"]["nl_v"] == production["qualified_netlist_sha256"] and
            all(prior["routes"][k]["quality"]["status"] == "PASS_MEASURED_CHECKS"
                for k in (REFERENCE, "buffered")), "unqualified physical reference")
    files = [E92 / "result.json", E97, E99] + ([E100] if extra else [])
    if deadline:
        files.append(E103)
    inputs = {}
    for path in files:
        result = load(path)
        if path != files[0]:
            require(result["production"] == production and result["status"] == qualify.STATES[path],
                    "unqualified digital reference")
        for name, expected in result["inputs"].items():
            src = (ROOT / name).resolve()
            require(src.is_relative_to(ROOT) and digest(src) == expected, "input drift " + name)
            inputs[name] = expected
    files += [ROOT / "docs/specs/split-five-cost.md", ROOT / "experiments/formal_eqy/gen_formal_stdcells.py"]
    files += [HERE / name for name in ("split.py", "route.py", "qualify.py", "price.py",
                                      "invariants.py", "lockstep.py", "solver_receipt.py")]
    files += [HERE.parent / "routed_pareto" / name for name in
              ("rebalance.tcl", "close.py", "closures.py", "route_records.py", "check_closed.py")]
    inputs.update({p.relative_to(ROOT).as_posix(): digest(p) for p in files})
    return inputs, prior["routes"]


def check_projection_logs(logs):
    """Require the split projection induction and the actual out-of-set fetch divergence."""
    signal = logs.get("witness", {})
    line, = [n for n, s in enumerate(split.monitor().splitlines(), 1)
             if s.strip() == "assert (next_a == next_b);"]
    word = signal.get("word")
    require(type(word) is int and 0 <= word < 2**32 and word >> 29 == 5 and
            ((word >> 25) & 7) != ((word >> 22) & 7) and ((word >> 2) & 0x7ffff) == 0,
            "unexpected split control word")
    witness = dict(started=1, rst_n=1, enable=1, valid=1, keep=0, golden=0x80000001,
                   word=word, next_a=0, next_b=1)
    expected = dict(positive=["engine_0 (smtbmc bitwuzla) returned pass for basecase",
                              "engine_0 (smtbmc bitwuzla) returned pass for induction",
                              "engine_0 did not produce any traces", "successful proof by k-induction.",
                              "DONE (PASS, rc=0)"],
                    control=["engine_0 (btor btormc) returned FAIL",
                             "counterexample trace: check/engine_0/trace.vcd",
                             f"failed assertion pair.sv:{line} step 2", "DONE (FAIL, rc=2)"],
                    witness=witness)
    require(json_bytes(logs) == json_bytes(expected), "unverified split projection log")


def read_projection_logs(proof, record):
    logs = {}
    for label in ("positive", "control"):
        job = proof / label
        control = label == "control"
        result = record[label]
        for folder in (job, job / "check/src"):
            require((folder / "pair.sv").read_text(encoding="ascii") == split.monitor() and
                    (folder / "reduced.v").read_bytes() == split.engine(control=control),
                    "incorrect split monitor or implementation")
        require(digest(job / "check/src/m1_engine.v") == digest(ROOT / "src/m1_engine.v"),
                "different projection reference")
        flags = "-DPROJECTION -DCONTROL" if control else "-DPROJECTION"
        expose = "expose "+split.EXPOSE
        script = ["read_verilog -formal -sv m1_engine.v", expose, "rename m1_engine golden_engine",
                  "read_verilog -formal -sv reduced.v", expose, "rename m1_engine reduced_engine",
                  "rename golden_engine m1_engine", f"read_verilog -formal -sv {flags} pair.sv",
                  "prep -top pair", "memory_map", "opt -full"]
        spec = ["[options]", "mode "+result["mode"], "depth 4", "vcd_sim on", "timeout 600",
                "[engines]", result["engine"], "[script]", *script, "[files]"]
        for name in ("check.sby", "check/config.sby"):
            lines = solver_receipt.commands(job / name)
            require(lines[:-3] == spec and lines[-2:] == ["reduced.v", "pair.sv"] and
                    lines[-3].replace(chr(92), "/").endswith("/src/m1_engine.v"), "split projection config")
        solver_receipt.check_yosys(job, script)
        logs[label] = solver_receipt.summary(job, result)
    signals = ("started", "rst_n", "enable", "valid", "next_a", "next_b", "word", "keep", "golden")
    logs["witness"] = solver_receipt.witness(proof / "control/check/engine_0/trace.vcd", 2, signals)
    check_projection_logs(logs)
    return logs


def projections(record, production):
    """Require proof of the decoder projection and sensitivity to an unintended operation."""
    original = load(E97)
    positive = original["digital"]["proofs"]["projection"]
    negative = original["digital"]["expected_failures"]["alias"]
    require(original["engine_sha256"] == route.identity_for("four") and
            positive["status"] == "PASS" and positive["mode"] == "prove" and
            negative["status"] == "FAIL" and negative["failed_step"] == 2, "wrong E0097 projection")
    expected = dict(status="PASS_SPLIT_PROJECTION", engine_sha256=route.identity_for("split5"),
                    production_profile=production["profile_sha256"],
                    positive=dict(status="PASS", mode="prove", depth=4, engine="smtbmc bitwuzla"),
                    control=dict(status="FAIL", mode="bmc", depth=4, engine="btor btormc", counterexample_step=2))
    require(json_bytes(record) == json_bytes(expected), "wrong split projection")
    return dict(four=dict(engine_sha256=original["engine_sha256"], positive=positive, control=negative),
                split5=record)


def read_route(key, plan, parent, *, variant=route):
    script, plugin, _ = variant.plan(key, plan)
    folder, _, checked = qualify.design(parent / key, variant=variant)
    data = capture(folder, checked["engine"], script=script, plugin=plugin)
    require(data["files"]["nl_v"] == checked["files"]["nl_v"], "netlist changed during capture")
    run = folder / "src/runs/routed"
    resolved = load(run / "resolved.json")
    data["resolved"] = {k: resolved[k] for k in closures.settings(key)}
    before, native, report = closures.native_stage(run)
    steps = [before, native]
    if script is not None:
        repair = closures.stage(run, "experiment-pinbuffers")
        require(load(native / "state_out.json")["odb"] == load(repair / "state_in.json")["odb"],
                "repair did not consume the audited ODB")
        steps.append(repair)
    data.update(variant=key, plan=plan, native=report, steps=[int(p.name.split("-")[0]) for p in steps])
    return data


def verify_starting_point(records):
    """Pin each buffer experiment to its own unmodified post-SRAM checkpoint."""
    for label, data in records.items():
        plain = records[data["variant"]+"-plain"]
        require(json_bytes(data["native"]) == json_bytes(plain["native"]),
                "different native routing checkpoint for "+label)


def check_stage(native, steps, buffers, plan):
    require(native.get("status") == "PASS_NINE_NATIVE_BUFFERS_COLLAPSE_TO_ORIGINAL_CONNECTIVITY" and
            native.get("added_buffers") == 9 and
            [c["pin"] for c in native.get("connections", [])] == closures.NATIVE_PINS and
            json_bytes(steps) == json_bytes([38, 39] if plan == "plain" else [38, 39, 40]),
            "missing native SRAM stage")
    before, after = (native.get(k+"_odb_sha256", "") for k in ("before", "after"))
    require(before != after and all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h)
                                    for h in (before, after)), "invalid native SRAM digest")
    if plan == "plain":
        require(buffers == [], "unexpected buffer step")
        return
    # Compare actual OpenROAD load pins as well as the staged Tcl sources.
    address = "RELIEF 0 213.59 436.05 4 {store.program_memory/A_ADDR[7]}"
    if plan in ("address", "east"):
        expected = [address]
        if plan == "east":
            expected.append("RELIEF 1 205.92 608.58 4 _5227_/A _5236_/A _5253_/B _5304_/A _5309_/A _5311_/A")
    elif plan == "mask":
        expected = ["RELIEF 0 426.05 436.05 8 _4199_/A3 _3704_/B2 _3447_/A"]
        for i, x in enumerate(("48.28", "93.24", "138.20", "183.16", "273.80", "318.76", "363.72", "408.68")):
            loads = " ".join(f"{{store.program_memory/A_BM[{4*i+j}]}}" for j in range(4))
            expected.append(f"RELIEF {i+1} {x} 436.05 8 {loads}")
    elif plan in ("data31", "wide", "write23"):
        expected = ["RELIEF 0 433.38 436.05 4 {store.program_memory/A_DIN[31]}",
                    "RELIEF 1 426.05 436.05 8 _3979_/A3 _3289_/B2 _3205_/A"]
        if plan != "data31":
            expected.extend(["RELIEF 2 369.85 436.05 8 _3931_/A3 _3354_/A _3271_/C _3215_/A",
                             "RELIEF 3 414.81 436.05 8 _3971_/A3 _3278_/A _3209_/A"])
        if plan == "write23":
            expected.append("RELIEF 4 343.46 436.05 4 {store.program_memory/A_DIN[23]}")
    else:
        raise ValueError("unverified buffer log for "+plan)
    require(buffers == expected, "buffer loads or location changed")


def physical(data, *, variant=route):
    key, plan = data["variant"], data["plan"]
    script, plugin, count = variant.plan(key, plan)
    require(json_bytes(data["resolved"]) == json_bytes(closures.settings(key)), "mismatched constraints")
    native = data["native"]
    check_stage(native, data["steps"], data.get("buffers"), plan)
    for step in ("project-checksrampower", "openroad-irdropreport"):
        require(not any("[ERROR" in line for line in data["power"][step]), "unresolved rail fault")
    row = assess_route(data, key, variant.identity_for(key), baseline="original",
                       script=script, plugin=plugin, count=count)
    require(min(row["cells_um2"], row["wire_um"], row["ff"]) > 0 and
            all(re.fullmatch("[0-9a-f]{64}", v) for v in row["files"].values()), "invalid physical capture")
    row.update(variant=key, plan=plan, engine_sha256=data["engine"], native_odb=native["after_odb_sha256"])
    return row


def proof_sources(script, folder, proof, name):
    """Check both sides of the actual Yosys comparison before dropping the script."""
    bb = "/workspace/" + qualify.eq.SRAM_BB.relative_to(ROOT).as_posix()
    rtl = " ".join(f"/workspace/{folder}/src/{filename}" for filename in qualify.RTL)
    work = "/workspace/" + qualify.literal(proof).relative_to(ROOT).as_posix()
    netlist = (f"/workspace/{folder}/src/runs/routed/final/" + FINAL["nl_v"]
               if name == "routed" else work + "/mutant.v")
    reads = [line for line in script.splitlines() if line.startswith("read_verilog")]
    expected = [bb, rtl, bb, work + "/cells.v", netlist]
    require(reads == ["read_verilog -sv " + source for source in expected], "wrong equivalence sources")
    return [line for line in script.splitlines() if line.startswith("equiv_add ")]


def read_logic(key, parent, verification, *, trimmed=False):
    proof, replay = verification / ("equiv-verified-"+key), verification / ("gates-"+key)
    direct = verification / ("step-"+key)
    sat = load(direct / "lockstep.json")
    require(set(sat["jobs"]) == set(lockstep.obligations(sat["relation"])) and
            all(job == lockstep.receipt(direct / (n+".txt"), n, sat["relation"])
                for n, job in sat["jobs"].items()),
            "different direct solver receipts")
    eq, gate = load(proof / "equivalence.json"), load(replay / "replay.json")
    require(eq["model_sha256"] == digest(proof / "cells.v") and
            eq["control"]["netlist_sha256"] == digest(proof / "mutant.v"), "wrong proof artifacts")
    solver = {n: (proof / f"status_{n}.txt").read_text(encoding="utf-8") for n in ("routed", "mutant")}
    folder = qualify.literal(parent / key).relative_to(ROOT).as_posix()
    aliases = {}
    for name in ("routed", "mutant"):
        script = (proof / f"equiv_{name}.ys").read_text(encoding="utf-8")
        aliases[name] = proof_sources(script, folder, proof, name)
        if not trimmed:
            require(script.count(invariants.lemma(key)) == 1 and
                    (proof / f"equiv_{name}.log").read_text(encoding="utf-8").count(invariants.PASS) == 2,
                    "missing circuit invariant")
    if not trimmed:
        solver["initial"] = (proof / "status_initial.txt").read_text(encoding="utf-8")
    logs = {}
    for backend, cases in gate["backends"].items():
        require(backend in (key, key+"-gates"), "unknown replay backend")
        args, _ = closures.receipt(replay, "compile-"+backend)
        target = "runs/routed/final/"+FINAL["nl_v"] if backend.endswith("-gates") else "m1_engine.v"
        require(args[0] == "iverilog" and sum(s.endswith(f"/{folder}/src/{target}") for s in args) == 1,
                "wrong compilation source")
        binary = args[args.index("-o")+1]
        for case in cases:
            require(re.fullmatch("[a-z]+", case), "invalid trace label")
            name = backend+"-"+case
            args, logs[name] = closures.receipt(replay, name)
            require(args[:2] == ["vvp", binary] and len(args) == 3 and
                    args[2].startswith("+vectors=") and args[2].endswith("/"+case+".hex"), "wrong vector replay")
    return dict(equivalence=eq, solver=solver, aliases=aliases, replay=gate, logs=logs, lockstep=sat)


def complete_logic(data, production, *, trimmed=False):
    """Require both a Yosys comparison and a second proof anchored at arbitrary reset."""
    key, eq = data["variant"], data["equivalence"]
    result = logic(data, production)
    name = ("trim-" if trimmed else "")+key
    result["direct"] = lockstep.validate(
        data["lockstep"], name, data["engine"], data["files"]["nl_v"], eq["model_sha256"],
        eq["control"]["netlist_sha256"], production["profile_sha256"])
    if not trimmed:
        initial, log = eq["initial"], data["solver"]["initial"]
        require(initial["status"] == "INCONCLUSIVE" and initial["netlist_sha256"] == data["files"]["nl_v"]
                and initial["unproven"] > 0 and initial["proven"] > 0 and
                f'{initial["proven"]} are proven and {initial["unproven"]} are unproven.' in log and
                log.strip().endswith(f'ERROR: Found {initial["unproven"]} unproven $equiv cells in '
                                     "'equiv_status -assert'."), "lost first comparison")
        expected = dict(registers=invariants.signals(key), reset="PASS", induction="PASS")
        require(all(eq[f]["invariant"] == expected for f in ("actual", "control")) and
                result["direct"]["zero_bits"]["gate"] == len(expected["registers"]),
                "unchecked gate substitution")
        result["initial_unproven"] = initial["unproven"]
    return result


def logic(data, production):
    key, eq = data["variant"], data["equivalence"]
    proof = verify_equivalence(eq, data)
    require(eq["variant"] == key and "sg13cmos5l_inv_1 -> sg13cmos5l_buf_1" in eq["mutation"],
            "wrong equivalence experiment")
    for field, name in (("actual", "routed"), ("control", "mutant")):
        row = eq[field]
        aliases = data["aliases"][name]
        require(len(aliases) == len(set(aliases)) == row["alias_dffs_paired"] and
                aliases == data["aliases"]["routed"], "inconsistent DFF pairings")
        log = data["solver"][name]
        counts = (row["equiv_cells_total"], row["equiv_cells_proven"], row["equiv_cells_unproven"])
        found = re.findall(r"Found (\d+) \$equiv cells in equiv:\s+"
                           r"Of those cells (\d+) are proven and (\d+) are unproven\.", log)
        require(found == [tuple(map(str, counts))] and row["name"] == name and
                row["expect_pass"] is (field == "actual"), "unconfirmed proof tally")
        marker = ("Equivalence successfully proven!" if field == "actual" else
                  f"ERROR: Found {counts[2]} unproven $equiv cells in 'equiv_status -assert'.")
        require(log.strip().endswith(marker), "missing solver conclusion")
    return dict(**proof, **verify_replay(data, production))


def verify_replay(data, production):
    key, gate = data["variant"], data["replay"]
    extra = E100.parent.name in gate["sources"]
    deadline = E103.parent.name in gate["sources"]
    refs = qualify.references(key, production, extra=extra, deadline=deadline)
    edges = {name: row["edges"] for name, row in refs["traces"].items()}
    backends = {key+"-gates": edges}
    if key == "split5":
        backends[key] = edges
    expected = dict(status="PASS_MINIMUM_GATE_REPLAY", variant=key, engine_sha256=data["engine"],
                    netlist_sha256=data["files"]["nl_v"], production_profile=production["profile_sha256"],
                    backends=backends, **refs)
    require(json_bytes(gate) == json_bytes(expected), "changed replay or missing backend")
    markers = {k+"-"+n: f"PIN_EDGES={v}" for k in backends for n, v in edges.items()}
    require(set(data["logs"]) == set(markers) and
            all([s for s in data["logs"][k] if s.startswith("PIN_EDGES")] == [marker]
                for k, marker in markers.items()), "missing or incomplete public replay")
    return dict(backends=backends, gate_edges=sum(edges.values()), aperture=extra, deadline=deadline)


def comparison(baselines, selected):
    """Keep the memory and the die separate from the standard-cell price."""
    choices = dict(submitted=baselines[REFERENCE], gpio5=baselines["buffered"], **selected)
    metrics = ("ff", "cells_um2", "macro_um2", "die_um2", "wire_um")
    costs = {name: {k: row[k] for k in metrics} for name, row in choices.items()}
    for row in costs.values():
        row["active_um2"] = round(row["cells_um2"] + row["macro_um2"], 4)
    for fixed in ("macro_um2", "die_um2"):
        require(len({r[fixed] for r in costs.values()}) == 1, "unmatched " + fixed)
    deltas = {}
    for key, other in (("four", "submitted"), ("split5", "submitted"), ("split5", "gpio5"), ("split5", "four")):
        deltas[key+"_minus_"+other] = {k: round(costs[key][k]-costs[other][k], 4) for k in costs[key]}
    return dict(costs=costs, deltas=deltas)


def attempts(items, *, variant=route):
    """Every registered attempt is required, including earlier failures."""
    labels = {}
    for key, plan, folder in items:
        require(key in KEYS and re.fullmatch(r"[a-zA-Z0-9_-]+", plan), "invalid minimum attempt")
        variant.plan(key, plan)
        label = key+"-"+plan
        require(label not in labels, "duplicate attempt " + label)
        labels[label] = (key, plan, Path(folder))
    require({(k, p) for k, p, _ in labels.values()} == PLAIN | set(variant.REPAIRS), "incomplete attempt list")
    return labels


def replay_audit(directory):
    production = verify()
    records = {p.name[:-8]: unpack(p) for p in directory.glob("*.json.gz")}
    require(all("variant" in d and "plan" in d for d in records.values()), "unknown capture format")
    attempts((d["variant"], d["plan"], ".") for d in records.values())
    require(all(label == d["variant"]+"-"+d["plan"] for label, d in records.items()),
            "unexpected capture filenames")
    verify_starting_point(records)
    routes, winners = {}, {}
    for label, data in records.items():
        key = data["variant"]
        row = physical(data)
        if row["quality"]["status"] == "PASS_MEASURED_CHECKS":
            require(key not in winners and "replay" in data and "equivalence" in data, "missing or ambiguous proof")
            row["logic"] = complete_logic(data, production)
            winners[key] = label
        else:
            require(all(k not in data for k in ("equivalence", "replay", "lockstep")),
                    "failed physical trial presented as closed")
        routes[label] = row
    require(set(winners) == set(KEYS), "missing physical closure")
    for field in ("projection", "projection_logs"):
        require([k for k, v in records.items() if field in v] == [winners["split5"]],
                "misplaced "+field)
    selected = {k: routes[v] for k, v in winners.items()}
    extra = selected["split5"]["logic"]["aperture"]
    deadline = selected["split5"]["logic"]["deadline"]
    projection = projections(records[winners["split5"]]["projection"], production)
    check_projection_logs(records[winners["split5"]]["projection_logs"])
    inputs, baseline = provenance(production, extra, deadline)
    require(production == verify(), "production changed during audit")
    return dict(schema="minimum-routes-v1", production=production, inputs=inputs,
                librelane=flow.LIBRELANE_IMAGE, pdk=flow.PDK_BASE, projection=projection,
                routes=routes, selected=winners, comparison=comparison(baseline, selected),
                status="PASS_MINIMUM_ROUTES" if extra and deadline else "PASS_BASE_MINIMUM_ROUTES")


def collect(out, items, verification, projection):
    labels = attempts(items)
    before = verify()
    inputs, _ = provenance(before, False)
    out = fresh_output(out)
    for label, (key, plan, parent) in labels.items():
        data = read_route(key, plan, parent)
        if physical(data)["quality"]["status"] == "PASS_MEASURED_CHECKS":
            data.update(read_logic(key, parent, verification))
            if key == "split5":
                data["projection"] = load(projection)
                data["projection_logs"] = read_projection_logs(projection.parent, data["projection"])
        save(out / f"{label}.json.gz", data)
    result = replay_audit(out)
    require(result["production"] == before and
            all(result["inputs"][name] == value for name, value in inputs.items()), "capture input drift")
    (out / "result.json").write_bytes(json_bytes(result))
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path, help="capture complete attempts below a fresh build directory")
    mode.add_argument("--check", type=Path, default=E98, help="check existing captures offline")
    cli.add_argument("--attempt", action="append", nargs=3, metavar=("KEY", "PLAN", "PARENT_DIRECTORY"),
                     help="supply once per completed trial, including failures")
    cli.add_argument("--verification", type=Path, default=ROOT / "build")
    cli.add_argument("--projection", type=Path, help="split proof projection.json")
    args = cli.parse_args()
    if bool(args.attempt) != bool(args.out):
        cli.error("--out and --attempt must be supplied together")
    projection = args.projection or args.verification / "split-proof/projection.json"
    folder = collect(args.out, args.attempt, args.verification, projection) if args.out else args.check
    result = replay_audit(folder)
    require(json_bytes(result) == (folder / "result.json").read_bytes(), "E0098 drift")
    for label, row in result["routes"].items():
        print(label, row["quality"]["status"], row["quality"]["worst"])
    print(result["status"], result["selected"], result["comparison"]["deltas"]["split5_minus_four"])


if __name__ == "__main__":
    main()
