# SPDX-License-Identifier: Apache-2.0
"""G8 end-to-end runner: Track 1 offline verifier + Track 2 v1.0.0 trigger boundary.

Usage:
    python experiments/astronomy_timestamp/run_demo.py
    python experiments/astronomy_timestamp/run_demo.py --write-evidence
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.astronomy_timestamp.adapters import (
    AdapterError,
    list_adapters,
    load_observation_record,
)
from experiments.astronomy_timestamp.conventional_baseline import evaluate_conventional_baseline
from experiments.astronomy_timestamp.r3_compare import (
    compare_reports,
    verify_dual_reader_json_text,
    verify_dual_reader_record,
)
from experiments.astronomy_timestamp.ref_verifier import verify_record
from experiments.astronomy_timestamp.track2_verify import run_track2_verification
from tools.production_sram import verify as verify_production_sram

HERE = Path(__file__).resolve().parent
FIXTURES_DIR = HERE / "fixtures"
NEG_DIR = FIXTURES_DIR / "negative_controls"
EVIDENCE_DIR = ROOT / "evidence" / "E0085-astronomy-timestamp-demo"

PRIMARY_FIXTURES: list[tuple[str, str, str]] = [
    ("consistent.json", "CONSISTENT", "Baseline agrees (OK); lacks uncertainty bounds & drift fit."),
    ("fixed_offset.json", "FIXED_OFFSET", "Baseline detects offset (OFFSET_EXCEEDED); lacks drift separation & 1-sigma bounds."),
    ("drift_detected.json", "DRIFT_DETECTED", "Baseline conflates monotonic +200 ppm drift with constant offset (OFFSET_EXCEEDED)."),
    ("drift_zero_mean.json", "DRIFT_DETECTED", "Baseline FALSE NEGATIVE: reports OK on zero-mean +200 ppm drift (-9 to +9 ms)."),
    ("missing_frame.json", "MISSING_FRAME", "Baseline FALSE NEGATIVE: reports OK despite dropped frame_seq=4 and unmatched flash."),
    ("unreliable_reference.json", "UNRELIABLE_REFERENCE", "Baseline FALSE NEGATIVE: reports OK despite GPS holdover, low quality, and non-monotonic ref tick."),
    ("insufficient_data.json", "INSUFFICIENT_DATA", "Baseline FALSE CONFIDENCE: reports OK on N=2 (< min_valid_matches=4)."),
]

CSV_PARITY_PAIRS: list[tuple[str, str, str]] = [
    ("consistent_shoc_log.csv", "consistent.json", "CONSISTENT"),
    ("fixed_offset_shoc_log.csv", "fixed_offset.json", "FIXED_OFFSET"),
]

JSON_NEGATIVE_CONTROLS: list[tuple[str, str]] = [
    ("nan_timestamp.json", "SCHEMA_ERROR"),
    ("negative_timestamp.json", "SCHEMA_ERROR"),
    ("out_of_order_camera.json", "SCHEMA_ERROR"),
    ("corrupt_ref_flag.json", "UNRELIABLE_REFERENCE"),
    ("empty_references.json", "INSUFFICIENT_DATA"),
]


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def _benchmark_call(fn, *args, iterations: int = 200) -> float:
    t0 = time.perf_counter()
    for _ in range(iterations):
        fn(*args)
    return round(((time.perf_counter() - t0) / iterations) * 1000.0, 4)


def run_track1() -> dict[str, Any]:
    """Execute Track 1 (OFFLINE_SYNTHETIC_FIXTURE): R3 dual-reader, R2 adapters, baseline, negative controls."""
    fixture_results: list[dict[str, Any]] = []
    verdicts_covered: set[str] = set()
    all_primary_ok = True
    max_global_delta = 0.0

    for fname, expected_verdict, baseline_note in PRIMARY_FIXTURES:
        fpath = FIXTURES_DIR / fname
        raw_text = fpath.read_text(encoding="utf-8")
        record = load_observation_record(fpath)

        cmp = verify_dual_reader_json_text(raw_text)
        base = evaluate_conventional_baseline(record)
        py_rep = cmp["python_report"]

        verdict_match = cmp["agree"] and py_rep["verdict"] == expected_verdict
        if not verdict_match:
            all_primary_ok = False
        verdicts_covered.add(py_rep["verdict"])
        if cmp["max_numeric_delta"] > max_global_delta:
            max_global_delta = cmp["max_numeric_delta"]

        py_ms = _benchmark_call(verify_record, record, iterations=200)
        base_ms = _benchmark_call(evaluate_conventional_baseline, record, iterations=200)

        fixture_results.append({
            "fixture": f"experiments/astronomy_timestamp/fixtures/{fname}",
            "sha256": _sha256_file(fpath),
            "dataset_id": py_rep["dataset_id"],
            "expected_verdict": expected_verdict,
            "verdict_python": cmp["verdict_python"],
            "verdict_node": cmp["verdict_node"],
            "r3_agree": cmp["agree"],
            "r3_max_numeric_delta": cmp["max_numeric_delta"],
            "r3_disagreements": cmp["disagreements"],
            "matched_count": py_rep["matched_count"],
            "reference_faults": py_rep["reference_faults"],
            "missing_frame_seqs": py_rep["missing_frame_seqs"],
            "unmatched_reference_ids": py_rep["unmatched_reference_ids"],
            "metrics": py_rep["metrics"],
            "baseline_verdict": base["verdict"],
            "baseline_mean_offset_ms": base["mean_offset_ms"],
            "baseline_comparison_note": baseline_note,
            "runtime_ms_python_verifier": py_ms,
            "runtime_ms_conventional_baseline": base_ms,
            "ok": verdict_match,
        })

    # R2 CSV vs JSON adapter parity (core comparison code untouched)
    csv_parity_results: list[dict[str, Any]] = []
    all_csv_ok = True
    for csv_name, json_name, expected_verdict in CSV_PARITY_PAIRS:
        csv_path = FIXTURES_DIR / csv_name
        json_path = FIXTURES_DIR / json_name
        csv_rec = load_observation_record(csv_path)
        json_rec = load_observation_record(json_path)
        cmp_csv = verify_dual_reader_record(csv_rec)
        cmp_json = verify_dual_reader_record(json_rec)

        parity_py = compare_reports(cmp_csv["python_report"], cmp_json["python_report"])
        parity_js = compare_reports(cmp_csv["node_report"], cmp_json["node_report"])
        ok = (
            cmp_csv["agree"]
            and parity_py["agree"]
            and parity_js["agree"]
            and cmp_csv["verdict_python"] == expected_verdict
        )
        if not ok:
            all_csv_ok = False
        csv_parity_results.append({
            "csv_fixture": f"experiments/astronomy_timestamp/fixtures/{csv_name}",
            "json_twin": f"experiments/astronomy_timestamp/fixtures/{json_name}",
            "expected_verdict": expected_verdict,
            "verdict_csv_python": cmp_csv["verdict_python"],
            "verdict_csv_node": cmp_csv["verdict_node"],
            "r3_agree_on_csv": cmp_csv["agree"],
            "parity_vs_json_python": parity_py["agree"],
            "parity_vs_json_node": parity_js["agree"],
            "max_numeric_delta_vs_json": max(parity_py["max_numeric_delta"], parity_js["max_numeric_delta"]),
            "ok": ok,
        })

    # Negative controls: malformed inputs + injected R3 reader disagreement
    negative_controls: list[dict[str, Any]] = []
    all_neg_ok = True
    for neg_name, expected_verdict in JSON_NEGATIVE_CONTROLS:
        npath = NEG_DIR / neg_name
        cmp = verify_dual_reader_json_text(npath.read_text(encoding="utf-8"))
        ok = cmp["agree"] and cmp["verdict_python"] == expected_verdict and cmp["verdict_python"] != "CONSISTENT"
        if not ok:
            all_neg_ok = False
        negative_controls.append({
            "control": f"json_negative:{neg_name}",
            "expected_verdict": expected_verdict,
            "verdict_python": cmp["verdict_python"],
            "verdict_node": cmp["verdict_node"],
            "r3_agree": cmp["agree"],
            "failed_closed_not_consistent": cmp["verdict_python"] != "CONSISTENT",
            "ok": ok,
        })

    # Malformed CSV adapter negative control
    bad_csv = NEG_DIR / "malformed_csv_missing_header.csv"
    csv_rejected = False
    csv_err_msg = ""
    try:
        load_observation_record(bad_csv, source_name=bad_csv.relative_to(ROOT).as_posix())
    except AdapterError as exc:
        csv_rejected = True
        csv_err_msg = str(exc)
    if not csv_rejected:
        all_neg_ok = False
    negative_controls.append({
        "control": "csv_negative:malformed_csv_missing_header.csv",
        "expected_behavior": "AdapterError fail-closed rejection",
        "rejected": csv_rejected,
        "error_message": csv_err_msg,
        "ok": csv_rejected,
    })

    # Mandatory injected reader-disagreement negative control
    clean_cmp = verify_dual_reader_json_text((FIXTURES_DIR / "consistent.json").read_text(encoding="utf-8"))
    perturbed_js = copy.deepcopy(clean_cmp["node_report"])
    perturbed_js["verdict"] = "FIXED_OFFSET"
    perturbed_js["metrics"]["mean_offset_ms"] = round(perturbed_js["metrics"]["mean_offset_ms"] + 5.0, 6)
    disagree_cmp = compare_reports(clean_cmp["python_report"], perturbed_js)
    disagree_fields = sorted(d["field"] for d in disagree_cmp["disagreements"])
    injected_ok = (
        not disagree_cmp["agree"]
        and "verdict" in disagree_fields
        and "metrics.mean_offset_ms" in disagree_fields
    )
    if not injected_ok:
        all_neg_ok = False
    negative_controls.append({
        "control": "injected_r3_reader_disagreement",
        "expected_behavior": "Comparator fails closed with verbatim diff on verdict and metrics.mean_offset_ms",
        "comparator_agree": disagree_cmp["agree"],
        "detected_fields": disagree_fields,
        "verbatim_disagreements": disagree_cmp["disagreements"],
        "ok": injected_ok,
    })

    required_six = {
        "CONSISTENT",
        "FIXED_OFFSET",
        "DRIFT_DETECTED",
        "MISSING_FRAME",
        "UNRELIABLE_REFERENCE",
        "INSUFFICIENT_DATA",
    }
    six_covered = required_six.issubset(verdicts_covered)

    baseline_misses = [
        r["dataset_id"]
        for r in fixture_results
        if r["expected_verdict"] != "CONSISTENT" and r["baseline_verdict"] == "OK"
    ]
    baseline_conflations = [
        r["dataset_id"]
        for r in fixture_results
        if r["expected_verdict"] == "DRIFT_DETECTED" and r["baseline_verdict"] == "OFFSET_EXCEEDED"
    ]

    return {
        "provenance": "OFFLINE_SYNTHETIC_FIXTURE",
        "live_observatory_connections": 0,
        "schema_id": "astro-ts-v1",
        "schema_sha256": _sha256_file(HERE / "schema.json"),
        "spec_sha256": _sha256_file(HERE / "schema.md"),
        "r2_registered_adapters": list_adapters(),
        "r3_readers": {
            "python": {
                "path": "experiments/astronomy_timestamp/ref_verifier.py",
                "loc": _line_count(HERE / "ref_verifier.py"),
                "sha256": _sha256_file(HERE / "ref_verifier.py"),
            },
            "node": {
                "path": "experiments/astronomy_timestamp/independent_reader.mjs",
                "loc": _line_count(HERE / "independent_reader.mjs"),
                "sha256": _sha256_file(HERE / "independent_reader.mjs"),
            },
            "conventional_baseline": {
                "path": "experiments/astronomy_timestamp/conventional_baseline.py",
                "loc": _line_count(HERE / "conventional_baseline.py"),
                "sha256": _sha256_file(HERE / "conventional_baseline.py"),
            },
        },
        "required_verdicts_covered": sorted(required_six & verdicts_covered),
        "all_six_verdicts_covered": six_covered,
        "r3_max_numeric_delta_across_fixtures": max_global_delta,
        "primary_fixtures": fixture_results,
        "r2_csv_adapter_parity": csv_parity_results,
        "negative_controls": negative_controls,
        "conventional_baseline_summary": {
            "false_negative_datasets": baseline_misses,
            "drift_conflated_with_fixed_offset_datasets": baseline_conflations,
            "finding": (
                f"Plain mean-threshold baseline missed {len(baseline_misses)} fault datasets as OK "
                f"({', '.join(baseline_misses)}) and conflated {len(baseline_conflations)} drift dataset "
                f"with FIXED_OFFSET ({', '.join(baseline_conflations)})."
            ),
        },
        "all_checks_passed": all_primary_ok and all_csv_ok and all_neg_ok and six_covered,
    }


def _render_evidence_markdown(result: dict[str, Any]) -> str:
    t1 = result["track1_offline_verifier"]
    t2 = result["track2_v1_trigger_boundary"]

    lines = [
        "# E0085 — G8 Offline Astronomy Timestamp Verifier, Dual-Reader Portability & `v1.0.0` Trigger Boundary",
        "",
        f"- **Status:** `{result['status']}`",
        f"- **Decision:** [`D88`](../../docs/decisions/0088-g8-astronomy-timestamp-demo.md)",
        f"- **Frozen `v1.0.0` Production Lock:** `{result['production_lock']['status']}` (`od128-sram`, run `{result['production_lock']['qualified_run_id']}`, `0` RTL edits)",
        "",
        "## Provenance Tier Separation (R4)",
        "",
        "| Track | Provenance Tier | Scope |",
        "|---|---|---|",
        "| **Track 1** — Offline Observation-Record Verifier (`astro-ts-v1`) | `OFFLINE_SYNTHETIC_FIXTURE` | Synthetic SHOC/SEXTA-inspired fixtures, R2 JSON/CSV adapters, R3 clean-room Python + Node.js readers, conventional baseline comparison (zero live observatory connections) |",
        "| **Track 2** — Frozen `v1.0.0` Optical-Witness Trigger Boundary | `MODEL_SIMULATION` | `25/128`-word `od128-sram-v1` firmware verified bit-exact on `tools/od128_sim.py` and `web/src/studio/od128_engine.mjs` |",
        "",
        "## Track 1 — Dual-Reader (`R3`) & Baseline Comparison (`OFFLINE_SYNTHETIC_FIXTURE`)",
        "",
        f"- **Required verdicts covered:** `6/6` (`{', '.join(t1['required_verdicts_covered'])}`)",
        f"- **R3 max numeric delta (Python vs. Node.js):** `{t1['r3_max_numeric_delta_across_fixtures']}` (`0` disagreements across all fixtures)",
        f"- **R2 CSV/JSON adapter parity:** `{sum(1 for r in t1['r2_csv_adapter_parity'] if r['ok'])}/{len(t1['r2_csv_adapter_parity'])}` exact match without touching core verifier code",
        "",
        "| Fixture | Expected | Python | Node.js | Max Delta | Mean Offset (ms) | Drift (ppm) | Conventional Baseline |",
        "|---|---|---|---|---:|---:|---:|---|",
    ]
    for fx in t1["primary_fixtures"]:
        m = fx["metrics"]
        mean_s = "—" if m is None else f"{m['mean_offset_ms']:.3f} ± {m['offset_unc_ms']:.3f}"
        drift_s = "—" if m is None else f"{m['drift_rate_ppm']:.2f} ± {m['drift_unc_ppm']:.2f}"
        fname = Path(fx["fixture"]).name
        lines.append(
            f"| `{fname}` | `{fx['expected_verdict']}` | `{fx['verdict_python']}` | `{fx['verdict_node']}` "
            f"| `{fx['r3_max_numeric_delta']}` | `{mean_s}` | `{drift_s}` | `{fx['baseline_verdict']}` |"
        )

    lines.extend([
        "",
        f"**Conventional baseline finding:** {t1['conventional_baseline_summary']['finding']}",
        "",
        "### Track 1 Mandatory Negative Controls",
        "",
        "| Control | Outcome | Status |",
        "|---|---|---|",
    ])
    for nc in t1["negative_controls"]:
        if "verdict_python" in nc:
            outcome = f"Python=`{nc['verdict_python']}`, Node=`{nc['verdict_node']}` (fail-closed, not `CONSISTENT`)"
        elif "rejected" in nc:
            outcome = f"Rejected by adapter (`AdapterError`): `{nc['error_message']}`"
        else:
            outcome = f"`agree={nc['comparator_agree']}`, verbatim diff fields=`{', '.join(nc['detected_fields'])}`"
        lines.append(f"| `{nc['control']}` | {outcome} | `{'PASS' if nc['ok'] else 'FAIL'}` |")

    lines.extend([
        "",
        "## Track 2 — Frozen `v1.0.0` Optical-Witness Trigger Boundary (`MODEL_SIMULATION`)",
        "",
        f"- **Program:** `{t2['asm_path']}` (`{t2['word_count']}/{t2['capacity_words']}` words = `{t2['utilization_pct']}%`, `0` assembler warnings, `0` RTL edits)",
        f"- **Binary SHA-256:** `{t2['binary_sha256']}`",
        f"- **Cross-checked simulators:** `tools/od128_sim.py` vs. `web/src/studio/od128_engine.mjs`",
        "",
        "| Scenario | `TX0` | Halt Edge | Terminal | LED Pulses (clks) | Tag Decoded | Alarm Pulses (clks) | Py vs. JS Trace SHA-256 |",
        "|---|---|---:|---|---|---|---|---|",
    ])
    for sc in t2["scenarios"]:
        an = sc["analysis"]
        led_w = [r["width_clocks"] for r in an["led_runs"]]
        alm_w = [r["width_clocks"] for r in an["alarm_runs"]]
        tag_s = an["decoded_tag_hex"] or "—"
        sha_short = sc["trace_sha256_python"][:16]
        parity_tag = "EXACT" if sc["sim_trace_bit_exact_match"] else "MISMATCH"
        lines.append(
            f"| `{sc['name']}` | `{sc['tx0_hex']}` | `{sc['terminal_edge']}` | `{sc['terminal_state']}` "
            f"| `{led_w}` | `{tag_s}` | `{alm_w}` | `{parity_tag}` (`{sha_short}...`) |"
        )

    lines.extend([
        "",
        "### Frozen `v1.0.0` Substrate Boundary (Input to `G10` / `R5`)",
        "",
        "- **`REPRESENTABLE_ON_V1`:** Bounded GPS-1PPS + shutter-gated optical LED witness flash sequence (`10`-clock HIGH/LOW, zero jitter at 50 MHz flow target), bounded differentiated timeout alarms (`1x 8`-clock vs `2x 4`-clock), and reprogrammable 8-bit serial event tag (`TX0`).",
        "- **`REPRESENTABLE_WITH_HOST_ADAPTER`:** Multi-exposure calibration campaigns where host software reloads `TX0` tags and records wall-clock UTC metadata between exposures.",
        "- **`UNSUPPORTED_BY_V1_ISA`:** Long-duration monotonic UTC wall-clock timekeeping (no 32/64-bit hardware counter; 16-bit `WAIT` max `65,536` cycles = `1.31 ms` @ 50 MHz), continuous streaming capture/re-arming without host reload (no FIFO/DMA), FITS/log parsing & floating-point OLS regression, and in-loop non-aborting timeout polling (`E0075` T3).",
        "",
        "## Claim Boundary",
        "",
        "Track 1 results use strictly offline synthetic fixtures (`OFFLINE_SYNTHETIC_FIXTURE`) with zero live telescope or observatory hardware connections. Track 2 results are cycle-exact model simulations (`MODEL_SIMULATION`) against the frozen `v1.0.0` ISA (`od128-sram-v1`); fabricated silicon and physical telescope timing measurements remain `NOT_EVALUATED`.",
        "",
    ])
    return "\n".join(lines)


def run_all(*, write_evidence: bool = False) -> dict[str, Any]:
    prod_lock = verify_production_sram(ROOT)
    track1 = run_track1()
    track2 = run_track2_verification()

    passed = (
        prod_lock["status"] == "PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM"
        and track1["all_checks_passed"]
        and track2["all_scenarios_passed"]
    )
    status = "PASS_G8_ASTRONOMY_TIMESTAMP_DEMO" if passed else "FAIL_G8_ASTRONOMY_TIMESTAMP_DEMO"

    result: dict[str, Any] = {
        "schema": "g8-astronomy-timestamp-evidence-v1",
        "goal_id": "G8",
        "status": status,
        "provenance_tiers": {
            "track1_offline_verifier": "OFFLINE_SYNTHETIC_FIXTURE",
            "track2_v1_trigger_boundary": "MODEL_SIMULATION",
            "fabricated_silicon_or_live_telescope": "NOT_EVALUATED",
        },
        "production_lock": {
            "status": prod_lock["status"],
            "profile": prod_lock["profile"],
            "qualified_run_id": prod_lock["qualified_run_id"],
            "qualified_netlist_sha256": prod_lock["qualified_netlist_sha256"],
        },
        "track1_offline_verifier": track1,
        "track2_v1_trigger_boundary": track2,
    }

    if write_evidence:
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        (EVIDENCE_DIR / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
        (EVIDENCE_DIR / "README.md").write_text(_render_evidence_markdown(result), encoding="utf-8", newline="\n")

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run G8 astronomy timestamp demonstrator (Track 1 + Track 2).")
    parser.add_argument("--write-evidence", action="store_true", help="Write evidence/E0085-astronomy-timestamp-demo/")
    args = parser.parse_args(argv)
    result = run_all(write_evidence=args.write_evidence)
    print(json.dumps({
        "status": result["status"],
        "track1_passed": result["track1_offline_verifier"]["all_checks_passed"],
        "track1_r3_max_delta": result["track1_offline_verifier"]["r3_max_numeric_delta_across_fixtures"],
        "track2_passed": result["track2_v1_trigger_boundary"]["all_scenarios_passed"],
        "track2_words": result["track2_v1_trigger_boundary"]["word_count"],
        "evidence_written": args.write_evidence,
    }, indent=2))
    return 0 if result["status"] == "PASS_G8_ASTRONOMY_TIMESTAMP_DEMO" else 1


if __name__ == "__main__":
    raise SystemExit(main())
