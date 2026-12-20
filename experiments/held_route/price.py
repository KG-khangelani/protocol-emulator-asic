# SPDX-License-Identifier: Apache-2.0
"""Capture the held layout, or reprice it entirely from retained evidence."""
from __future__ import annotations

import argparse
from pathlib import Path, PurePosixPath
import re

from experiments.four_op import price as reference
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.routed_pareto import closures
from experiments.routed_pareto.audit_routes import load
from experiments.routed_pareto.route_records import save, unpack, verify_equivalence
from experiments.trimmed import price as trimmed
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import boundary, lockstep, physical, qualify, receipts, route

E114 = ROOT / "evidence/E0114-held-route"
HERE = Path(__file__).resolve().parent
LABEL = route.NAME+"-plain"


def provenance(production):
    """Reconstruct the older routed comparisons and pin both public trace sources."""
    inputs, baselines = {}, {}
    for audit, path, status in ((closures.replay_audit, closures.E96, "PASS_REPAIRED_ROUTES"),
                                (trimmed.replay_audit, trimmed.E108, "PASS_CONSTANT_STATE")):
        prior = audit(path)
        check(prior["production"] == production and prior["status"] == status and
              prior["pdk"] == route.flow.PDK_BASE and prior["librelane"] == route.flow.LIBRELANE_IMAGE and
              json_bytes(prior) == (path / "result.json").read_bytes(), "changed baseline "+path.name)
        inputs.update(prior["inputs"])
        for key, label in prior["selected"].items():
            if key in ("four", "split5", closures.EXTENDED):
                baselines[key] = prior["routes"][label]
    check(set(baselines) == {"four", "split5", closures.EXTENDED}, "incomplete comparison")
    inputs.update(qualify.ceiling.sources())
    files = [ROOT / "docs/specs/held-route.md", qualify.ceiling.EVIDENCE, qualify.hdl.BENCH,
             trimmed.E108 / "result.json", closures.E96 / "result.json", HERE / "pair.sv"]
    files += [HERE / (stem+".py") for stem in ("engine", "projection", "receipts", "route",
                                               "physical", "qualify", "boundary", "lockstep", "price")]
    inputs.update({p.relative_to(ROOT).as_posix(): digest(p) for p in files})
    check(all(digest(ROOT / name) == value for name, value in inputs.items()), "changed price input")
    return inputs, baselines


def check_commands(folder, gate, replay, result):
    """Reopen local model and vector sources and check both actual Icarus commands."""
    prod = verify()
    refs = qualify.references(prod)
    logs = {}
    for name, expected in prod["model_sha256"].items():
        check(digest(replay / "models" / name) == expected, "different SRAM model")
    for backend in qualify.BACKENDS:
        args, _ = closures.receipt(replay, "compile-"+backend)
        bench = qualify.hdl.BENCH.relative_to(ROOT).as_posix()
        prefix, sep, tail = args[-1].rpartition("/"+bench)
        check(sep and not tail and prefix.startswith("/"), "different public bench")
        root = PurePosixPath(prefix)
        out = root / replay.resolve().relative_to(ROOT).as_posix()
        src = root / folder.relative_to(ROOT).as_posix() / "src"
        common = ["iverilog", "-g2012", "-s", "resident_pins", "-o", str(out / backend),
                  "-DFUNCTIONAL", "-DSYNTHESIS", "-I"+str(src)]
        common += [str(out / "models" / n) for n in sorted(prod["model_sha256"])]
        sources = [str(src / n) for n in qualify.base.RTL]
        if backend.endswith("-gates"):
            library = args[len(common)+1:-2]
            check(len(library) == len(refs["cell_sha256"]) and
                  all(p.endswith("/ihp-sg13cmos5l/libs.ref/"+n) for p, n in zip(library, refs["cell_sha256"])),
                  "different gate model inputs")
            sources = ["-DSIM", *library, str(root / gate.relative_to(ROOT).as_posix())]
        check(args == common+sources+[str(root / bench)], "wrong public replay compilation")
        for key, description in result["traces"].items():
            check(key in (*qualify.WINDOW, *qualify.CEILING, "boundary"), "unknown trace")
            label = backend+"-"+key
            cmd, logs[label] = closures.receipt(replay, label)
            check(len(cmd) == 3 and cmd[:2] == ["vvp", str(out / backend)] and
                  cmd[2].startswith("+vectors=") and cmd[2].endswith("/"+key+".hex"), "wrong simulation")
            path = PurePosixPath(cmd[2].removeprefix("+vectors=")).relative_to(root)
            vectors = qualify.base.literal(path.as_posix())
            check(vectors.is_relative_to(ROOT / "build"), "unexpected vector directory")
            qualify.check_vectors(vectors, description)
    return logs


def read_logic(folder, directory):
    key = route.NAME
    data = reference.read_logic(key, folder.parent, directory, trimmed=True)
    direct, proof = directory / ("step-"+key), directory / ("equiv-verified-"+key)
    _, gate, _ = qualify.design(folder)
    check(check_commands(folder, gate, directory / ("gates-"+key), data["replay"]) == data["logs"],
          "replay changed during capture")
    probes = directory / ("boundary-"+key)
    data["boundary"] = load(probes / "boundary.json")
    data["logs"].update(check_commands(folder, gate, probes, data["boundary"]))
    check((direct / "prepare.ys").read_bytes() == lockstep.sat.prepare(folder, gate, proof / "cells.v").encode()
          and digest(direct / "mutant.v") == digest(proof / "mutant.v"), "different SAT inputs")
    # Verify that the solver actually consumed all visible state in both flattened machines.
    for stem in ("gate", "mutant"):
        gold = load(direct / "state-gold.json")["modules"][lockstep.TOP]
        design = load(direct / f"state-{stem}.json")["modules"][lockstep.TOP]
        watches, relation = lockstep.match(lockstep.sat.state(gold), lockstep.sat.state(design))
        modules = dict(gold=lockstep.sat.instrument(gold, watches["gold"]),
                       gate=lockstep.sat.instrument(design, watches["gate"]))
        check(load(direct / (stem+".json")) == {"modules": modules} and relation == data["lockstep"]["relation"]
              and digest(direct / (stem+"-pair.v")) == data["lockstep"]["miter_sha256"]
              and digest(direct / (stem+".ys")) == data["lockstep"]["scripts"][stem], "changed direct miter")
    return data


def logic(data, production):
    proof = verify_equivalence(data["equivalence"], data)
    eq = data["equivalence"]
    check(eq["variant"] == route.NAME and "sg13cmos5l_inv_1 -> sg13cmos5l_buf_1" in eq["mutation"],
          "wrong inverter control")
    for field, name in (("actual", "routed"), ("control", "mutant")):
        row, aliases, log = eq[field], data["aliases"][name], data["solver"][name]
        check(len(aliases) == len(set(aliases)) == row["alias_dffs_paired"] and
              aliases == data["aliases"]["routed"], "different DFF aliases")
        counts = tuple(row["equiv_cells_"+k] for k in ("total", "proven", "unproven"))
        found = re.findall(r"Found (\d+) \$equiv cells in equiv:\s+"
                           r"Of those cells (\d+) are proven and (\d+) are unproven\.", log)
        end = ("Equivalence successfully proven!" if field == "actual" else
               f"ERROR: Found {counts[2]} unproven $equiv cells in 'equiv_status -assert'.")
        check(row["name"] == name and row["expect_pass"] is (field == "actual") and
              found == [tuple(map(str, counts))] and log.strip().endswith(end), "unconfirmed Yosys verdict")
    ids = dict(engine_sha256=data["engine"], netlist_sha256=data["files"]["nl_v"],
               model_sha256=eq["model_sha256"], mutant_sha256=eq["control"]["netlist_sha256"],
               production_profile=production["profile_sha256"])
    direct = lockstep.validate(data["lockstep"], ids)
    replay = qualify.replay_result(data, production)
    check(json_bytes(data["replay"]) == json_bytes(replay), "different gate replay or inputs")
    probe = boundary.expected(data, production)
    check(json_bytes(data["boundary"]) == json_bytes(probe), "different decoder probes")
    counts = {k: {**v, **probe["backends"][k]} for k, v in replay["backends"].items()}
    markers = {b+"-"+k: f"PIN_EDGES={n}" for b, cases in counts.items() for k, n in cases.items()}
    check(set(data["logs"]) == set(markers), "incomplete public trace set")
    for key, marker in markers.items():
        lines = data["logs"][key]
        ticks = int(marker.split("=")[1])*20000
        check(len(lines) == 2 and lines[0] == marker and
              re.search(r"/experiments/resident_io/pins\.sv:\d+: \$finish called at "+str(ticks)+r" \(1ps\)$",
                        lines[1]), "incomplete public trace "+key)
    probes = probe["traces"]["boundary"]
    cases = sum(trace["cases"] for trace in replay["traces"].values()) + probes["cases"]
    return dict(**proof, direct=direct, backends=counts, gate_edges=sum(counts[route.NAME+"-gates"].values()),
                cases=cases, decoder_probes=probes)


def compare(old, new):
    """The workloads differ. Measure whole designs on the same die and constraints."""
    check(all(old[k] == new[k] for k in ("die_um2", "macro_um2")) and
          old["quality"]["corners"].keys() == new["quality"]["corners"].keys() and
          all(r["quality"]["status"] == "PASS_MEASURED_CHECKS" for r in (old, new)), "unmatched layouts")
    fields = ("ff", "cells_um2", "macro_um2", "die_um2", "wire_um", "added_buffers", "antenna_diodes")
    delta = {k: round(new[k]-old[k], 4) for k in fields}
    percent = {k: round(100*delta[k]/old[k], 5) for k in ("ff", "cells_um2", "wire_um")}
    percent["cells_plus_macro"] = round(100*delta["cells_um2"]/(old["cells_um2"]+old["macro_um2"]), 5)
    slacks = {c: {k: round(new["quality"]["corners"][c][k]-row[k], 6) for k in ("setup_ns", "hold_ns")}
              for c, row in old["quality"]["corners"].items()}
    return dict(original={k: old[k] for k in fields}, change=delta, percent=percent, slack_change_ns=slacks)


def replay_audit(directory):
    production = verify()
    inputs, baselines = provenance(production)
    check({p.name for p in directory.glob("*.json.gz")} == {LABEL+".json.gz"}, "wrong held campaign")
    data = unpack(directory / (LABEL+".json.gz"))
    row = physical.assess(data)
    projected = receipts.validate(data["projection"], production)
    row["logic"] = logic(data, production)
    check(projected["engine_sha256"] == row["engine_sha256"] and
          row["logic"]["direct"]["state_bits"]["gate"] == row["ff"], "unmatched implementation")
    comparison = {key: compare(prior, row) for key, prior in baselines.items()}
    check(verify() == production, "production changed during audit")
    return dict(schema="held-route-v1", status="PASS_HELD_ROUTE", production=production, inputs=inputs,
                pdk=route.flow.PDK_BASE, librelane=route.flow.LIBRELANE_IMAGE, projection=projected,
                selected={route.NAME: LABEL}, routes={LABEL: row}, comparison=comparison)


def collect(out, folder, verification, proof):
    production = verify()
    inputs, _ = provenance(production)
    folder = qualify.base.literal(folder)
    data = physical.collect(folder)
    physical.assess(data)
    data["projection"] = receipts.collect(proof, production)
    data.update(read_logic(folder, verification))
    out = fresh_output(out)
    save(out / (LABEL+".json.gz"), data)
    result = replay_audit(out)
    check(result["production"] == production and result["inputs"] == inputs, "changed inputs")
    (out / "result.json").write_bytes(json_bytes(result))
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path)
    mode.add_argument("--check", type=Path, default=E114)
    cli.add_argument("--route", type=Path)
    cli.add_argument("--verification", type=Path, default=ROOT / "build/held")
    cli.add_argument("--proof", type=Path, default=ROOT / "build/held/proof-d")
    args = cli.parse_args()
    if bool(args.out) != bool(args.route):
        cli.error("--out and --route must be supplied together for capture")
    directory = collect(args.out, args.route, args.verification, args.proof) if args.out else args.check
    report = replay_audit(directory)
    check(json_bytes(report) == (directory / "result.json").read_bytes(), "E0114 drift")
    print(report["status"], report["selected"], report["comparison"])
