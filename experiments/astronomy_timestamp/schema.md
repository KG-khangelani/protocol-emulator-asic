# `astro-ts-v1` — Offline Optical-Astronomy Timestamp Verification Specification

- **Schema ID:** `astro-ts-v1`
- **Status:** Frozen for `G8` (`E0085`, `D88`)
- **Provenance Tier (Track 1):** `OFFLINE_SYNTHETIC_FIXTURE` (zero live telescope or observatory network connections)
- **Prior-Art Inspiration:** SAAO SHOC high-speed optical camera timestamping (Coppejans et al., 2013, *PASP* 125:976) and SEXTA GPS-disciplined optical-LED flash timestamp verification (Barry et al., 2015, *MNRAS* 448:2344).

## 1. Purpose and R3 Clean-Room Contract

This document and the companion JSON Schema (`schema.json`) form the **sole shared specification** between two independent clean-room readers:

1. **Python reference verifier:** `experiments/astronomy_timestamp/ref_verifier.py` (Python standard library only)
2. **Independent Node.js reader:** `experiments/astronomy_timestamp/independent_reader.mjs` (Node.js standard library only)

Neither implementation may import code or helper constants from the other. Any disagreement between the two readers on any fixture MUST be reported verbatim and fail closed.

## 2. Canonical JSON Record (`astro-ts-v1`)

All timestamps (`ref_time_ms`, `cam_time_ms`) are expressed as **non-negative finite IEEE-754 double-precision milliseconds** relative to `epoch_origin_utc`, avoiding catastrophic floating-point cancellation across multi-language readers while preserving sub-microsecond precision over multi-hour runs. Canonical JSON and adapter inputs are limited to **1,048,576 UTF-8 bytes**.

### Top-level fields (all required)

| Field | Type | Constraint |
|---|---|---|
| `schema` | string | Must equal `"astro-ts-v1"` |
| `provenance` | string | Must equal `"OFFLINE_SYNTHETIC_FIXTURE"` |
| `dataset_id` | string | Non-empty identifier, at most 256 characters |
| `epoch_origin_utc` | string | Non-empty ISO-8601 UTC origin string, at most 128 characters (e.g., `"2026-12-07T00:00:00.000Z"`) |
| `instrument_profile` | object | `{ camera_name, reference_source, nominal_cadence_ms > 0, exposure_duration_ms > 0 }` |
| `tolerances` | object | See Section 2.1 |
| `reference_events` | array | Ordered list of GPS/optical reference flash events (Section 2.2) |
| `camera_frames` | array | Ordered list of camera exposure records (Section 2.3) |

Optional top-level field: `description` (string, at most 4096 characters).

### 2.1 `tolerances`

| Field | Type | Constraint |
|---|---|---|
| `max_abs_offset_ms` | number | Finite, `> 0` |
| `max_drift_rate_ppm` | number | Finite, `> 0` (parts per million, `1 ppm = 1e-6 ms/ms`) |
| `max_residual_rms_ms` | number | Finite, `> 0` |
| `min_valid_matches` | integer | `3..4096` (minimum matched pairs for OLS slope uncertainty) |
| `min_reference_quality` | number | Finite, `0 < q <= 1` |

### 2.2 `reference_events[]`

| Field | Type | Constraint |
|---|---|---|
| `event_id` | integer | `0..9007199254740991` (must be exactly representable in both readers and not be boolean) |
| `ref_time_ms` | number | Finite, `>= 0` |
| `ref_unc_ms` | number | Finite, `>= 0` (1-sigma reference timing uncertainty, ms) |
| `gps_lock` | boolean | `true` when GPS/1PPS reference is locked |
| `quality` | number | Finite, `0 <= quality <= 1` |
| `flags` | array of string | At most 32 diagnostic flags of at most 128 characters each (empty list when nominal) |

`reference_events` contains at most 4096 entries.

### 2.3 `camera_frames[]`

| Field | Type | Constraint |
|---|---|---|
| `frame_seq` | integer | `0..9007199254740991` (must be exactly representable in both readers and not be boolean) |
| `cam_time_ms` | number | Finite, `>= 0` |
| `cam_unc_ms` | number | Finite, `>= 0` (1-sigma camera timestamp uncertainty, ms) |
| `matched_event_id` | integer or `null` | `null` if no optical flash matched, or integer `0..9007199254740991` |
| `flags` | array of string | At most 32 diagnostic flags of at most 128 characters each (empty list when nominal) |

`camera_frames` contains at most 4096 entries. Across adjacent frames, at most 10,000 sequence values may be absent in total; a larger aggregate gap is rejected as `SCHEMA_ERROR` before any missing-sequence list is materialized.

## 3. Strict Schema Validation (Precedence 0 -> `SCHEMA_ERROR`)

Before any scientific verdict is computed, a reader MUST strictly validate the input:

1. Reject non-standard JSON tokens (`NaN`, `Infinity`, `-Infinity`).
2. Verify the 1,048,576-byte input limit and all required fields, exact types (booleans MUST NOT be accepted as integers or numbers), finiteness, collection limits, and value ranges above.
3. Verify `camera_frames` ordering: for every `i >= 1`:
   - `camera_frames[i].frame_seq > camera_frames[i-1].frame_seq` (strictly increasing sequence numbers; bounded gaps > 1 are legal and detected in Stage 3 as `MISSING_FRAME`, while duplicates, regressions, or more than 10,000 missing sequence values in aggregate fail closed as `SCHEMA_ERROR`).
   - `camera_frames[i].cam_time_ms > camera_frames[i-1].cam_time_ms` (strictly increasing camera timestamps; regressions fail closed as `SCHEMA_ERROR`).
4. Verify cross-reference integrity:
   - Every non-null `matched_event_id` in `camera_frames` MUST exist in `reference_events`, and no two `camera_frames` may claim the same `matched_event_id`. Violation -> `SCHEMA_ERROR`.
5. If the metrics of Section 6 later overflow or divide by zero, so that any is not finite, reject the record: such timestamps are finite but outside usable double precision.

If any check in Section 3 fails, the reader MUST fail closed with:
- `valid_schema = false`
- `verdict = "SCHEMA_ERROR"`
- `schema_errors` containing one or more descriptive error strings.

## 4. Reference Integrity Check (Precedence 1 -> `UNRELIABLE_REFERENCE`)

Disqualifying reference flags (compared case-insensitively after `.toUpperCase()`):
`CORRUPT`, `PPS_UNLOCKED`, `HOLDOVER`, `UNCALIBRATED`, `INVALID_EPOCH`, `SYNTHETIC_FAULT`.

Inspect all entries in `reference_events` in order and collect sorted unique fault codes:

1. `duplicate_event_id`: an `event_id` appears more than once.
2. `non_monotonic_event_id`: `reference_events[i].event_id <= reference_events[i-1].event_id` for any `i >= 1`.
3. `non_monotonic_ref_time`: `reference_events[i].ref_time_ms <= reference_events[i-1].ref_time_ms` for any `i >= 1`.
4. `gps_unlocked`: any event has `gps_lock === false`.
5. `low_reference_quality`: any event has `quality < tolerances.min_reference_quality`.
6. `corrupt_reference_flag`: any event carries a flag in the disqualifying set above.

If **any** reference fault is recorded, immediately emit verdict **`UNRELIABLE_REFERENCE`** (never `CONSISTENT`, `FIXED_OFFSET`, or `DRIFT_DETECTED`).

## 5. Completeness and Frame-Sequence Checks (Precedence 2 & 3)

Pair each `camera_frame` with `matched_event_id !== null` to its corresponding `reference_event` by `event_id`, yielding `matched_pairs` sorted by `event_id` ascending, with count `N = len(matched_pairs)`.

Compute:
- `missing_frame_seqs`: sorted list of all integers `s` strictly between `camera_frames[i-1].frame_seq` and `camera_frames[i].frame_seq` whenever `camera_frames[i].frame_seq - camera_frames[i-1].frame_seq > 1`.
- `unmatched_reference_ids`: sorted list of `event_id` values present in `reference_events` not claimed by any `camera_frame`.

Apply rules in exact order:
- **Precedence 2 (`INSUFFICIENT_DATA`):** If `len(reference_events) < tolerances.min_valid_matches` OR `len(camera_frames) === 0` OR (`N < tolerances.min_valid_matches` AND `len(missing_frame_seqs) === 0` AND `len(unmatched_reference_ids) === 0`) -> emit **`INSUFFICIENT_DATA`**.
- **Precedence 3 (`MISSING_FRAME`):** Else if `len(missing_frame_seqs) > 0` OR `len(unmatched_reference_ids) > 0` -> emit **`MISSING_FRAME`**.
- **Safety guard:** Else if `N < tolerances.min_valid_matches` -> emit **`INSUFFICIENT_DATA`**.

## 6. Residual, Linear Drift, and Uncertainty Formulas (Precedence 4–6)

Given `N >= 3` matched pairs `(r_i, c_i, u_r_i, u_c_i)` for `i = 0 .. N-1`:

1. Per-event residual: `d_i = c_i - r_i` (ms).
2. Combined 1-sigma per-event measurement uncertainty: `u_i = sqrt(u_c_i^2 + u_r_i^2)` (ms).
3. Mean offset and bounds:
   - `mean_offset_ms = (1/N) * sum(d_i)`
   - `min_residual_ms = min(d_i)`
   - `max_residual_ms = max(d_i)`
   - `max_abs_residual_ms = max(|d_i|)`
   - `sample_var = sum((d_i - mean_offset_ms)^2) / (N - 1)`
   - `meas_mean_var = sum(u_i^2) / (N^2)`
   - `offset_unc_ms = sqrt((sample_var / N) + meas_mean_var)`
4. Ordinary Least Squares (OLS) linear drift fit `d(r) = mean_offset_ms + slope * (r - r_bar)`:
   - `r_bar = (1/N) * sum(r_i)`
   - `S_xx = sum((r_i - r_bar)^2)` (strictly `> 0` because `r_i` is strictly increasing and `N >= 3`)
   - `S_xy = sum((r_i - r_bar) * (d_i - mean_offset_ms))`
   - `slope = S_xy / S_xx` (dimensionless ms/ms)
   - `drift_rate_ppm = slope * 1e6`
   - Fit residuals: `e_i = d_i - (mean_offset_ms + slope * (r_i - r_bar))`
   - `fit_rms_ms = sqrt(sum(e_i^2) / N)`
   - Slope 1-sigma uncertainty:
     - `s_fit_sq = sum(e_i^2) / (N - 2)`
     - `u_slope_meas_sq = sum(((r_i - r_bar)^2) * (u_i^2)) / (S_xx^2)`
     - `drift_unc_ppm = sqrt((s_fit_sq / S_xx) + u_slope_meas_sq) * 1e6`
   - `span_ms = r_{N-1} - r_0`
   - `drift_excursion_ms = slope * span_ms`

Note: Whenever `N >= 3` and `S_xx > 0` (including on `MISSING_FRAME` records with `N >= 3`), readers compute and emit the `metrics` object using the exact same formulas; otherwise `metrics` is `null`.

### Classification Precedence (when Stage 0–3 did not terminate)

- **Precedence 4 (`DRIFT_DETECTED`):** If `|drift_rate_ppm| > tolerances.max_drift_rate_ppm` -> **`DRIFT_DETECTED`**.
- **Precedence 5 (`UNRELIABLE_REFERENCE` — excess scatter):** Else if `fit_rms_ms > tolerances.max_residual_rms_ms` -> **`UNRELIABLE_REFERENCE`** with fault `excess_residual_rms_scatter`.
- **Precedence 6 (`FIXED_OFFSET`):** Else if `|mean_offset_ms| > tolerances.max_abs_offset_ms` -> **`FIXED_OFFSET`**.
- **Precedence 7 (`UNRELIABLE_REFERENCE` — point outlier):** Else if `max_abs_residual_ms > tolerances.max_abs_offset_ms` -> **`UNRELIABLE_REFERENCE`** with fault `point_residual_exceeds_tolerance`.
- **Precedence 8 (`CONSISTENT`):** Otherwise -> **`CONSISTENT`**.

## 7. Output Contract & R3 Rounding

Every reader emits a JSON object with keys:
- `schema`: `"astro-ts-v1"`
- `reader`: reader identity string (excluded from R3 equality check; logged for provenance)
- `dataset_id`: string or `null` (when schema invalid)
- `provenance`: `"OFFLINE_SYNTHETIC_FIXTURE"` or `null`
- `valid_schema`: boolean
- `verdict`: one of `CONSISTENT`, `FIXED_OFFSET`, `DRIFT_DETECTED`, `MISSING_FRAME`, `UNRELIABLE_REFERENCE`, `INSUFFICIENT_DATA`, `SCHEMA_ERROR`
- `matched_count`: integer
- `reference_count`: integer
- `camera_frame_count`: integer
- `reference_faults`: sorted list of unique strings
- `missing_frame_seqs`: sorted list of integers
- `unmatched_reference_ids`: sorted list of integers
- `schema_errors`: list of strings
- `metrics`: `null` or object with keys `mean_offset_ms`, `offset_unc_ms`, `min_residual_ms`, `max_residual_ms`, `max_abs_residual_ms`, `drift_rate_ppm`, `drift_unc_ppm`, `fit_rms_ms`, `span_ms`, `drift_excursion_ms` — each rounded to 6 decimal places (with `-0.0` normalized to `0.0`).

## 8. R2 CSV Camera-Log Adapter Format (`shoc-csv-v1`)

To verify R2 extensibility without altering core verifier logic, `adapters/csv_adapter.py` ingests a plain CSV observation log structured as:
- Metadata header lines beginning with `# key: value` for `format: shoc-csv-v1`, `dataset_id`, `provenance`, `epoch_origin_utc`, `camera_name`, `reference_source`, `nominal_cadence_ms`, `exposure_duration_ms`, `max_abs_offset_ms`, `max_drift_rate_ppm`, `max_residual_rms_ms`, `min_valid_matches`, `min_reference_quality`, and optional `description`.
- Header row: `record_type,seq_or_id,time_ms,unc_ms,matched_event_id,gps_lock,quality,flags`
- Data rows where `record_type` is `REF` or `CAM` and `flags` is `|`-delimited (empty when none).
- The adapter translates this representation into an exact canonical `astro-ts-v1` dictionary for consumption by untouched core verifiers.
