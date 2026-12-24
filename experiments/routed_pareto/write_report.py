# SPDX-License-Identifier: Apache-2.0
"""Summarize measured route results without guessing missing signoff data."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E74 = ROOT / "evidence/E0074-postroute-silicon-characterization/result.json"
E75 = ROOT / "evidence/E0075-routed-cmos5l-pareto/result.json"
GL = ROOT / "evidence/E0075-routed-cmos5l-pareto/gl_verification.json"
README = ROOT / "build/routed_pareto/comparison.md"
REFERENCE = "v0.1.0-submitted"


def describe_gl(key, design, gl):
    result = gl.get("variants", {}).get(key)
    if not result:
        return "See E0047" if key == REFERENCE else "Unavailable"
    if (gl.get("status") != "PASS_ROUTED_GATE_LEVEL_NETLIST_VERIFICATION"
            or result.get("routed_netlist_sha256") != design["inputs_sha256"]["nl_v"]
            or type(result.get("cases_passed")) is not int or result["cases_passed"] < 1
            or not isinstance(result.get("results"), dict) or len(result["results"]) != result["cases_passed"]):
        return "Unverified"
    return f"{result['cases_passed']} passed"


def render(data, gl):
    ref = data[REFERENCE]["flow_metrics"]
    rows = []
    for key, design in data.items():
        fm = design["flow_metrics"]
        corners = design["corners"]
        slow = corners["nom_slow_1p08V_125C"]
        typ = corners["nom_typ_1p20V_25C"]
        fast = corners["nom_fast_1p32V_m40C"]
        p50 = next(p for p in typ["power_sweep"] if abs(p["freq_mhz"] - 50) < 0.1)
        checks = design.get("quality", {}).get("checks", {})
        worst = design.get("quality", {}).get("worst", {})
        drc = " / ".join(str(checks.get(k, "?")) for k in ("route", "klayout", "lvs"))
        rules = " / ".join(str(worst.get(k, "?")) for k in ("slew", "cap", "fanout"))
        status = design.get("quality", {}).get("status", "See E0047" if key == REFERENCE else "Unknown")

        def quantity(k, scale=1):
            delta = 100*(fm[k]/ref[k] - 1)
            return f"{fm[k]/scale:,.2f} ({delta:+.2f}%)"

        def speed(corner):
            return (f"{corner['fmax_full_chip']['fmax_mhz']:.2f} MHz "
                    f"({corner['baseline_20ns']['setup_worst_slack_ns']:+.4f} ns)")

        row = [key, str(design.get("sequential_cell_count", "?")),
               quantity("stdcell_area_um2"), quantity("total_active_area_um2"),
               quantity("routed_wirelength_um", 1000), speed(slow), speed(typ),
               f"{fast['hold_max_clock_uncertainty_ns']:.3f} ns", f"{p50['total_mw']:.3f} mW",
               drc, rules, status, describe_gl(key, design, gl)]
        rows.append("| " + " | ".join(row) + " |")
    lines = [
        "# E0075 — Routed SG13CMOS5L comparison",
        "",
        "The table compares each implementation with the submitted design at 20 ns.",
        "Question marks denote missing measurements. Electrical counts are maxima across corners.",
        "The listed speeds and power are post-route estimates. Gate replay checks functional behavior.",
        "",
        "| Variant | FFs | Cells (µm²) | Active (µm²) | Wire (mm) | Slow | Typical | Fast hold limit | Typical power | Route / KLayout / LVS | Slew / cap / fanout | Measured checks | Gate replay |",
        "|" + "---|"*13,
        *rows,
        "",
        "The local variants omit Magic DRC. See E0092 for the retrospective audit of the original routes.",
    ]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--results", type=Path, default=E75)
    cli.add_argument("--gl", type=Path, default=GL)
    cli.add_argument("--out", type=Path, default=README)
    args = cli.parse_args(argv)
    data = json.loads(args.results.read_bytes())
    if E74.exists():
        data[REFERENCE] = json.loads(E74.read_bytes())
    gl = json.loads(args.gl.read_bytes()) if args.gl.exists() else {}
    report = render(data, gl)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(report.encode("utf-8"))
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
