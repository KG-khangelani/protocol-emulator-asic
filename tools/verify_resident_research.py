# SPDX-License-Identifier: Apache-2.0
"""Verify the retained resident research locally. Optionally regenerate every software campaign."""
from __future__ import annotations

import argparse
from collections import Counter
from importlib import import_module
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from experiments.protocol_pack.run import digest, fresh_output, run_cmd
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify

EVIDENCE = ROOT / "evidence"
MANIFEST = EVIDENCE / "resident-research.sha256"
# The gate column checks each campaign's own count. The communication benches
# count clocks, the timer banks count device edges. Avoid adding those units.
# Formal columns count prove, cover, passing BMC and expected failing BMC
# receipts within each result, including repeated checks of shared properties.
JOBS = {
    91: ("resident_io", "RESIDENT_IO", 865356, (5, 4, 1, 3)),
    93: ("token_stream", "TOKEN_MONITOR", 96511, (1, 1, 0, 0)),
    94: ("token_reply", "SINGLE_ENDPOINT", 264182, (3, 1, 0, 1)),
    95: ("line_rate", "LINE_RATE", 1996414, (0, 0, 0, 0)),
    97: ("four_op", "FOUR_OPERATION", 356947, (7, 2, 1, 5)),
    99: ("subset_frontier", "SUBSET_FRONTIER", 527426, (6, 2, 1, 4)),
    100: ("spi_aperture", "SPI_APERTURE", 647880, (11, 6, 0, 5)),
    101: ("spi_profiles", "SPI_PROFILES", 1257951, (16, 16, 0, 0)),
    102: ("checked_reply", "CHECKED_REPLY", 393590, (3, 1, 0, 1)),
    103: ("spi_deadline", "SPI_DEADLINE", 252372, (3, 3, 0, 3)),
    104: ("serial_spi", "SERIAL_SPI", 761269, (2, 2, 0, 1)),
    105: ("arrival", "ARRIVAL_WINDOW", 434496, (1, 1, 0, 1)),
    106: ("arrival", "ARRIVAL_EXACT", 1407936, (1, 1, 0, 1)),
    107: ("interleaved", "INTERLEAVED", 552300, (1, 1, 0, 1)),
    109: ("single_tick", "SINGLE_TICK", 217350, (2, 2, 0, 2)),
    110: ("eight_pins", "EIGHT_PINS", 299232, (2, 2, 0, 2)),
    111: ("four_capture", "FOUR_CAPTURE", 1156620, (2, 2, 0, 2)),
    112: ("spi_window", "SPI_WINDOW", 890311, (19, 5, 0, 8)),
    113: ("spi_ceiling", "SPI_CEILING", 399643, (7, 4, 0, 4)),
    117: ("uart_training", "UART_TRAINING", 719691, (12, 2, 0, 3)),
}
ROUTES = {92: "routed_pareto.audit_routes", 96: "routed_pareto.closures",
          98: "four_op.price", 108: "trimmed.price", 114: "held_route.price",
          119: "dense_route.price", 122: "choice_route.price", 126: "rows_route.price"}
GATE_REPLAYS = {119: ("dense_gates.run", "PASS_DENSE_PUBLIC_GATES"),
                122: ("choice_gates.run", "PASS_CHOICE_PUBLIC_GATES"),
                126: ("rows_gates.run", "PASS_ROWS_PUBLIC_GATES")}
# Re-score public recordings or reconstruct a source-bound RTL comparison.
# These suites can retain differences from the production configuration.
PUBLIC = {115: ("seven_i2c.run", "PASS_SEVEN_I2C_PUBLIC"),
          116: ("seven_serial.run", "MEASURED_SEVEN_SERIAL_WITH_UART_DIFFERENCES"),
          118: ("dense_store.run", "PASS_DENSE_STORE_RTL"),
          120: ("byte_reply.run", "PASS_BYTE_REPLY_ALIGNED"),
          121: ("timed_choice.run", "PASS_TIMED_CHOICE_RTL"),
          123: ("center_layout.run", "PASS_CENTER_LAYOUT_A2"),
          124: ("timed_rows.run", "PASS_TIMED_ROWS_RTL"),
          125: ("rows_service.run", "PASS_ROWS_STANDALONE_RTL"),
          127: ("rows_i2c.run", "PASS_ROWS_I2C_PUBLIC"),
          128: ("rows_service.bridge", "PASS_ROWS_BRIDGE_RTL"),
          129: ("compact_i2c.run", "PASS_COMPACT_I2C_PUBLIC"),
          130: ("payload_bound.run", "PASS_B1_PAYLOAD_EXCLUSION"),
          131: ("staged_rows.run", "PASS_STAGED_ROWS_RTL"),
          132: ("payload_exchange.run", "PASS_PAYLOAD_EXCHANGE_RTL")}
MODES = {105: "window", 106: "exact"}
LONG = {105: 166634294, 106: 400008784, 107: 213492560, 109: 600013020, 110: 1050022890,
        111: 1500032400}


def folders():
    locations = {}
    for number in sorted(set(JOBS) | set(ROUTES) | set(PUBLIC)):
        candidates = list(EVIDENCE.glob(f"E{number:04d}-*"))
        check(len(candidates) == 1 and candidates[0].is_dir(), f"missing or ambiguous E{number:04d}")
        folder = candidates[0]
        for name in ("README.md", "result.json"):
            check((folder / name).is_file(), f"incomplete {folder.name}")
        locations[number] = folder
    return locations


def manifest(locations):
    lines = []
    for folder in locations.values():
        for path in sorted(folder.rglob("*"), key=lambda p: p.as_posix()):
            check(path.resolve().is_relative_to(folder.resolve()), "path outside evidence")
            if path.is_file():
                lines.append(digest(path)+"  "+path.relative_to(EVIDENCE).as_posix()+"\n")
    return "".join(lines).encode("utf-8")


def proofs(data):
    if isinstance(data, list):
        for v in data:
            yield from proofs(v)
    if isinstance(data, dict):
        if data.get("mode") in ("prove", "cover", "bmc") and "status" in data:
            yield data["mode"], data["status"]
        for v in data.values():
            yield from proofs(v)


def gate_edges(number, report):
    """Count the primary gate replay. E0113 uses only the extended comparison netlist."""
    if number == 91:
        rows = report["hardware"]["public_replay"]
        check(set(rows) == {"events", "uart", "spi", "pairs"} and
              all({"verilated", "icarus", "gates"} <= set(rows[k]["backends"])
                  for k in ("events", "uart", "spi")) and rows["pairs"]["backends"] == ["verilated"],
              "E0091 backend mismatch")
        return sum(record["edges"] for record in rows.values() if "gates" in record["backends"])
    backend = report.get("digital", report)["backends"]
    if number in LONG:
        first = backend["verilated-short"]
        check(json_bytes(first) == json_bytes(backend["gates-short"]) == json_bytes(backend["icarus-short"]),
              "different terminal observations")
        for length in ("short", "long"):
            trace = backend["verilated-"+length]
            job = report["model"][length]
            check(trace["clocks"] == job["clocks"] and
                  trace["engine_edges"] == job["clocks"]*job.get("lanes", 3) and
                  set(trace.get("captures", trace.get("observations", {}))) == set(job["cases"]),
                  "incomplete capture campaign")
        check(backend["verilated-long"]["engine_edges"] == LONG[number], "short RTL horizon")
        return first["engine_edges"]
    gate = backend["gates"]
    check(gate == backend["icarus"], "gate and RTL replay sizes differ")
    if number == 113:
        check(report["digital"]["core"] == "E0072" and gate == backend["verilated"]
              and set(gate) == {"hold", "loose"}, "wrong extended core comparison")
    if number == 112:
        check(gate == backend["verilated"] and
              backend["extension"] == backend["extension_gates"] and
              backend["four"] == backend["four_gates"] and
              sum(backend["extension_gates"].values()) == 505174 and
              sum(backend["four_gates"].values()) == 342254, "incomplete SPI window comparison")
    if isinstance(gate, int):
        check(gate == backend["verilated"] == backend["gpio5"] and
              backend["exhaustive_rtl"] == {94: 370241378, 102: 370188486}[number],
              "incomplete reply qualification")
        if number == 102:
            faults = report["digital"]["faults"]
            check(faults == {k: 129532 for k in ("gates", "gpio5", "icarus", "verilated")},
                  "incomplete fault comparison")
            return gate+faults["gates"]
        return gate
    check(all(value > 0 and backend["verilated"][key] == value for key, value in gate.items()),
          "missing RTL stimulus")
    if number == 104:
        check(backend["min7"] == gate, "incomplete alternate implementation")
    if number == 117:
        reduced = {k: gate[k] for k in ("split", "six", "tight")}
        check(gate == backend["verilated"] and backend["min7"] == reduced and
              sum(reduced.values()) == 358898, "incomplete paired training and SPI replay")
    return sum(gate.values())


def digital(number, path, production):
    module, status, count, tally = JOBS[number]
    runner = import_module("experiments."+module+".run")
    src = runner.catalog if number == 101 else runner
    target = src.EVIDENCE[MODES[number]] if number in MODES else src.EVIDENCE
    report = json.loads(path.read_bytes())
    check(target == path and report["inputs"] == src.sources() and report["production"] == production,
          f"source or production drift in E{number:04d}")
    check(report["status"] == "PASS_"+status+"_DIGITAL" and gate_edges(number, report) == count,
          f"incorrect digital evidence E{number:04d}")
    expected = Counter(dict(zip((("prove", "PASS"), ("cover", "PASS"),
                                 ("bmc", "PASS"), ("bmc", "FAIL")), tally)))
    check(Counter(proofs(report)) == expected, f"formal verdict drift E{number:04d}")
    if number in (112, 113, 117):
        runner.audit(report)
    if number == 95:
        check(runner.check_timing(path.parent / "timing", production) == report["block_sta"] and
              {k: v["status"] for k, v in report["proofs"].items()} ==
              {"thomas": "PASS", "ethernet": "PASS", "delayed": "FAIL"}
              and report["proofs"]["delayed"]["step"] == 27, "line-rate control drift")
    return count


def audit():
    from experiments.eight_pins import forks
    from experiments.four_capture import period
    locations = folders()
    production = verify()
    check(len(production["files_sha256"]) == 20, "wrong production lock")
    sealed = MANIFEST.read_bytes()
    check(sealed == manifest(locations), "evidence manifest drift")
    for n, folder in locations.items():
        path = folder / "result.json"
        if n in JOBS:
            digital(n, path, production)
        elif n in PUBLIC:
            name, verdict = PUBLIC[n]
            measured = import_module("experiments."+name).replay_audit(folder)
            check(path.read_bytes() == json_bytes(measured) and measured["status"] == verdict,
                  "public comparison drift "+folder.name)
        else:
            module = import_module("experiments."+ROUTES[n])
            measured = module.replay_audit(folder)
            check(path.read_bytes() == json_bytes(measured), "different physical audit "+folder.name)
            if n != 92:
                check(measured["status"] == {96: "PASS_REPAIRED_ROUTES", 98: "PASS_MINIMUM_ROUTES",
                                              108: "PASS_CONSTANT_STATE",
                                              114: "PASS_HELD_ROUTE",
                                              119: "PASS_DENSE_ROUTES",
                                              122: "PASS_CHOICE_ROUTE",
                                              126: "PASS_ROWS_ROUTE"}[n], "incomplete routes")
            if n in GATE_REPLAYS:
                name, verdict = GATE_REPLAYS[n]
                gates = import_module("experiments."+name).replay_audit(folder)
                check(gates["status"] == verdict and json_bytes(gates) == (folder / "gates.json").read_bytes(),
                      "different functional gate replay "+folder.name)
        print("verified", folder.name, flush=True)
    cross = json.loads((locations[102] / "crosscheck.json").read_bytes())
    check(cross["status"] == "PASS_TOKEN_CROSSCHECK_MODEL" and
          cross["production_profile_sha256"] == production["profile_sha256"] and
          all(digest(ROOT / name) == value for name, value in cross["inputs"].items()), "crosscheck drift")
    forks.audit(json.loads(forks.RECORD.read_bytes()), production)
    period.audit(json.loads(period.RECORD.read_bytes()), production)
    check(verify() == production and manifest(locations) == sealed == MANIFEST.read_bytes(), "audit input drift")
    print("PASS_RESIDENT_RESEARCH_RECEIPTS", len(JOBS), "digital campaigns", len(ROUTES), "route audits",
          len(PUBLIC), "public comparisons")


def replay(folder):
    """Regenerate the software inputs and models. This cannot replace an EDA rerun."""
    out = fresh_output(folder)
    for n, (package, status, _, _) in JOBS.items():
        name = f"E{n:04d}"
        dest = out / name
        cmd = [sys.executable, "-B", "-m", "experiments."+package+".run", "--out", str(dest), "--compare"]
        if n in MODES:
            cmd += ["--mode", MODES[n]]
        if n == 95:
            cmd += ["--timing", str(EVIDENCE / "E0095-manchester-pipeline/timing")]
        print("replaying", name, package, flush=True)
        run_cmd(cmd, out, name, 3600)
        check(json.loads((dest / "result.json").read_bytes())["status"] == "PASS_"+status+"_MODEL",
              "missing replay "+name)
    comparison = EVIDENCE / "E0102-checked-reply/crosscheck.json"
    run_cmd([sys.executable, "-B", "-m", "experiments.token_crosscheck", "--monitor", str(out / "E0093"),
             "--endpoint", str(out / "E0094"), "--out", str(out / "crosscheck"),
             "--compare", str(comparison)], out, "crosscheck", 3600)
    check((out / "crosscheck/result.json").read_bytes() == comparison.read_bytes(), "crosscheck mismatch")
    print("PASS_RESIDENT_RESEARCH_MODELS", len(JOBS), "campaigns and token crosscheck", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, help="also regenerate models in a fresh directory under build/")
    args = parser.parse_args()
    audit()
    if args.replay is not None:
        replay(args.replay)
        audit()
