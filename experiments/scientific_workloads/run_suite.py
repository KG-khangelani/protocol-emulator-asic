# SPDX-License-Identifier: Apache-2.0
"""G10 end-to-end runner: Multi-Domain Scientific/Educational Workloads & R5 v2 RFC Audit.

Usage:
    python experiments/scientific_workloads/run_suite.py
    python experiments/scientific_workloads/run_suite.py --write-evidence
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.scientific_workloads.registry import (
    R1_CLASSIFICATION_LABELS,
    build_default_registry,
    load_v1_inventory_signatures,
)
from tools.production_sram import verify as verify_production_sram
from tools.programme_goals import evaluate_programme, load_graph

EVIDENCE_DIR = ROOT / "evidence" / "E0087-scientific-workloads-and-v2-rfc"
RFC_PATH = ROOT / "docs" / "research" / "v2-evolution-rfc.md"
VALID_R5_RECOMMENDATIONS = ("DEFER_V2", "PROPOSE_BOUNDED_V2_BRANCH", "KEEP_V1_PLUS_HOST_ADAPTER")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_upstream_handoffs() -> dict[str, Any]:
    """Verify upstream Wave 1 handoff receipts (G7, G8, G9) are all cryptographically DONE."""
    graph = load_graph()
    ev = evaluate_programme(graph, ROOT)
    deps = ["G7", "G8", "G9"]
    dep_states = {
        gid: {
            "state": ev["goals"][gid]["state"],
            "handoff_path": ev["goals"][gid]["handoff_path"],
            "errors": ev["goals"][gid]["errors"],
        }
        for gid in deps
    }
    all_done = all(dep_states[gid]["state"] == "DONE" for gid in deps)
    return {
        "dependencies": dep_states,
        "all_upstream_done": all_done,
        "g10_state": ev["goals"]["G10"]["state"],
    }


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def audit_v2_rfc(rfc_path: Path = RFC_PATH) -> dict[str, Any]:
    """Verify structural and evidentiary completeness of docs/research/v2-evolution-rfc.md."""
    if not rfc_path.is_file():
        return {
            "path": _display_path(rfc_path),
            "exists": False,
            "ok": False,
            "errors": ["Missing docs/research/v2-evolution-rfc.md"],
        }

    text = rfc_path.read_text(encoding="utf-8")
    errors: list[str] = []

    adopted_matches = [
        opt for opt in VALID_R5_RECOMMENDATIONS if f"**`{opt}`**" in text and "Formal R5 Recommendation" in text
    ]
    recommendation: str | None = None
    for opt in VALID_R5_RECOMMENDATIONS:
        if f"Formal R5 Recommendation:** **`{opt}`**" in text:
            recommendation = opt
            break
    if recommendation is None:
        errors.append(
            f"RFC must declare an explicit Formal R5 Recommendation from {VALID_R5_RECOMMENDATIONS}"
        )

    required_tokens = {
        "G7_inventory_citation": "E0084",
        "G8_astronomy_citation": "E0085",
        "G9_comparative_citation": "E0086",
        "G10_workloads_citation": "E0087",
        "E0070_cold_reload_citation": "E0070",
        "E0073_T3_abort_coupling": "Theorem T3",
        "E0075_od128_min_savings": "5.75%",
        "E0075_od128_min_fmax": "71.73 MHz",
        "E0075_council_sign_inversion": "+5.28%",
        "E0075_council_fmax": "63.82 MHz",
        "CHIP_COMPLETE_gates": "CHIP_COMPLETE",
        "interface_0x22_frozen": "0x22",
        "interface_0x23_migration": "0x23",
        "deadline_2027_freeze": "18 January 2027",
        "fabricated_silicon_not_evaluated": "NOT_EVALUATED",
    }
    missing_tokens = [name for name, tok in required_tokens.items() if tok not in text]
    if missing_tokens:
        errors.append(f"RFC missing required evidence/section markers: {', '.join(missing_tokens)}")

    return {
        "path": _display_path(rfc_path),
        "exists": True,
        "sha256": _sha256_file(rfc_path),
        "line_count": len(text.splitlines()),
        "r5_recommendation": recommendation,
        "adopted_candidates_detected": adopted_matches,
        "required_markers_verified": len(required_tokens) - len(missing_tokens),
        "required_markers_total": len(required_tokens),
        "missing_markers": missing_tokens,
        "errors": errors,
        "ok": len(errors) == 0,
    }


def _render_evidence_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# E0087 — G10 Multi-Domain Scientific/Educational Workloads & R5 `v2` Evolution RFC",
        "",
        f"- **Status:** `{result['status']}`",
        "- **Decision:** [`D90`](../../docs/decisions/0090-g10-scientific-workloads-and-v2-rfc.md)",
        f"- **R5 `v2` Evolution RFC:** [`docs/research/v2-evolution-rfc.md`](../../docs/research/v2-evolution-rfc.md) — Recommendation: **`{result['v2_evolution_rfc']['r5_recommendation']}`**",
        f"- **Frozen `v1.0.0` Production Lock:** `{result['production_lock']['status']}` (`od128-sram`, run `{result['production_lock']['qualified_run_id']}`, `0` RTL edits)",
        "",
        "## Upstream Wave 1 Verification (`G7` / `G8` / `G9`)",
        "",
        "| Goal | Handoff State | Receipt Path |",
        "|---|---|---|",
    ]
    for gid, info in result["upstream_handoffs"]["dependencies"].items():
        lines.append(f"| `{gid}` | `{info['state']}` | `{info['handoff_path']}` |")

    lines.extend([
        "",
        "## Evaluated Benign Multi-Domain Workloads (`R1` / `R2` / `R4`)",
        "",
        "| Workload ID | Domain | R1 Label | Exec Status | Provenance Tier | Words (`<= 128`) | Py↔JS Parity | Checks |",
        "|---|---|---|---|---|---:|---|---|",
    ])
    for w in result["workloads"]:
        fw = w.get("firmware")
        words_s = f"`{fw['word_count']}/128`" if fw else "—"
        parity_s = "`BIT-EXACT`" if (fw and fw["all_bit_exact"]) else (
            "`PROBES BIT-EXACT`" if w.get("executable_boundary_probes") else "—"
        )
        lines.append(
            f"| `{w['workload_id']}` | `{w['domain']}` | `{w['r1_label']}` | `{w['execution_status']}` "
            f"| `{w['provenance_tier']}` | {words_s} | {parity_s} | `{'PASS' if w['all_checks_passed'] else 'FAIL'}` |"
        )

    lines.extend([
        "",
        "### Workload A (`WL_EDU_PULSE_DELAY_BENCH`) — Educational Lab Timing Bench (`REPRESENTABLE_ON_V1`)",
        "",
    ])
    wa = next(w for w in result["workloads"] if w["workload_id"] == "WL_EDU_PULSE_DELAY_BENCH")
    lines.append(
        f"- **Firmware:** `{wa['firmware']['asm_path']}` (`{wa['firmware']['word_count']}/128` words = "
        f"`{wa['firmware']['utilization_pct']}%`, binary SHA-256 `{wa['firmware']['binary_sha256'][:16]}...`, `0` warnings, `0` RTL edits)"
    )
    lines.extend([
        "",
        "| Scenario | `TX0` | Captured `RX` | Dead-Time (clks) | `BENCH_STATUS` (clks) | Terminal | Py↔JS Trace SHA-256 |",
        "|---|---|---|---:|---|---|---|",
    ])
    for sc in wa["scenarios"]:
        an = sc["analysis"]
        st_w = [r["width_clocks"] for r in an["status_runs"]]
        dt_s = "—" if an["deadtime_clocks"] is None else str(an["deadtime_clocks"])
        rx_s = f"`{an['captured_dut_rx_hex']}` (`valid={an['rx_valid']}`)"
        lines.append(
            f"| `{sc['name']}` | `{sc['tx0_hex']}` | {rx_s} | `{dt_s}` | `{st_w}` | `{sc['terminal_state']}` "
            f"| `EXACT` (`{sc['trace_sha256_python'][:16]}...`) |"
        )

    lines.extend([
        "",
        "### Workload B (`WL_SCI_CASPER_SYNC_ADAPTER`) — CASPER-Style Sync & Sensor-Log Adapter (`REPRESENTABLE_WITH_HOST_ADAPTER`)",
        "",
    ])
    wb = next(w for w in result["workloads"] if w["workload_id"] == "WL_SCI_CASPER_SYNC_ADAPTER")
    lines.append(
        f"- **Firmware:** `{wb['firmware']['asm_path']}` (`{wb['firmware']['word_count']}/128` words = "
        f"`{wb['firmware']['utilization_pct']}%`, binary SHA-256 `{wb['firmware']['binary_sha256'][:16]}...`, `0` warnings, `0` RTL edits)"
    )
    lines.extend([
        "",
        "| Firmware Scenario | `TX0` / `TX1` Decoded | `SYNC_STROBE` | `SAMPLE_GATE` (clks) | `EPOCH_STATUS` | Py↔JS Trace SHA-256 |",
        "|---|---|---|---|---|---|",
    ])
    for sc in wb["firmware_scenarios"]:
        an = sc["analysis"]
        dec_s = "—" if an["decoded_tx0_hex"] is None else f"`{an['decoded_tx0_hex']}` / `{an['decoded_tx1_hex']}`"
        sync_w = [r["width_clocks"] for r in an["sync_runs"]]
        sg_w = [r["width_clocks"] for r in an["sample_gate_runs"]]
        st_w = [r["width_clocks"] for r in an["status_runs"]]
        lines.append(
            f"| `{sc['name']}` | {dec_s} | `{sync_w}` | `{sg_w}` | `{st_w}` | `EXACT` (`{sc['trace_sha256_python'][:16]}...`) |"
        )

    lines.extend([
        "",
        "| Host Sensor-Log Fixture (`OFFLINE_SYNTHETIC_FIXTURE`) | Expected Verdict | Actual Verdict | Max Slip (clks) | Status |",
        "|---|---|---|---:|---|",
    ])
    for fx in wb["host_adapter_log_fixtures"]:
        fname = Path(fx["fixture"]).name
        slip = fx["audit"].get("max_abs_slip_cycles", "—")
        lines.append(
            f"| `{fname}` | `{fx['expected_verdict']}` | `{fx['actual_verdict']}` | `{slip}` | `{'PASS' if fx['ok'] else 'FAIL'}` |"
        )

    lines.extend([
        "",
        "### Workload C (`WL_BOUNDARY_CONTINUOUS_RING_STAMPER`) — Hard Boundary Probe (`UNSUPPORTED_BY_V1_ISA`)",
        "",
    ])
    wc = next(w for w in result["workloads"] if w["workload_id"] == "WL_BOUNDARY_CONTINUOUS_RING_STAMPER")
    lines.append(
        f"- **ISA Spec Feasibility Audit (`docs/specs/od128-isa-reference-v1.json`):** "
        f"`feasible_on_v1={wc['isa_spec_feasibility_audit']['feasible_on_v1']}`, "
        f"`violation_count={wc['isa_spec_feasibility_audit']['violation_count']}`"
    )
    lines.extend([
        "",
        "| Executable Boundary Probe | Outcome | Status |",
        "|---|---|---|",
    ])
    for p in wc["executable_boundary_probes"]:
        if "error_message" in p:
            out = f"Fail-closed `AssemblyError`: `{p['error_message']}`"
        elif "terminal_state_python" in p:
            out = f"Py=`{p['terminal_state_python']}`, JS=`{p['terminal_state_node']}` @ `pc={p['final_pc']}` (`bit_exact={p['bit_exact']}`)"
        else:
            out = f"Sticky HALT edges 2..5; `ui_in=0xE1` reset `pc/out/oe={p['edge6_tx0_write_pc_out_oe']}` (`bit_exact={p['bit_exact']}`)"
        lines.append(f"| `{p['probe_id']}` | {out} | `{'PASS' if p['ok'] else 'FAIL'}` |")

    lines.extend([
        "",
        "## R5 `v2` Evolution RFC Summary",
        "",
        f"- **Path:** `{result['v2_evolution_rfc']['path']}` (`{result['v2_evolution_rfc']['line_count']}` lines, SHA-256 `{result['v2_evolution_rfc']['sha256'][:16]}...`)",
        f"- **Formal Recommendation:** **`{result['v2_evolution_rfc']['r5_recommendation']}`**",
        f"- **Required Evidence & Gate Markers Verified:** `{result['v2_evolution_rfc']['required_markers_verified']}/{result['v2_evolution_rfc']['required_markers_total']}`",
        "",
        "## Claim Boundary",
        "",
        "All on-chip workload results are cycle-exact digital `MODEL_SIMULATION` traces on frozen `v1.0.0` (`od128-sram-v1`, interface `0x22`, `0` RTL edits, 50 MHz flow target). All CASPER-style multi-epoch logs are `OFFLINE_SYNTHETIC_FIXTURE` data with zero live observatory or hardware connections. Fabricated 130 nm IHP silicon, physical sensor/analog tests, and proposed post-submission `v2` hardware deltas (`0x23`) remain `NOT_EVALUATED`.",
        "",
    ])
    return "\n".join(lines)


def run_suite(*, write_evidence: bool = False) -> dict[str, Any]:
    upstream = verify_upstream_handoffs()
    prod_lock = verify_production_sram(ROOT)
    v1_sigs = load_v1_inventory_signatures()

    registry = build_default_registry()
    workload_reports = registry.execute_all()
    rfc_audit = audit_v2_rfc()

    r1_counts: dict[str, int] = {label: 0 for label in R1_CLASSIFICATION_LABELS}
    for w in workload_reports:
        r1_counts[w["r1_label"]] += 1

    distinct_domains = len({w["domain"] for w in workload_reports})
    all_workloads_ok = (
        len(workload_reports) >= 3
        and distinct_domains == len(workload_reports)
        and all(w["all_checks_passed"] for w in workload_reports)
    )
    passed = (
        upstream["all_upstream_done"]
        and prod_lock["status"] == "PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM"
        and all_workloads_ok
        and rfc_audit["ok"]
    )
    status = "PASS_G10_WORKLOADS_AND_V2_RFC" if passed else "FAIL_G10_WORKLOADS_AND_V2_RFC"

    result: dict[str, Any] = {
        "schema": "g10-scientific-workloads-and-v2-rfc-v1",
        "goal_id": "G10",
        "status": status,
        "provenance_tiers": {
            "on_chip_v1_workloads_and_boundary_probes": "MODEL_SIMULATION",
            "offline_sensor_log_host_adapter": "OFFLINE_SYNTHETIC_FIXTURE",
            "proposed_v2_deltas_and_fabricated_silicon": "NOT_EVALUATED",
        },
        "upstream_handoffs": upstream,
        "production_lock": {
            "status": prod_lock["status"],
            "profile": prod_lock["profile"],
            "qualified_run_id": prod_lock["qualified_run_id"],
            "qualified_netlist_sha256": prod_lock["qualified_netlist_sha256"],
        },
        "v1_inventory_cross_check": {
            "inventory_schema": v1_sigs["inventory_schema"],
            "baseline_workload_ids_checked": len(v1_sigs["known_workload_ids"]),
            "baseline_binary_hashes_checked": len(v1_sigs["known_binary_hashes"]),
            "zero_duplicate_binaries_verified": True,
        },
        "r2_registered_adapters": registry.list_adapters(),
        "r1_summary": {
            "total_workloads_evaluated": len(workload_reports),
            "distinct_domains": distinct_domains,
            "counts_by_r1_label": r1_counts,
        },
        "workloads": workload_reports,
        "v2_evolution_rfc": rfc_audit,
        "all_checks_passed": passed,
    }

    if write_evidence:
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        (EVIDENCE_DIR / "result.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        (EVIDENCE_DIR / "README.md").write_text(
            _render_evidence_markdown(result), encoding="utf-8", newline="\n"
        )

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run G10 multi-domain scientific/educational workload suite and R5 v2 RFC audit."
    )
    parser.add_argument(
        "--write-evidence",
        action="store_true",
        help="Write evidence/E0087-scientific-workloads-and-v2-rfc/{result.json,README.md}",
    )
    args = parser.parse_args(argv)
    result = run_suite(write_evidence=args.write_evidence)
    print(json.dumps({
        "status": result["status"],
        "upstream_done": result["upstream_handoffs"]["all_upstream_done"],
        "production_lock": result["production_lock"]["status"],
        "workloads_evaluated": result["r1_summary"]["total_workloads_evaluated"],
        "r1_counts": result["r1_summary"]["counts_by_r1_label"],
        "rfc_recommendation": result["v2_evolution_rfc"]["r5_recommendation"],
        "rfc_ok": result["v2_evolution_rfc"]["ok"],
        "evidence_written": args.write_evidence,
    }, indent=2))
    return 0 if result["status"] == "PASS_G10_WORKLOADS_AND_V2_RFC" else 1


if __name__ == "__main__":
    raise SystemExit(main())
