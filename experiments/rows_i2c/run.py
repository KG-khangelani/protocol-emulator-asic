# SPDX-License-Identifier: Apache-2.0
"""Package the B1 I2C campaign or replay E0127 using only Python."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import lzma
from pathlib import Path

from experiments.dense_store import rtl as dense
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.seven_i2c import run as seven
from tools.assembler import json_bytes
from . import certificate, replay, simulate

EVIDENCE = ROOT/"evidence/E0127-rows-i2c"
ROUTES = ROOT/"evidence/E0126-rows-route/result.json"
STATUS = "PASS_ROWS_I2C_PUBLIC"
EVENTS, RECEIPT = seven.EVENTS, seven.RECEIPT


def sources(gates):
    files = [dense.OLD, seven.EVIDENCE, seven.EVIDENCE.parent/EVENTS]
    if gates:
        files.append(ROUTES)
    files += [ROOT/path for path in (
        "docs/specs/timed-rows.md", "experiments/rows_i2c/run.py", "experiments/rows_i2c/replay.py",
        "experiments/rows_i2c/certificate.py", "experiments/rows_i2c/reference.py",
        "experiments/timed_rows/model.py", "experiments/dense_store/model.py",
        "experiments/seven_i2c/run.py", "tools/od128_sim.py")]
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in files}


def validate(receipt, raw):
    inputs = simulate.inputs()
    gates = "gates" in receipt["backends"]
    expected = dict(cases=1435, events_sha256=sha256(raw).hexdigest())
    names = (*simulate.RTL, "gates") if gates else simulate.RTL
    check(receipt["backends"] == {k: expected for k in names}, "backend or event disagreement")
    check(receipt["simulation_inputs"] == sha256(json_bytes(inputs)).hexdigest(),
          "changed hardware, program, fixture or workload")
    versions = json.loads(seven.EVIDENCE.read_bytes())["versions"]
    check(receipt["versions"] == {k: versions[k] for k in ("iverilog", "verilator", "cocotb-config")},
          "different workbench tools")
    if gates:
        result = json.loads(ROUTES.read_bytes())
        routed = result["routes"][result["selected"]["b1"]]
        check(result["status"] == "PASS_ROWS_ROUTE" and result["production"] == inputs["production"] and
              routed["id"] == 0xb1 and routed["quality"]["status"] == "PASS_MEASURED_CHECKS" and
              routed["sources"] == inputs["hardware"] and
              routed["files"]["nl_v"] == receipt["netlist_sha256"] and
              receipt["cells"] == simulate.cells(), "different route or cell library")
    else:
        check("netlist_sha256" not in receipt and "cells" not in receipt, "unmeasured gate claim")
    return inputs, gates


def reconstruct(folder):
    receipt = json.loads((folder/RECEIPT).read_bytes())
    raw = seven.unpack(folder)
    inputs, gates = validate(receipt, raw)
    return dict(schema="rows-i2c-v1", status=STATUS if gates else "PASS_ROWS_I2C_RTL",
                production=inputs["production"], hardware=inputs["hardware"],
                inputs={**inputs["sources"], **sources(gates)},
                artifacts={n: digest(folder/n) for n in (RECEIPT, EVENTS)},
                versions=receipt["versions"], backends=receipt["backends"],
                netlist_sha256=receipt.get("netlist_sha256"), cells=receipt.get("cells"),
                gate_cases=receipt["backends"]["gates"]["cases"] if gates else 0,
                programs=certificate.programs(), timing=certificate.timing(), observations=replay.analyze(raw))


def replay_audit(folder=EVIDENCE):
    """Check all retained files and rebuild the result without EDA tools."""
    folder = Path(folder)
    data = reconstruct(folder)
    check((folder/"result.json").read_bytes() == json_bytes(data), "E0127 receipt mismatch")
    return data


def verified_run(folder, names):
    record = json.loads((folder/"simulation.json").read_bytes())
    check(record["smoke"] is False and set(record["backends"]) == set(names),
          "smoke or incomplete campaign")
    for name, row in record["backends"].items():
        where = folder/name
        check(digest(where/"events.jsonl") == row["events_sha256"], "changed simulator observations")
        command = json.loads((where/"public.json").read_bytes())
        check(command["status"] == "PASS_COMMAND" and command["returncode"] == 0 and
              command["log_sha256"] == digest(where/"public.log") and
              "COCOTB_TEST_MODULES=test_rows_i2c_public" in command["command"] and
              ("GATES=yes" in command["command"]) == (name == "gates"), "different simulator job")
    return record


def package(simulation, out, *, gates=None):
    rtl = verified_run(simulation, simulate.RTL)
    receipt = dict(simulation_inputs=sha256(json_bytes(rtl["inputs"])).hexdigest(),
                   versions=rtl["versions"], backends=rtl["backends"])
    if gates:
        measured = verified_run(gates, ("gates",))
        check(all(rtl[k] == measured[k] for k in ("versions", "inputs")), "different simulation inputs")
        receipt["backends"].update(measured["backends"])
        receipt.update(cells=measured["cells"], netlist_sha256=measured["netlist_sha256"])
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
    cli.add_argument("--gates", type=Path)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if any((args.simulation, args.out, args.gates)):
        if not args.simulation or not args.out:
            cli.error("packaging needs --simulation and --out")
        data = package(args.simulation, args.out, gates=args.gates)
    else:
        data = replay_audit()
    print(data["status"], data["observations"]["public_events"], "public snapshots")
