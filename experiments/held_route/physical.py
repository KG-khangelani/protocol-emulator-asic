# SPDX-License-Identifier: Apache-2.0
"""Cross-check the held layout against raw slack, annotation and antenna reports."""
from __future__ import annotations

import json
import re

from experiments.four_op import price as reference
from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from experiments.routed_pareto import closures
from experiments.routed_pareto.audit_routes import CORNERS, load
from experiments.routed_pareto.quality import metric
from experiments.routed_pareto.route_records import capture
from . import qualify, route

REPORTS = {"ws": "Worst Slack", "tns": "Total Negative Slack"}
PATHS = {"setup": "max", "hold": "min"}


def collect(folder):
    folder, gate, checked = qualify.design(folder)
    data = capture(folder, checked["engine"])
    run = folder / "src/runs/routed"
    resolved = load(run / "resolved.json")
    data["resolved"] = {k: resolved[k] for k in closures.settings(route.NAME)}
    before, after, report = closures.native_stage(run)
    data.update(variant=route.NAME, plan="plain", native=report,
                steps=[int(p.name.split("-")[0]) for p in (before, after)])
    sta = closures.stage(run, "openroad-stapostpnr")
    data["slacks"] = {
        corner: {f"{stat}.{side}": (sta / corner / f"{stat}.{side}.rpt").read_bytes().decode()
                 for stat in REPORTS for side in PATHS.values()}
        for corner in CORNERS}
    data["annotations"] = {k: (sta / k / "filter_unannotated.log").read_bytes().decode() for k in CORNERS}
    data["loads"] = [line.strip() for line in gate.read_bytes().decode().splitlines()
                     if re.search(r"\bclkload\d+\b", line)]
    logs = {"global": closures.stage(run, "openroad-repairantennas") /
            "1-openroad-diodeinsertion/openroad-diodeinsertion.log",
            "detailed": closures.stage(run, "openroad-detailedrouting") / "openroad-detailedrouting.log"}
    data["antennas"] = {
        k: [line for line in p.read_bytes().decode().splitlines()
            if line.startswith(("[INFO GRT-0012]", "[INFO GRT-0015]", "[INFO ANT-0001]", "[INFO ANT-0002]"))]
        for k, p in logs.items()}
    check(digest(gate) == data["files"]["nl_v"] == checked["files"]["nl_v"], "changed layout")
    return data


def cross_check(data, row):
    """Reconcile the STA reports and account for every driver discarded by the filter."""
    raw = json.loads(data["metrics"])
    outputs = []
    for line in data["loads"]:
        match = re.fullmatch(r"sg13cmos5l_(inv|buf)_\d+ (clkload\d+) \(\.A\(clknet_\w+\)\);", line)
        check(match, "unexpected clock load connection")
        outputs.append(match[2]+("/Y" if match[1] == "inv" else "/X"))
    check(len(outputs) == len(set(outputs)) == row["unannotated_before_filter"], "missing clock loads")
    check(set(data["slacks"]) == set(data["annotations"]) == set(CORNERS), "different STA corners")
    for corner in CORNERS:
        for side, limit in PATHS.items():
            for stat, label in REPORTS.items():
                lines = data["slacks"][corner][stat+"."+limit].splitlines()
                lines = [v for v in lines if v and not v.startswith("=")]
                check(len(lines) == 2 and lines[0] == f"{label} ({side.title()})" and
                      lines[1].startswith(corner+": "), "wrong slack report")
                value = metric(raw, f"timing__{side}__{stat}__corner:{corner}", count=False)
                check(float(lines[1].split(": ")[1]) == value and (stat == "ws" or value == 0),
                      "inconsistent or negative total slack")
        log = data["annotations"][corner]
        before, _, after = log.partition("Reported nets:\n")
        check(f"Found {len(outputs)} unannotated drivers." in before and
              "Found 0 partially unannotated drivers." in before and
              sorted(re.findall(r"' (\w+/\w+)\\n'", before)) == sorted(outputs) and
              sorted(re.findall(r"'(\w+/\w+)'", after)) == sorted(outputs) and
              after.rstrip().endswith("Filtered nets:\n[]\ndone"), "unexplained STA omission")
    counts = {}
    for stage, marker in (("global", "[INFO GRT-0012] Found "), ("detailed", "[INFO ANT-0002] Found ")):
        lines = data["antennas"][stage]
        check(any(line.startswith(marker) for line in lines), "missing antenna stage")
        counts[stage] = sum(int(n) for n in re.findall(r"Inserted (\d+) diodes?\.", "\n".join(lines)))
    check(sum(counts.values()) == row["antenna_diodes"] and data["antennas"]["detailed"][-2:] ==
          ["[INFO ANT-0002] Found 0 net violations.", "[INFO ANT-0001] Found 0 pin violations."],
          "antenna repair and netlist disagree")
    return counts


def assess(data):
    row = reference.physical(data, variant=route)
    check(row["quality"]["status"] == "PASS_MEASURED_CHECKS" and not data["fanout"],
          "failed physical checks")
    row.update(diode_insertions=cross_check(data, row), open_clock_loads=len(data["loads"]))
    return row
