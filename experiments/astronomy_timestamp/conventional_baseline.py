# SPDX-License-Identifier: Apache-2.0
"""Plain conventional threshold-diff baseline for G8 comparison.

Represents a typical ad-hoc observatory check script that computes mean(cam - ref)
over matched pairs and compares |mean_diff| against max_abs_offset_ms, without
reference-integrity gates, sequence-gap checks, or OLS linear drift fitting.
"""
from __future__ import annotations

from typing import Any


def evaluate_conventional_baseline(record: dict[str, Any]) -> dict[str, Any]:
    """Run naive mean-offset threshold check on a canonical astro-ts-v1 dict."""
    refs = {ev["event_id"]: ev["ref_time_ms"] for ev in record.get("reference_events", [])}
    diffs: list[float] = []
    for fr in record.get("camera_frames", []):
        mid = fr.get("matched_event_id")
        if mid is not None and mid in refs:
            diffs.append(float(fr["cam_time_ms"]) - float(refs[mid]))

    tol_offset = float(record["tolerances"]["max_abs_offset_ms"])
    if not diffs:
        return {
            "baseline": "conventional-mean-threshold-v1",
            "verdict": "NO_MATCHES",
            "matched_count": 0,
            "mean_offset_ms": None,
            "max_abs_diff_ms": None,
            "tolerance_ms": tol_offset,
        }

    mean_diff = sum(diffs) / len(diffs)
    max_abs = max(abs(d) for d in diffs)
    verdict = "OK" if abs(mean_diff) <= tol_offset else "OFFSET_EXCEEDED"
    return {
        "baseline": "conventional-mean-threshold-v1",
        "verdict": verdict,
        "matched_count": len(diffs),
        "mean_offset_ms": round(mean_diff, 6),
        "max_abs_diff_ms": round(max_abs, 6),
        "tolerance_ms": tol_offset,
    }
