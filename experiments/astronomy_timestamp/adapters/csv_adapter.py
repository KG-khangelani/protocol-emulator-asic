# SPDX-License-Identifier: Apache-2.0
"""R2 adapter for SHOC/SEXTA-inspired CSV camera & optical-reference logs (shoc-csv-v1).

Plugs into the astro-ts-v1 verification pipeline without modifying core verifier code.
"""
from __future__ import annotations

import csv
import io
import math
import re
from typing import Any

from . import AdapterError, ObservationAdapter, require_bounded_text

REQUIRED_METADATA = {
    "format",
    "provenance",
    "dataset_id",
    "epoch_origin_utc",
    "camera_name",
    "reference_source",
    "nominal_cadence_ms",
    "exposure_duration_ms",
    "max_abs_offset_ms",
    "max_drift_rate_ppm",
    "max_residual_rms_ms",
    "min_valid_matches",
    "min_reference_quality",
}

EXPECTED_COLUMNS = [
    "record_type",
    "seq_or_id",
    "time_ms",
    "unc_ms",
    "matched_event_id",
    "gps_lock",
    "quality",
    "flags",
]


def _parse_finite_float(raw: str, field: str, source_name: str) -> float:
    text = raw.strip()
    if not text:
        raise AdapterError(f"{source_name}: empty numeric field {field!r}")
    if "_" in text or not text.isascii():  # float() would accept both
        raise AdapterError(f"{source_name}: non-numeric value for {field!r}: {raw!r}")
    try:
        val = float(text)
    except ValueError as exc:
        raise AdapterError(f"{source_name}: non-numeric value for {field!r}: {raw!r}") from exc
    if not math.isfinite(val):
        raise AdapterError(f"{source_name}: non-finite value for {field!r}: {raw!r}")
    return val


def _parse_int(raw: str, field: str, source_name: str) -> int:
    text = raw.strip()
    if not re.fullmatch(r"-?[0-9]{1,20}", text):
        raise AdapterError(f"{source_name}: invalid integer for {field!r}: {raw!r}")
    return int(text, 10)


def _parse_bool(raw: str, field: str, source_name: str) -> bool:
    low = raw.strip().lower()
    if low == "true":
        return True
    if low == "false":
        return False
    raise AdapterError(f"{source_name}: invalid boolean for {field!r}: {raw!r}")


class ShocCsvLogAdapter(ObservationAdapter):
    format_id = "shoc-csv-v1"
    extensions = (".csv",)

    def parse_text(self, text: str, *, source_name: str = "<memory>") -> dict[str, Any]:
        require_bounded_text(text, source_name=source_name)
        meta: dict[str, str] = {}
        data_lines: list[str] = []
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("#"):
                body = stripped[1:].strip()
                if ":" not in body:
                    raise AdapterError(f"{source_name}:{idx}: metadata comment must use '# key: value'")
                key, val = body.split(":", 1)
                meta[key.strip()] = val.strip()
            else:
                data_lines.append(line)

        missing = sorted(REQUIRED_METADATA - set(meta))
        if missing:
            raise AdapterError(f"{source_name}: missing required shoc-csv-v1 metadata keys: {', '.join(missing)}")
        if meta["format"] != "shoc-csv-v1":
            raise AdapterError(f"{source_name}: unsupported CSV format {meta['format']!r}, expected 'shoc-csv-v1'")
        if not data_lines:
            raise AdapterError(f"{source_name}: missing CSV header and rows")

        reader = csv.DictReader(io.StringIO("\n".join(data_lines)))
        if reader.fieldnames != EXPECTED_COLUMNS:
            raise AdapterError(
                f"{source_name}: CSV columns {reader.fieldnames!r} != expected {EXPECTED_COLUMNS!r}"
            )

        reference_events: list[dict[str, Any]] = []
        camera_frames: list[dict[str, Any]] = []
        for row_idx, row in enumerate(reader, 2):
            if any(k is None or v is None for k, v in row.items()):
                raise AdapterError(f"{source_name}: row {row_idx} has wrong column count")
            rtype = row["record_type"].strip().upper()
            flags_raw = row["flags"].strip()
            flags = [f.strip() for f in flags_raw.split("|") if f.strip()] if flags_raw else []
            if rtype == "REF":
                reference_events.append({
                    "event_id": _parse_int(row["seq_or_id"], "event_id", source_name),
                    "ref_time_ms": _parse_finite_float(row["time_ms"], "ref_time_ms", source_name),
                    "ref_unc_ms": _parse_finite_float(row["unc_ms"], "ref_unc_ms", source_name),
                    "gps_lock": _parse_bool(row["gps_lock"], "gps_lock", source_name),
                    "quality": _parse_finite_float(row["quality"], "quality", source_name),
                    "flags": flags,
                })
            elif rtype == "CAM":
                matched_raw = row["matched_event_id"].strip()
                matched_id = None if matched_raw == "" else _parse_int(matched_raw, "matched_event_id", source_name)
                camera_frames.append({
                    "frame_seq": _parse_int(row["seq_or_id"], "frame_seq", source_name),
                    "cam_time_ms": _parse_finite_float(row["time_ms"], "cam_time_ms", source_name),
                    "cam_unc_ms": _parse_finite_float(row["unc_ms"], "cam_unc_ms", source_name),
                    "matched_event_id": matched_id,
                    "flags": flags,
                })
            else:
                raise AdapterError(f"{source_name}: row {row_idx} unknown record_type {rtype!r}")

        record: dict[str, Any] = {
            "schema": "astro-ts-v1",
            "provenance": meta["provenance"],
            "dataset_id": meta["dataset_id"],
            "epoch_origin_utc": meta["epoch_origin_utc"],
            "instrument_profile": {
                "camera_name": meta["camera_name"],
                "reference_source": meta["reference_source"],
                "nominal_cadence_ms": _parse_finite_float(meta["nominal_cadence_ms"], "nominal_cadence_ms", source_name),
                "exposure_duration_ms": _parse_finite_float(meta["exposure_duration_ms"], "exposure_duration_ms", source_name),
            },
            "tolerances": {
                "max_abs_offset_ms": _parse_finite_float(meta["max_abs_offset_ms"], "max_abs_offset_ms", source_name),
                "max_drift_rate_ppm": _parse_finite_float(meta["max_drift_rate_ppm"], "max_drift_rate_ppm", source_name),
                "max_residual_rms_ms": _parse_finite_float(meta["max_residual_rms_ms"], "max_residual_rms_ms", source_name),
                "min_valid_matches": _parse_int(meta["min_valid_matches"], "min_valid_matches", source_name),
                "min_reference_quality": _parse_finite_float(meta["min_reference_quality"], "min_reference_quality", source_name),
            },
            "reference_events": reference_events,
            "camera_frames": camera_frames,
        }
        if "description" in meta and meta["description"]:
            record["description"] = meta["description"]
        return record
