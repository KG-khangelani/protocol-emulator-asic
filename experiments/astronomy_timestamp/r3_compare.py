# SPDX-License-Identifier: Apache-2.0
"""R3 clean-room dual-reader comparator (Python ref_verifier vs Node independent_reader).

Compares every semantic field and numeric metric verbatim without normalizing
away disagreements. Any discrepancy causes agree=False and emits exact diffs.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any

from experiments.astronomy_timestamp.ref_verifier import verify_json_text, verify_record

HERE = Path(__file__).resolve().parent
NODE_READER = HERE / "independent_reader.mjs"

CATEGORICAL_FIELDS = (
    "schema",
    "dataset_id",
    "provenance",
    "valid_schema",
    "verdict",
    "matched_count",
    "reference_count",
    "camera_frame_count",
    "reference_faults",
    "missing_frame_seqs",
    "unmatched_reference_ids",
)

METRIC_KEYS = (
    "mean_offset_ms",
    "offset_unc_ms",
    "min_residual_ms",
    "max_residual_ms",
    "max_abs_residual_ms",
    "drift_rate_ppm",
    "drift_unc_ppm",
    "fit_rms_ms",
    "span_ms",
    "drift_excursion_ms",
)


def run_node_reader_on_json_text(raw_json_text: str) -> dict[str, Any]:
    proc = subprocess.run(
        ["node", str(NODE_READER), "--stdin"],
        input=raw_json_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if not proc.stdout.strip():
        raise RuntimeError(f"Node reader produced empty stdout (rc={proc.returncode}, stderr={proc.stderr!r})")
    return json.loads(proc.stdout)


def run_node_reader_on_record(record: dict[str, Any]) -> dict[str, Any]:
    return run_node_reader_on_json_text(json.dumps(record))


def compare_reports(
    py_report: dict[str, Any],
    js_report: dict[str, Any],
    *,
    metric_abs_tol: float = 1e-6,
) -> dict[str, Any]:
    """Compare Python and JS reader outputs verbatim without hiding discrepancies."""
    disagreements: list[dict[str, Any]] = []
    for field in CATEGORICAL_FIELDS:
        py_val = py_report.get(field)
        js_val = js_report.get(field)
        if py_val != js_val:
            disagreements.append({
                "field": field,
                "python": py_val,
                "node": js_val,
            })

    py_m = py_report.get("metrics")
    js_m = js_report.get("metrics")
    max_numeric_delta = 0.0
    metric_deltas: dict[str, float] = {}

    if (py_m is None) != (js_m is None):
        disagreements.append({
            "field": "metrics",
            "python": py_m,
            "node": js_m,
        })
    elif py_m is not None and js_m is not None:
        all_keys = sorted(set(py_m.keys()) | set(js_m.keys()) | set(METRIC_KEYS))
        for k in all_keys:
            if k not in py_m or k not in js_m:
                disagreements.append({
                    "field": f"metrics.{k}",
                    "python": py_m.get(k),
                    "node": js_m.get(k),
                })
                continue
            delta = abs(float(py_m[k]) - float(js_m[k]))
            metric_deltas[k] = round(delta, 9)
            if delta > max_numeric_delta:
                max_numeric_delta = delta
            if delta > metric_abs_tol:
                disagreements.append({
                    "field": f"metrics.{k}",
                    "python": py_m[k],
                    "node": js_m[k],
                    "abs_delta": delta,
                    "tolerance": metric_abs_tol,
                })

    return {
        "agree": len(disagreements) == 0,
        "verdict_python": py_report.get("verdict"),
        "verdict_node": js_report.get("verdict"),
        "max_numeric_delta": round(max_numeric_delta, 9),
        "metric_abs_tol": metric_abs_tol,
        "disagreements": disagreements,
        "python_report": py_report,
        "node_report": js_report,
    }


def verify_dual_reader_json_text(raw_json_text: str, *, metric_abs_tol: float = 1e-6) -> dict[str, Any]:
    py_report = verify_json_text(raw_json_text)
    js_report = run_node_reader_on_json_text(raw_json_text)
    return compare_reports(py_report, js_report, metric_abs_tol=metric_abs_tol)


def verify_dual_reader_record(record: dict[str, Any], *, metric_abs_tol: float = 1e-6) -> dict[str, Any]:
    py_report = verify_record(record)
    js_report = run_node_reader_on_record(record)
    return compare_reports(py_report, js_report, metric_abs_tol=metric_abs_tol)
