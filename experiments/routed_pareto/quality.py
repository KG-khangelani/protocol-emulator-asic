# SPDX-License-Identifier: Apache-2.0
"""Decode measured LibreLane metrics. No defaults for missing observations."""
from __future__ import annotations

import math
import re

CORNERS = ("nom_fast_1p32V_m40C", "nom_slow_1p08V_125C", "nom_typ_1p20V_25C")
RULES = ("slew", "cap", "fanout")
COUNTS = {
    "route": "route__drc_errors", "lvs": "design__lvs_error__count",
    "antenna": "route__antenna_violation__count", "nets": "antenna__violating__nets",
    "pins": "antenna__violating__pins", "grid": "design__power_grid_violation__count",
    "vpwr": "design__power_grid_violation__count__net:VPWR",
    "vgnd": "design__power_grid_violation__count__net:VGND",
    "unannotated_filtered": "timing__unannotated_net_filtered__count",
}
CORNER_COUNTS = {
    **{key: f"design__max_{key}_violation__count" for key in RULES},
    **{key: f"timing__{key}_vio__count" for key in ("setup", "hold")},
}


def metric(raw, name, *, count=True):
    value = raw.get(name)
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"missing or invalid physical measurement {name}")
    if count and (value < 0 or value != int(value)):
        raise ValueError(f"invalid count {name}")
    return int(value) if count else value


def quality(raw, *, drc="klayout"):
    if drc not in ("klayout", "magic"):
        raise ValueError("unrecognized layout checker")
    common = {k: metric(raw, name) for k, name in COUNTS.items()}
    for tool in ("klayout", "magic"):
        name = f"{tool}__drc_error__count"
        if tool == drc or name in raw:
            common[tool] = metric(raw, name)
    corners = {}
    for key in CORNERS:
        tail = "__corner:" + key
        values = {k: metric(raw, name + tail) for k, name in CORNER_COUNTS.items()}
        for check in ("setup", "hold"):
            values[check+"_ns"] = metric(raw, f"timing__{check}__ws{tail}", count=False)
        corners[key] = values
    worst = {k: metric(raw, name) for k, name in CORNER_COUNTS.items()}
    for k, number in worst.items():
        if number != max(row[k] for row in corners.values()):
            raise ValueError(f"inconsistent aggregate {k} count")
    ok = (not any(common.values()) and not any(worst.values()) and
          all(min(row["setup_ns"], row["hold_ns"]) >= 0 for row in corners.values()))
    return dict(status="PASS_MEASURED_CHECKS" if ok else "FAIL_MEASURED_CHECKS",
                checks=common, worst=worst, corners=corners)


def violations(report: str, corner: dict) -> list[str]:
    """Cross-check machine metrics against the per-pin STA section and totals."""
    for k in RULES:
        totals = re.findall(rf"^max {k} violation count\s+(\d+)\s*$", report, flags=re.M)
        if totals != [str(corner[k])]:
            raise ValueError(f"{k} report and metrics disagree")
    by_rule = {"max slew": "slew", "max capacitance": "cap", "max fanout": "fanout"}
    active = None
    counts = dict.fromkeys(RULES, 0)
    rows = []
    for line in report.splitlines():
        if line.strip() in by_rule:
            active = by_rule[line.strip()]
        elif line.startswith("==="):
            active = None
        if "(VIOLATED)" in line:
            if active is None:
                raise ValueError("unclassified physical violation")
            fields = line.split()
            if len(fields) != (4 if active == "fanout" else 5) or fields[-1] != "(VIOLATED)":
                raise ValueError("invalid pin violation row")
            limit, actual = map(float, fields[1:3])
            slack = limit - actual if active == "fanout" else float(fields[3])
            if (not all(map(math.isfinite, (limit, actual, slack))) or slack >= 0
                    or abs(limit - actual - slack) > 2e-6):
                raise ValueError("inconsistent pin slack")
            counts[active] += 1
            rows.append(active + " " + " ".join(line.split()))
    if any(counts[k] != corner[k] for k in RULES):
        raise ValueError("pin list and metrics disagree")
    return rows
