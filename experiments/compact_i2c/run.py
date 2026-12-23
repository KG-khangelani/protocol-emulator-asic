# SPDX-License-Identifier: Apache-2.0
"""Package the compact bus measurements or replay E0129 using only Python."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import lzma
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.rows_i2c import run as rows
from experiments.timed_rows import assembler
from tools.assembler import json_bytes
from . import cases, certificate, replay, selectors, simulate

EVIDENCE = ROOT/"evidence/E0129-compact-i2c"
STATUS = "PASS_COMPACT_I2C_PUBLIC"
EVENTS, RECEIPT = rows.EVENTS, rows.RECEIPT


def sources(gates):
    files = [rows.EVIDENCE/EVENTS, replay.FIRST, Path(__file__), Path(replay.__file__),
             Path(certificate.__file__)]
    if gates:
        files.append(rows.ROUTES)
    files += [ROOT/name for name in (
        "docs/specs/timed-rows.md", "experiments/rows_i2c/run.py", "experiments/rows_i2c/replay.py",
        "experiments/rows_i2c/reference.py", "experiments/timed_rows/model.py",
        "experiments/dense_store/model.py", "experiments/seven_i2c/run.py", "tools/od128_sim.py")]
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in files}


def validate(receipt, raw):
    inputs = simulate.inputs()
    gates = "gates" in receipt["backends"]
    names = (*simulate.prior.RTL, "gates") if gates else simulate.prior.RTL
    expected = dict(cases=612, events_sha256=sha256(raw).hexdigest())
    check(receipt["backends"] == {name: expected for name in names}, "missing backend or different events")
    check(receipt["simulation_inputs"] == sha256(json_bytes(inputs)).hexdigest(),
          "changed inputs to compact run")
    baseline = json.loads((rows.EVIDENCE/"result.json").read_bytes())
    check(receipt["versions"] == baseline["versions"] and inputs["hardware"] == baseline["hardware"]
          and inputs["production"] == baseline["production"], "different G55 hardware or toolchain")
    if gates:
        route = json.loads(rows.ROUTES.read_bytes())
        selected = route["routes"][route["selected"]["b1"]]
        check(route["status"] == "PASS_ROWS_ROUTE" and route["production"] == inputs["production"] and
              selected["id"] == 0xb1 and selected["quality"]["status"] == "PASS_MEASURED_CHECKS" and
              selected["sources"] == inputs["hardware"] and selected["files"]["nl_v"] ==
              receipt["netlist_sha256"] and receipt["cells"] == simulate.prior.cells(), "wrong route")
    else:
        check("netlist_sha256" not in receipt and "cells" not in receipt, "unmeasured gates")
    return inputs, gates


def reconstruct(folder):
    receipt = json.loads((folder/RECEIPT).read_bytes())
    raw = rows.seven.unpack(folder)
    inputs, gates = validate(receipt, raw)
    image = cases.image()
    every_edge = selectors.experiment(qualified=receipt.get("netlist_sha256"))
    check(every_edge == receipt["selectors"], "wrong every-clock check")
    return dict(schema="compact-i2c-v1", status=STATUS if gates else "PASS_COMPACT_I2C_RTL",
                production=inputs["production"], hardware=inputs["hardware"],
                inputs={**inputs["sources"], **sources(gates)},
                artifacts={n: digest(folder/n) for n in (RECEIPT, EVENTS)},
                versions=receipt["versions"], backends=receipt["backends"],
                netlist_sha256=receipt.get("netlist_sha256"), cells=receipt.get("cells"),
                gate_cases=receipt["backends"]["gates"]["cases"] if gates else 0,
                program=dict(words=len(image["words"]), binary_sha256=cases.HASH,
                             load_clocks=len(assembler.load_plan(image)["steps"])),
                first_trial=replay.first_schedule(), schedule=certificate.certify(), selectors=every_edge,
                observations=replay.analyze(raw))


def replay_audit(folder=EVIDENCE):
    folder = Path(folder)
    result = reconstruct(folder)
    check(json_bytes(result) == (folder/"result.json").read_bytes(), "E0129 mismatch")
    return result


def verified_run(folder, names):
    record = json.loads((folder/"simulation.json").read_bytes())
    check(record["smoke"] is False and set(record["backends"]) == set(names), "incomplete campaign")
    for name, row in record["backends"].items():
        where = folder/name
        job = json.loads((where/"public.json").read_bytes())
        check(job["status"] == "PASS_COMMAND" and job["returncode"] == 0 and
              job["log_sha256"] == digest(where/"public.log") and simulate.MODULE in job["command"] and
              ("GATES=yes" in job["command"]) == (name == "gates"), "different simulator job")
        check(digest(where/"events.jsonl") == row["events_sha256"], "changed observed events")
    return record


def package(simulation, every_edge, out, *, gates=None):
    rtl = verified_run(simulation, simulate.prior.RTL)
    receipt = dict(simulation_inputs=sha256(json_bytes(rtl["inputs"])).hexdigest(),
                   versions=rtl["versions"], backends=rtl["backends"],
                   selectors=json.loads((every_edge/"selectors.json").read_bytes()))
    selectors.public.inspect(every_edge/"selectors.hex", receipt["selectors"]["trace"])
    if gates:
        gate = verified_run(gates, ("gates",))
        check(all(rtl[k] == gate[k] for k in ("versions", "inputs")), "changed gate inputs")
        receipt["backends"].update(gate["backends"])
        receipt.update(cells=gate["cells"], netlist_sha256=gate["netlist_sha256"])
    raw = (simulation/"icarus/events.jsonl").read_bytes()
    validate(receipt, raw)
    out = fresh_output(out)
    (out/RECEIPT).write_bytes(json_bytes(receipt))
    (out/EVENTS).write_bytes(lzma.compress(raw))
    result = reconstruct(out)
    (out/"result.json").write_bytes(json_bytes(result))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--simulation", type=Path)
    cli.add_argument("--selectors", type=Path)
    cli.add_argument("--gates", type=Path)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if any((args.simulation, args.selectors, args.gates, args.out)):
        if not args.simulation or not args.selectors or not args.out:
            cli.error("packaging needs --simulation, --selectors and --out")
        data = package(args.simulation, args.selectors, args.out, gates=args.gates)
    else:
        data = replay_audit()
    print(data["status"], data["observations"]["public_events"], "public snapshots")
