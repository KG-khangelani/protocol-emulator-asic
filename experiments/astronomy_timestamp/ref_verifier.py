# SPDX-License-Identifier: Apache-2.0
"""Clean-room Python reference verifier for astro-ts-v1 (Python stdlib only).

Implements docs/specs/g8-astronomy-timestamp-demo.md and
experiments/astronomy_timestamp/schema.md strictly from the frozen specification.
Core verification functions never import format adapters or external reader code.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

SCHEMA_ID = "astro-ts-v1"
EXPECTED_PROVENANCE = "OFFLINE_SYNTHETIC_FIXTURE"
READER_ID = "python-ref-verifier-v1"
MAX_RECORD_BYTES = 1_048_576
MAX_COLLECTION_ITEMS = 4096
MAX_FLAGS_PER_ITEM = 32
MAX_FLAG_LENGTH = 128
MAX_SAFE_INTEGER = 9_007_199_254_740_991
MAX_MISSING_FRAME_SEQS = 10_000

TOP_REQUIRED = {
    "schema",
    "provenance",
    "dataset_id",
    "epoch_origin_utc",
    "instrument_profile",
    "tolerances",
    "reference_events",
    "camera_frames",
}
TOP_ALLOWED = TOP_REQUIRED | {"description"}

PROFILE_KEYS = {"camera_name", "reference_source", "nominal_cadence_ms", "exposure_duration_ms"}
TOL_KEYS = {
    "max_abs_offset_ms",
    "max_drift_rate_ppm",
    "max_residual_rms_ms",
    "min_valid_matches",
    "min_reference_quality",
}
REF_KEYS = {"event_id", "ref_time_ms", "ref_unc_ms", "gps_lock", "quality", "flags"}
CAM_KEYS = {"frame_seq", "cam_time_ms", "cam_unc_ms", "matched_event_id", "flags"}

DISQUALIFYING_REF_FLAGS = {
    "CORRUPT",
    "PPS_UNLOCKED",
    "HOLDOVER",
    "UNCALIBRATED",
    "INVALID_EPOCH",
    "SYNTHETIC_FAULT",
}


def _is_safe_int(v: Any) -> bool:
    return type(v) is int and 0 <= v <= MAX_SAFE_INTEGER


def _is_finite_num(v: Any) -> bool:
    if type(v) not in (int, float):
        return False
    try:
        return math.isfinite(float(v))
    except (OverflowError, ValueError):
        return False


def _r6(x: float) -> float:
    v = round(float(x), 6)
    return 0.0 if v == 0.0 else v


def _text_exceeds_record_limit(text: str) -> bool:
    if len(text) > MAX_RECORD_BYTES:
        return True
    return len(text.encode("utf-8")) > MAX_RECORD_BYTES


def _decode_bounded_input(raw: bytes) -> tuple[str | None, str | None]:
    if len(raw) > MAX_RECORD_BYTES:
        return None, f"Input exceeds {MAX_RECORD_BYTES} UTF-8 bytes"
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError as exc:
        return None, f"Input is not valid UTF-8: {exc}"


def _schema_error_report(errors: list[str], dataset_id: str | None = None, provenance: str | None = None) -> dict[str, Any]:
    return {
        "schema": SCHEMA_ID,
        "reader": READER_ID,
        "dataset_id": dataset_id,
        "provenance": provenance,
        "valid_schema": False,
        "verdict": "SCHEMA_ERROR",
        "matched_count": 0,
        "reference_count": 0,
        "camera_frame_count": 0,
        "reference_faults": [],
        "missing_frame_seqs": [],
        "unmatched_reference_ids": [],
        "schema_errors": errors,
        "metrics": None,
    }


def _validate_record(record: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(record, dict):
        return ["Top-level record must be a JSON object"]

    keys = set(record.keys())
    missing = sorted(TOP_REQUIRED - keys)
    extra = sorted(keys - TOP_ALLOWED)
    if missing:
        errors.append(f"Missing required top-level fields: {', '.join(missing)}")
    if extra:
        errors.append(f"Unexpected top-level fields: {', '.join(extra)}")
    if errors:
        return errors

    if record["schema"] != SCHEMA_ID:
        errors.append(f"schema must equal {SCHEMA_ID!r}, got {record['schema']!r}")
    if record["provenance"] != EXPECTED_PROVENANCE:
        errors.append(f"provenance must equal {EXPECTED_PROVENANCE!r}, got {record['provenance']!r}")
    if (
        not isinstance(record["dataset_id"], str)
        or not record["dataset_id"].strip()
        or len(record["dataset_id"]) > 256
    ):
        errors.append("dataset_id must be a non-empty string of at most 256 characters")
    if (
        not isinstance(record["epoch_origin_utc"], str)
        or not record["epoch_origin_utc"].strip()
        or len(record["epoch_origin_utc"]) > 128
    ):
        errors.append("epoch_origin_utc must be a non-empty string of at most 128 characters")
    if "description" in record and (
        not isinstance(record["description"], str) or len(record["description"]) > 4096
    ):
        errors.append("description must be a string of at most 4096 characters when present")

    prof = record["instrument_profile"]
    if not isinstance(prof, dict):
        errors.append("instrument_profile must be an object")
    else:
        if set(prof.keys()) != PROFILE_KEYS:
            errors.append(f"instrument_profile keys mismatch: {sorted(prof.keys())}")
        else:
            for k in ("camera_name", "reference_source"):
                if not isinstance(prof[k], str) or not prof[k].strip() or len(prof[k]) > 256:
                    errors.append(f"instrument_profile.{k} must be a non-empty string of at most 256 characters")
            for k in ("nominal_cadence_ms", "exposure_duration_ms"):
                if not _is_finite_num(prof[k]) or float(prof[k]) <= 0.0:
                    errors.append(f"instrument_profile.{k} must be a finite number > 0")

    tol = record["tolerances"]
    if not isinstance(tol, dict):
        errors.append("tolerances must be an object")
    else:
        if set(tol.keys()) != TOL_KEYS:
            errors.append(f"tolerances keys mismatch: {sorted(tol.keys())}")
        else:
            for k in ("max_abs_offset_ms", "max_drift_rate_ppm", "max_residual_rms_ms"):
                if not _is_finite_num(tol[k]) or float(tol[k]) <= 0.0:
                    errors.append(f"tolerances.{k} must be a finite number > 0")
            if not _is_safe_int(tol["min_valid_matches"]) or not (3 <= tol["min_valid_matches"] <= MAX_COLLECTION_ITEMS):
                errors.append(f"tolerances.min_valid_matches must be an integer in [3, {MAX_COLLECTION_ITEMS}]")
            if not _is_finite_num(tol["min_reference_quality"]) or not (0.0 < float(tol["min_reference_quality"]) <= 1.0):
                errors.append("tolerances.min_reference_quality must be a finite number in (0, 1]")

    refs = record["reference_events"]
    if not isinstance(refs, list):
        errors.append("reference_events must be an array")
    elif len(refs) > MAX_COLLECTION_ITEMS:
        errors.append(f"reference_events must contain at most {MAX_COLLECTION_ITEMS} entries")
    else:
        for i, ev in enumerate(refs):
            if not isinstance(ev, dict) or set(ev.keys()) != REF_KEYS:
                errors.append(f"reference_events[{i}] must be an object with exact keys {sorted(REF_KEYS)}")
                continue
            if not _is_safe_int(ev["event_id"]):
                errors.append(f"reference_events[{i}].event_id must be a safe integer in [0, {MAX_SAFE_INTEGER}]")
            if not _is_finite_num(ev["ref_time_ms"]) or float(ev["ref_time_ms"]) < 0.0:
                errors.append(f"reference_events[{i}].ref_time_ms must be finite number >= 0")
            if not _is_finite_num(ev["ref_unc_ms"]) or float(ev["ref_unc_ms"]) < 0.0:
                errors.append(f"reference_events[{i}].ref_unc_ms must be finite number >= 0")
            if type(ev["gps_lock"]) is not bool:
                errors.append(f"reference_events[{i}].gps_lock must be boolean")
            if not _is_finite_num(ev["quality"]) or not (0.0 <= float(ev["quality"]) <= 1.0):
                errors.append(f"reference_events[{i}].quality must be finite number in [0, 1]")
            if (
                not isinstance(ev["flags"], list)
                or len(ev["flags"]) > MAX_FLAGS_PER_ITEM
                or not all(isinstance(f, str) and len(f) <= MAX_FLAG_LENGTH for f in ev["flags"])
            ):
                errors.append(
                    f"reference_events[{i}].flags must contain at most {MAX_FLAGS_PER_ITEM} strings "
                    f"of at most {MAX_FLAG_LENGTH} characters"
                )

    cams = record["camera_frames"]
    if not isinstance(cams, list):
        errors.append("camera_frames must be an array")
    elif len(cams) > MAX_COLLECTION_ITEMS:
        errors.append(f"camera_frames must contain at most {MAX_COLLECTION_ITEMS} entries")
    else:
        for i, fr in enumerate(cams):
            if not isinstance(fr, dict) or set(fr.keys()) != CAM_KEYS:
                errors.append(f"camera_frames[{i}] must be an object with exact keys {sorted(CAM_KEYS)}")
                continue
            if not _is_safe_int(fr["frame_seq"]):
                errors.append(f"camera_frames[{i}].frame_seq must be a safe integer in [0, {MAX_SAFE_INTEGER}]")
            if not _is_finite_num(fr["cam_time_ms"]) or float(fr["cam_time_ms"]) < 0.0:
                errors.append(f"camera_frames[{i}].cam_time_ms must be finite number >= 0")
            if not _is_finite_num(fr["cam_unc_ms"]) or float(fr["cam_unc_ms"]) < 0.0:
                errors.append(f"camera_frames[{i}].cam_unc_ms must be finite number >= 0")
            mid = fr["matched_event_id"]
            if mid is not None and not _is_safe_int(mid):
                errors.append(
                    f"camera_frames[{i}].matched_event_id must be a safe integer in [0, {MAX_SAFE_INTEGER}] or null"
                )
            if (
                not isinstance(fr["flags"], list)
                or len(fr["flags"]) > MAX_FLAGS_PER_ITEM
                or not all(isinstance(f, str) and len(f) <= MAX_FLAG_LENGTH for f in fr["flags"])
            ):
                errors.append(
                    f"camera_frames[{i}].flags must contain at most {MAX_FLAGS_PER_ITEM} strings "
                    f"of at most {MAX_FLAG_LENGTH} characters"
                )

    if errors:
        return errors

    # Ordering and cross-reference checks (Stage 0 steps 3 & 4)
    missing_frame_count = 0
    for i in range(1, len(cams)):
        if cams[i]["frame_seq"] <= cams[i - 1]["frame_seq"]:
            errors.append(f"non_monotonic_frame_seq at camera_frames[{i}]")
        else:
            missing_frame_count += cams[i]["frame_seq"] - cams[i - 1]["frame_seq"] - 1
            if missing_frame_count > MAX_MISSING_FRAME_SEQS:
                errors.append(
                    f"missing frame sequence count exceeds {MAX_MISSING_FRAME_SEQS} at camera_frames[{i}]"
                )
                break
        if float(cams[i]["cam_time_ms"]) <= float(cams[i - 1]["cam_time_ms"]):
            errors.append(f"non_monotonic_cam_time at camera_frames[{i}]")

    ref_ids = {ev["event_id"] for ev in refs}
    claimed: set[int] = set()
    for i, fr in enumerate(cams):
        mid = fr["matched_event_id"]
        if mid is not None:
            if mid not in ref_ids:
                errors.append(f"camera_frames[{i}].matched_event_id={mid} not found in reference_events")
            elif mid in claimed:
                errors.append(f"duplicate matched_event_id={mid} at camera_frames[{i}]")
            else:
                claimed.add(mid)

    return errors


def _compute_metrics(pairs: list[dict[str, float]]) -> dict[str, float]:
    n = len(pairs)
    rs = [p["ref_time_ms"] for p in pairs]
    ds = [p["cam_time_ms"] - p["ref_time_ms"] for p in pairs]
    us = [math.hypot(p["cam_unc_ms"], p["ref_unc_ms"]) for p in pairs]

    mean_offset = sum(ds) / n
    min_res = min(ds)
    max_res = max(ds)
    max_abs_res = max(abs(d) for d in ds)

    sample_var = sum((d - mean_offset) ** 2 for d in ds) / (n - 1)
    meas_mean_var = sum(u * u for u in us) / (n * n)
    offset_unc = math.sqrt((sample_var / n) + meas_mean_var)

    r_bar = sum(rs) / n
    s_xx = sum((r - r_bar) ** 2 for r in rs)
    s_xy = sum((r - r_bar) * (d - mean_offset) for r, d in zip(rs, ds))
    slope = s_xy / s_xx
    drift_ppm = slope * 1e6

    fit_errs = [d - (mean_offset + slope * (r - r_bar)) for r, d in zip(rs, ds)]
    sse = sum(e * e for e in fit_errs)
    fit_rms = math.sqrt(sse / n)
    s_fit_sq = sse / (n - 2)
    u_slope_meas_sq = sum(((r - r_bar) ** 2) * (u * u) for r, u in zip(rs, us)) / (s_xx * s_xx)
    drift_unc_ppm = math.sqrt((s_fit_sq / s_xx) + u_slope_meas_sq) * 1e6

    span_ms = rs[-1] - rs[0]
    drift_excursion_ms = slope * span_ms

    return {
        "mean_offset_ms": _r6(mean_offset),
        "offset_unc_ms": _r6(offset_unc),
        "min_residual_ms": _r6(min_res),
        "max_residual_ms": _r6(max_res),
        "max_abs_residual_ms": _r6(max_abs_res),
        "drift_rate_ppm": _r6(drift_ppm),
        "drift_unc_ppm": _r6(drift_unc_ppm),
        "fit_rms_ms": _r6(fit_rms),
        "span_ms": _r6(span_ms),
        "drift_excursion_ms": _r6(drift_excursion_ms),
    }


def verify_record(record: Any) -> dict[str, Any]:
    """Verify a parsed canonical astro-ts-v1 record dict."""
    schema_errors = _validate_record(record)
    if schema_errors:
        ds = record.get("dataset_id") if isinstance(record, dict) and isinstance(record.get("dataset_id"), str) else None
        prov = record.get("provenance") if isinstance(record, dict) and isinstance(record.get("provenance"), str) else None
        return _schema_error_report(schema_errors, dataset_id=ds, provenance=prov)

    dataset_id: str = record["dataset_id"]
    provenance: str = record["provenance"]
    tol = record["tolerances"]
    refs = record["reference_events"]
    cams = record["camera_frames"]

    # Stage 1: Reference Integrity Check (Precedence 1 -> UNRELIABLE_REFERENCE)
    ref_faults: set[str] = set()
    seen_ref_ids: set[int] = set()
    min_q = float(tol["min_reference_quality"])
    for i, ev in enumerate(refs):
        eid = ev["event_id"]
        if eid in seen_ref_ids:
            ref_faults.add("duplicate_event_id")
        seen_ref_ids.add(eid)
        if i >= 1:
            if eid <= refs[i - 1]["event_id"]:
                ref_faults.add("non_monotonic_event_id")
            if float(ev["ref_time_ms"]) <= float(refs[i - 1]["ref_time_ms"]):
                ref_faults.add("non_monotonic_ref_time")
        if not ev["gps_lock"]:
            ref_faults.add("gps_unlocked")
        if float(ev["quality"]) < min_q:
            ref_faults.add("low_reference_quality")
        if any(f.strip().upper() in DISQUALIFYING_REF_FLAGS for f in ev["flags"]):
            ref_faults.add("corrupt_reference_flag")

    if ref_faults:
        return {
            "schema": SCHEMA_ID,
            "reader": READER_ID,
            "dataset_id": dataset_id,
            "provenance": provenance,
            "valid_schema": True,
            "verdict": "UNRELIABLE_REFERENCE",
            "matched_count": 0,
            "reference_count": len(refs),
            "camera_frame_count": len(cams),
            "reference_faults": sorted(ref_faults),
            "missing_frame_seqs": [],
            "unmatched_reference_ids": [],
            "schema_errors": [],
            "metrics": None,
        }

    # Stage 2 & 3: Pairing, completeness, and missing-frame gaps
    ref_by_id = {ev["event_id"]: ev for ev in refs}
    matched_pairs: list[dict[str, float]] = []
    matched_ref_ids: set[int] = set()
    for fr in cams:
        mid = fr["matched_event_id"]
        if mid is not None:
            ev = ref_by_id[mid]
            matched_ref_ids.add(mid)
            matched_pairs.append({
                "event_id": float(mid),
                "ref_time_ms": float(ev["ref_time_ms"]),
                "ref_unc_ms": float(ev["ref_unc_ms"]),
                "cam_time_ms": float(fr["cam_time_ms"]),
                "cam_unc_ms": float(fr["cam_unc_ms"]),
            })
    matched_pairs.sort(key=lambda p: p["event_id"])

    missing_frame_seqs: list[int] = []
    for i in range(1, len(cams)):
        prev_seq = cams[i - 1]["frame_seq"]
        cur_seq = cams[i]["frame_seq"]
        if cur_seq - prev_seq > 1:
            missing_frame_seqs.extend(range(prev_seq + 1, cur_seq))

    unmatched_ref_ids = sorted(ev["event_id"] for ev in refs if ev["event_id"] not in matched_ref_ids)
    matched_count = len(matched_pairs)
    metrics = None
    if matched_count >= 3:
        try:
            metrics = _compute_metrics(matched_pairs)
        except (OverflowError, ZeroDivisionError):
            pass
        if metrics is None or not all(math.isfinite(v) for v in metrics.values()):
            return _schema_error_report(["timestamp magnitudes exceed double-precision metric arithmetic"],
                                        dataset_id=dataset_id, provenance=provenance)

    min_matches = tol["min_valid_matches"]
    if len(refs) < min_matches or len(cams) == 0 or (
        matched_count < min_matches and not missing_frame_seqs and not unmatched_ref_ids
    ):
        verdict = "INSUFFICIENT_DATA"
    elif missing_frame_seqs or unmatched_ref_ids:
        verdict = "MISSING_FRAME"
    elif matched_count < min_matches or metrics is None:
        verdict = "INSUFFICIENT_DATA"
    else:
        # Stage 4-8: Residual, drift, scatter, and offset classification
        if abs(metrics["drift_rate_ppm"]) > float(tol["max_drift_rate_ppm"]):
            verdict = "DRIFT_DETECTED"
        elif metrics["fit_rms_ms"] > float(tol["max_residual_rms_ms"]):
            verdict = "UNRELIABLE_REFERENCE"
            ref_faults.add("excess_residual_rms_scatter")
        elif abs(metrics["mean_offset_ms"]) > float(tol["max_abs_offset_ms"]):
            verdict = "FIXED_OFFSET"
        elif metrics["max_abs_residual_ms"] > float(tol["max_abs_offset_ms"]):
            verdict = "UNRELIABLE_REFERENCE"
            ref_faults.add("point_residual_exceeds_tolerance")
        else:
            verdict = "CONSISTENT"

    return {
        "schema": SCHEMA_ID,
        "reader": READER_ID,
        "dataset_id": dataset_id,
        "provenance": provenance,
        "valid_schema": True,
        "verdict": verdict,
        "matched_count": matched_count,
        "reference_count": len(refs),
        "camera_frame_count": len(cams),
        "reference_faults": sorted(ref_faults),
        "missing_frame_seqs": missing_frame_seqs,
        "unmatched_reference_ids": unmatched_ref_ids,
        "schema_errors": [],
        "metrics": metrics,
    }


def _reject_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant rejected: {token!r}")


def verify_json_text(text: str) -> dict[str, Any]:
    """Strictly parse RFC 8259 JSON text and verify it against astro-ts-v1."""
    if not isinstance(text, str):
        return _schema_error_report(["JSON input must be text"])
    if _text_exceeds_record_limit(text):
        return _schema_error_report([f"Input exceeds {MAX_RECORD_BYTES} UTF-8 bytes"])
    try:
        parsed = json.loads(text, parse_constant=_reject_constant)
    except Exception as exc:
        return _schema_error_report([f"JSON parse error: {exc}"])
    return verify_record(parsed)


def verify_json_file(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_RECORD_BYTES + 1)
    except OSError as exc:
        return _schema_error_report([f"File read error: {exc}"])
    text, decode_error = _decode_bounded_input(raw)
    if decode_error is not None:
        return _schema_error_report([decode_error])
    assert text is not None
    return verify_json_text(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Clean-room Python reference verifier for astro-ts-v1.")
    parser.add_argument("input", nargs="?", type=Path, help="Canonical astro-ts-v1 JSON file")
    parser.add_argument("--stdin", action="store_true", help="Read canonical astro-ts-v1 JSON from stdin")
    args = parser.parse_args(argv)

    if args.stdin:
        raw = sys.stdin.buffer.read(MAX_RECORD_BYTES + 1)
        text, decode_error = _decode_bounded_input(raw)
        if decode_error is not None:
            report = _schema_error_report([decode_error])
        else:
            assert text is not None
            report = verify_json_text(text)
    elif args.input is not None:
        report = verify_json_file(args.input)
    else:
        parser.error("Provide either an input file path or --stdin")

    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["valid_schema"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
