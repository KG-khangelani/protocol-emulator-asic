# SPDX-License-Identifier: Apache-2.0
"""Package the public observations or replay their qualification without HDL tools."""
from __future__ import annotations

import argparse
from dataclasses import replace
from hashlib import sha256
import json
import lzma
from pathlib import Path

from experiments.i2c.general_programs import GeneralInstruction, encode, image
from experiments.protocol_pack.run import digest, fresh_output
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from . import align, proof, replay, simulate
from .cases import CLASSES, ROOT, cases, images, removed

EVIDENCE = ROOT/"evidence/E0115-seven-i2c/result.json"
EVENTS = "events.jsonl.xz"
RECEIPT = "measurements.json"


def sources():
    """Include the public fixture, supporting encoder and replay dependencies."""
    files = ("experiments/seven_i2c/run.py", "experiments/seven_i2c/replay.py",
             "experiments/i2c/general_programs.py", "experiments/i2c/baseline_programs.py",
             "experiments/protocol_pack/__init__.py", "experiments/four_op/programs.py",
             "experiments/four_op/subset.py", "experiments/resident_io/firmware.py",
             "experiments/resident_io/certificates.py", "experiments/resident_io/serial.py",
             "experiments/resident_io/build.py", "tools/event_program.py",
             "experiments/spi_phase/phase_programs.py", "tools/m1_contract_model.py",
             "tools/spi_phase_reference.py", "tools/spi_mode0_oracle.py", "tools/od128_sim.py")
    return {k: digest(ROOT/k) for k in files}


def translation(kind):
    """Independently lower the hand-encoded G2 image, including branch relocation."""
    code, _, _ = image(kind, 0x52, 0x96)
    steps = [i for i, w in enumerate(code) if w.opcode == "SHIFT_STEP"]
    check(len(steps) == int(kind != "write"), "unexpected number of RX sites")
    converted = []
    for i, w in enumerate(code):
        if i in steps:
            converted.extend((replace(w, opcode="DRIVE"), GeneralInstruction(
                "SAMPLE", tx_pin=w.tx_pin, rx_pin=w.rx_pin, msb_first=w.msb_first)))
        elif i+1 in steps:
            check(w.opcode == "WAIT" and w.count == 240, "changed receive hold")
            converted.append(replace(w, count=239))
        elif w.jump is not None and any(i0 < w.jump for i0 in steps):
            converted.append(replace(w, jump=w.jump+1))
        elif w.opcode == "LOOP" and any(i < i0 <= i+w.length for i0 in steps):
            converted.append(replace(w, length=w.length+1))
        else:
            converted.append(w)
    return [f"{encode(w):08x}" for w in converted]


def unpack(folder):
    """One complete XZ stream. Reject excess compressed or decompressed data."""
    path = folder/EVENTS
    check(0 < path.stat().st_size <= 1024*1024, "event archive size")
    reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=64*1024*1024)
    raw = reader.decompress(path.read_bytes(), max_length=32*1024*1024)
    check(reader.eof and not reader.unused_data, "incomplete or oversized event archive")
    return raw


def validate(receipt, raw):
    """Cross-check three measured workloads and the formal jobs against current inputs."""
    sim = simulate.inputs()
    formal = proof.manifest()
    timing = align.manifest()
    check(sha256(json_bytes(sim)).hexdigest() == receipt["simulation_inputs"] and
          sha256(json_bytes(formal)).hexdigest() == receipt["proof_inputs"] and
          sha256(json_bytes(timing)).hexdigest() == receipt["alignment_inputs"] and
          timing["engine_sha256"] == formal["engine_sha256"] == sim["engine_sha256"],
          "changed hardware or proof inputs")
    rows = receipt["backends"]
    check(set(rows) == set(simulate.BACKENDS), "missing backend")
    expected = dict(cases=1183, events_sha256=sha256(raw).hexdigest(),
                    faults={op: [[0xe0, 0, 0]]*3 for op in removed()})
    check(all(r == expected for r in rows.values()), "backend disagreement")
    check(receipt["checks"] == {
        "prove": dict(status="PASS", mode="prove", engine="smtbmc bitwuzla", depth=5),
        "read": dict(status="PASS", mode="prove", engine="smtbmc bitwuzla", depth=5),
        "write_read": dict(status="PASS", mode="prove", engine="smtbmc bitwuzla", depth=5),
        "bmc": dict(status="FAIL", mode="bmc", engine="btor btormc", depth=5, counterexample_step=2),
        "cover": dict(status="PASS", mode="cover", engine="btor btormc", depth=23, reached_steps=[3, 5, 17])
    }, "unexpected formal result")
    check(set(receipt["versions"]) == {"sby", "yosys", "btormc", "bitwuzla",
          "iverilog", "verilator", "cocotb-config"} and all(receipt["versions"].values()), "tool versions")
    return sim, formal, timing


def replay_audit(folder):
    """Recompute the complete result from the pinned sources, receipts and pin changes."""
    folder = Path(folder)
    receipt = json.loads((folder/RECEIPT).read_bytes())
    raw = unpack(folder)
    sim, formal, timing = validate(receipt, raw)
    for k, v in images().items():
        check(v["words"] == translation(k), "hand-encoded G2 translation disagrees")
    check(all(proof.accepts(w) for case in cases() for w in case.load()[0]),
          "bus test outside the formal decoder restriction")
    observations = replay.analyze(raw)
    check(observations["cases"] == {"matrix": 1160, "extra": 23} and
          observations["accepted"] == {"matrix": 1154, "extra": 16}, "campaign totals")
    return dict(
        schema="seven-i2c-v1", status="PASS_SEVEN_I2C_PUBLIC",
        production=sim["production"],
        inputs={**sim["sources"], **formal["sources"], **timing["sources"], **sources()},
        artifacts={n: digest(folder/n) for n in (RECEIPT, EVENTS)}, cells=sim["cells"],
        engine=simulate.KEY, engine_sha256=sim["engine_sha256"], netlist_sha256=sim["netlist_sha256"],
        monitor_sha256=formal["monitor_sha256"], tables=timing["tables"], classes=sorted(CLASSES),
        programs={k: dict(words=len(v["words"]), binary_sha256=v["binary_sha256"])
                  for k, v in images().items()}, removed=removed(),
        versions=receipt["versions"], checks=receipt["checks"], backends=receipt["backends"],
        gate_cases=receipt["backends"]["gates"]["cases"], observations=observations)


def package(simulation, formal, alignment, out):
    out = fresh_output(out)
    sim = json.loads((simulation/"simulation.json").read_bytes())
    facts = json.loads((formal/"formal.json").read_bytes())
    timing = json.loads((alignment/"alignment.json").read_bytes())
    check(not sim["smoke"], "cannot archive a smoke test")
    for k, receipt in sim["backends"].items():
        check(digest(simulation/k/"events.jsonl") == receipt["events_sha256"] and
              json.loads((simulation/k/"removed.json").read_bytes()) == receipt["faults"],
              "measurement changed after run")
    raw = (simulation/"icarus/events.jsonl").read_bytes()
    check(timing["versions"] == {k: facts["versions"][k] for k in ("sby", "yosys", "bitwuzla")},
          "different alignment tools")
    receipt = dict(simulation_inputs=sha256(json_bytes(sim["inputs"])).hexdigest(),
                   proof_inputs=sha256(json_bytes(facts["inputs"])).hexdigest(),
                   alignment_inputs=sha256(json_bytes(timing["inputs"])).hexdigest(),
                   checks={**facts["checks"], **timing["checks"]}, backends=sim["backends"],
                   versions={**sim["versions"], **facts["versions"]})
    (out/RECEIPT).write_bytes(json_bytes(receipt))
    (out/EVENTS).write_bytes(lzma.compress(raw))
    result = replay_audit(out)
    (out/"result.json").write_bytes(json_bytes(result))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--simulation", type=Path)
    cli.add_argument("--formal", type=Path)
    cli.add_argument("--alignment", type=Path)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if any((args.simulation, args.formal, args.alignment, args.out)):
        if not all((args.simulation, args.formal, args.alignment, args.out)):
            cli.error("packaging needs --simulation, --formal, --alignment and --out")
        record = package(args.simulation, args.formal, args.alignment, args.out)
    else:
        record = replay_audit(EVIDENCE.parent)
        check(record == json.loads(EVIDENCE.read_bytes()), "E0115 result drift")
    print(record["status"])
