# SPDX-License-Identifier: Apache-2.0
"""Collect and independently re-price the reduced register implementations."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.four_op import price as reference, solver_receipt
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import FINAL, load, read_wires, sha
from experiments.routed_pareto.route_records import save, unpack
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import projection, route

E108 = ROOT / "evidence/E0108-constant-state"
HERE = Path(__file__).resolve().parent
COVERS = {"four": [3, 4, 9], "split5": [3, 5, 17]}
TASKS = ("positive", "cover", "control")


def validate_projection(record, production):
    """Require arbitrary-word proofs and actual counterexamples at the specified output."""
    designs = {}
    for key in route.KEYS:
        lost, _, step = projection.CONTROLS[key]
        designs[key] = dict(
            reference_sha256=reference.route.identity_for(key),
            engine_sha256=route.identity_for(key),
            control_sha256=sha(projection.mutant(key, route.engine(key))),
            lost_bit=lost,
            positive=dict(status="PASS", mode="prove", engine="smtbmc bitwuzla", depth=4),
            cover=dict(status="PASS", mode="cover", engine="btor btormc", depth=22, reached_steps=COVERS[key]),
            control=dict(status="FAIL", mode="bmc", engine="btor btormc", depth=8, counterexample_step=step))
    expected = dict(status="PASS_TRIMMED_PROJECTION", production_profile=production["profile_sha256"],
                    monitor_sha256=digest(projection.PAIR), designs=designs)
    check(json_bytes(record) == json_bytes(expected), "wrong reduced-state projection")
    return expected


def projection_script(job, key, result):
    """Check what SBY staged and what Yosys ran, independent of the checkout path."""
    mode = result["mode"]
    flags = {"prove": [], "cover": ["-DWITNESSES"], "bmc": ["-DCONTROL"]}[mode]
    if key == "split5":
        flags.append("-DSPLIT")
    script = []
    for src, dst in (("reference", "reference"), ("candidate", "trimmed")):
        script += [f"read_verilog -formal -sv {src}.v", "expose "+projection.EXPOSE,
                   f"rename m1_engine {dst}_engine"]
    script += [" ".join(["read_verilog -formal -sv", *flags, "pair.sv"]), "prep -top pair",
               "memory_map", "opt -full"]
    spec = ["[options]", "mode "+mode, f"depth {result['depth']}", "vcd_sim on", "timeout 600",
            "[engines]", result["engine"], "[script]", *script, "[files]", "reference.v", "candidate.v"]

    for name in ("check.sby", "check/config.sby"):
        config = solver_receipt.commands(job / name)
        check(config[:-1] == spec and config[-1].replace("\\", "/").endswith("/experiments/trimmed/pair.sv"),
              "wrong projection configuration")
    solver_receipt.check_yosys(job, script)


def predicates(result):
    """Each witness must hit its own monitor line and satisfy that line's predicate."""
    lines = list(enumerate(projection.PAIR.read_text(encoding="utf-8").splitlines(), 1))
    if result["mode"] == "bmc":
        line, = [n for n, s in lines if s.strip() == "assert (prefetch[0] == prefetch[1]);"]
        yield ("trace", line, result["counterexample_step"], {"started": 1}, ("prefetch[0]", "prefetch[1]"))
    if result["mode"] == "cover":
        invalid, resume, write = [n for n, s in lines if s.strip().startswith("cover (")]
        first, second, third = result["reached_steps"]
        yield ("trace0", invalid, first, {"side[0].examples.invalid_fetch": 1, "side[0].state": 3}, ())
        yield ("trace1", resume, second, {"side[0].examples.paused": 1, "reset_n": 1, "ena": 1,
                                         "side[0].state": 1}, ("prefetch[0]", "side[0].pc"))
        yield ("trace2", write, third, {"reset_n": 1, "side[0].write": 1}, ())


def validate_logs(logs, projected):
    expected_jobs = set()
    for key, design in projected["designs"].items():
        for task in TASKS:
            result = design[task]
            label = key+"-"+result["mode"]
            expected_jobs.add(label)
            receipt = logs.get(label, {})
            negative = task == "control"
            solver = "engine_0 ("+result["engine"]+") returned "
            summary = [solver+("FAIL" if negative else "pass")]
            if task == "positive":
                summary = [solver+"pass for basecase", solver+"pass for induction",
                           "engine_0 did not produce any traces", "successful proof by k-induction."]
            traces = {}
            for name, line, step, required, different in predicates(result):
                trace = "counterexample" if negative else "cover"
                action = "failed assertion" if negative else "reached cover statement"
                summary += [f"{trace} trace: check/engine_0/{name}.vcd", f"{action} pair.sv:{line} step {step}"]
                values = receipt.get("witnesses", {}).get(name, {})
                check(all(type(values.get(s)) is int and 0 <= values[s] < 256 for s in different) and
                      len({values[s] for s in different}) == len(different), "missing witness divergence")
                traces[name] = {**required, **{s: values[s] for s in different}}
            summary.append("DONE (FAIL, rc=2)" if negative else "DONE (PASS, rc=0)")
            check(json_bytes(receipt) == json_bytes(dict(summary=summary, witnesses=traces)),
                  "wrong projection receipt "+label)
    check(set(logs) == expected_jobs, "unexpected projection jobs")


def projection_logs(proof_dir, projected):
    logs = {}
    for key, design in projected["designs"].items():
        for task in TASKS:
            result = design[task]
            label = key+"-"+result["mode"]
            job = proof_dir / label
            candidate = design["control_sha256" if task == "control" else "engine_sha256"]
            for folder in (job, job / "check/src"):
                check(digest(folder / "reference.v") == design["reference_sha256"] and
                      digest(folder / "candidate.v") == candidate, "wrong projection source")
            check(digest(job / "check/src/pair.sv") == projected["monitor_sha256"], "wrong monitor")
            projection_script(job, key, result)
            summary = solver_receipt.summary(job, result)
            traces = {name: solver_receipt.witness(job / f"check/engine_0/{name}.vcd", step, (*required, *different))
                      for name, _, step, required, different in predicates(result)}
            logs[label] = dict(summary=summary, witnesses=traces)
    validate_logs(logs, projected)
    return logs


def paired(old, new):
    """Compare matched routed costs. Include shared memory in a second denominator."""
    fields = ("ff", "cells_um2", "macro_um2", "die_um2", "wire_um")
    check(all(old[f] == new[f] for f in ("die_um2", "macro_um2")), "floorplan mismatch")
    check(all(v["quality"]["status"] == "PASS_MEASURED_CHECKS" for v in (old, new)),
          "unqualified comparison")
    for row in (old, new):
        check(row["ff"] == row["logic"]["direct"]["state_bits"]["gate"], "missing gate state")
    check(json_bytes(old["logic"]["backends"]) == json_bytes(new["logic"]["backends"]),
          "different public stimuli")
    check(old["quality"]["corners"] and old["quality"]["corners"].keys() == new["quality"]["corners"].keys(),
          "different timing corners")
    delta = {k: round(new[k]-old[k], 4) for k in fields}
    percent = {k: round(100*delta[k]/old[k], 5) for k in ("ff", "cells_um2", "wire_um")}
    percent["cells_plus_macro"] = round(100*delta["cells_um2"]/(old["cells_um2"]+old["macro_um2"]), 5)
    corners = {}
    for name, data in old["quality"]["corners"].items():
        corners[name] = {k: round(new["quality"]["corners"][name][k]-data[k], 6)
                         for k in ("setup_ns", "hold_ns")}
    return dict(original={k: old[k] for k in fields}, trimmed={k: new[k] for k in fields},
                change=delta, percent=percent, slack_change_ns=corners)


def provenance():
    baseline = reference.replay_audit(reference.E98)
    check(baseline["status"] == "PASS_MINIMUM_ROUTES" and
          (reference.E98 / "result.json").read_bytes() == json_bytes(baseline), "missing G25 or G28")
    files = [reference.E98 / "result.json", ROOT / "docs/specs/constant-state.md"]
    files += [HERE / n for n in ("projection.py", "engine.py", "pair.sv", "route.py", "price.py")]
    inputs = {**baseline["inputs"], **{p.relative_to(ROOT).as_posix(): digest(p) for p in files}}
    return inputs, baseline


def replay_audit(directory):
    production = verify()
    inputs, baseline = provenance()
    records = {p.name[:-8]: unpack(p) for p in directory.glob("*.json.gz")}
    reference.attempts(((v["variant"], v["plan"], ".") for v in records.values()), variant=route)
    check(all(label == d["variant"]+"-"+d["plan"] for label, d in records.items()), "mislabeled attempt")
    reference.verify_starting_point(records)
    if "split5-wide" in records:
        caps = records["split5-data31"]["read_wire_pf"]
        check(set(caps) == {str(k) for k in range(32)} and
              all(isinstance(v, (float, int)) and 0 < v < 1 for v in caps.values()) and
              {k for k, v in caps.items() if v > .040} == {"26", "30"},
              "wrong read nets selected for the wide repair")
    chosen, rows, deltas = {}, {}, {}
    for label, data in records.items():
        key = data["variant"]
        row = reference.physical(data, variant=route)
        if row["quality"]["status"] == "PASS_MEASURED_CHECKS":
            check(key not in chosen, "repeated passing implementation")
            row["logic"] = reference.complete_logic(data, production, trimmed=True)
            old = baseline["routes"][baseline["selected"][key]]
            deltas[key] = paired(old, row)
            chosen[key] = label
        else:
            check(all(k not in data for k in ("replay", "equivalence", "lockstep")), "failed route selected")
        rows[label] = row
    check(set(chosen) == set(route.KEYS), "incomplete price comparison")
    for field in ("projection", "projection_logs"):
        check([k for k, v in records.items() if field in v] == [chosen["four"]], "misplaced "+field)
    four = records[chosen["four"]]
    projected = validate_projection(four["projection"], production)
    validate_logs(four["projection_logs"], projected)
    check(production == verify(), "production drift")
    return dict(schema="constant-state-v1", status="PASS_CONSTANT_STATE", inputs=inputs, production=production,
                librelane=baseline["librelane"], pdk=baseline["pdk"], projection=projected,
                routes=rows, selected=chosen, comparison=deltas)


def collect(out, items, verification, proof_dir):
    labels = reference.attempts(items, variant=route)
    before, (inputs, _) = verify(), provenance()
    projected = validate_projection(load(proof_dir / "projection.json"), before)
    logs = projection_logs(proof_dir, projected)
    out = fresh_output(out)
    for label, (key, plan, parent) in labels.items():
        data = reference.read_route(key, plan, parent, variant=route)
        if plan == "data31":
            spef = (parent / key / "src/runs/routed/final" / FINAL["spef"]).read_bytes()
            check(sha(spef) == data["files"]["spef"], "changed SPEF after capture")
            data["read_wire_pf"] = read_wires(spef.decode())
        if reference.physical(data, variant=route)["quality"]["status"] == "PASS_MEASURED_CHECKS":
            data.update(reference.read_logic(key, parent, verification, trimmed=True))
            if key == "four":
                data["projection"] = projected
                data["projection_logs"] = logs
        save(out / (label+".json.gz"), data)
    result = replay_audit(out)
    check(result["production"] == before and result["inputs"] == inputs, "input drift")
    (out / "result.json").write_bytes(json_bytes(result))
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path)
    mode.add_argument("--check", type=Path, default=E108)
    cli.add_argument("--attempt", action="append", nargs=3, metavar=("KEY", "PLAN", "PARENT_DIRECTORY"))
    cli.add_argument("--verification", type=Path, default=ROOT / "build/trim")
    cli.add_argument("--projection", type=Path, default=ROOT / "build/trimmed-projection")
    args = cli.parse_args()
    if bool(args.attempt) != bool(args.out):
        cli.error("--out and --attempt must be supplied together")
    folder = collect(args.out, args.attempt, args.verification, args.projection) if args.out else args.check
    result = replay_audit(folder)
    check(json_bytes(result) == (folder / "result.json").read_bytes(), "E0108 drift")
    print(result["status"], result["selected"], result["comparison"])
