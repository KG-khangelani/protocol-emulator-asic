# E0085 — G8 Offline Astronomy Timestamp Verifier, Dual-Reader Portability & `v1.0.0` Trigger Boundary

**Requalified 2026-12-25 for the repository audit fixes.** The current
`result.json` was freshly generated with the stricter readers; every verdict,
delta and trace is unchanged. The run it replaces is retained byte-for-byte:
[result](history/2026-12-24-piped-input/result.json),
[report](history/2026-12-24-piped-input/README.md) and
[receipt](history/2026-12-24-piped-input/G8-status.json). See the
[requalification record](requalification-2026-12-25.md).

**Requalified 2026-12-24 for the Linux piped-input repair.** That
run used the repaired Node scripts; every verdict, delta and trace was
unchanged. The run it replaces is retained
byte-for-byte: [result](history/2026-12-09-lone-surrogates/result.json),
[report](history/2026-12-09-lone-surrogates/README.md) and
[receipt](history/2026-12-09-lone-surrogates/G8-status.json). See the
[requalification record](requalification-2026-12-24.md).

**Requalified 2026-12-09 for PR #21, including the lone-surrogate follow-up.**
That run used the repaired readers
and compact UTF-8 handoff. The original 2026-12-07
[result](history/2026-12-07/result.json), [report](history/2026-12-07/README.md),
and [handoff](history/2026-12-07/G8-status.json) remain unchanged. The earlier
compact-UTF-8 [run](history/2026-12-09-compact-utf8/result.json),
[report](history/2026-12-09-compact-utf8/README.md), and
[receipt](history/2026-12-09-compact-utf8/G8-status.json) are also retained
byte-for-byte. See the [requalification record](requalification-2026-12-09.md).

- **Status:** `PASS_G8_ASTRONOMY_TIMESTAMP_DEMO`
- **Decision:** [`D88`](../../docs/decisions/0088-g8-astronomy-timestamp-demo.md)
- **Frozen `v1.0.0` Production Lock:** `PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM` (`od128-sram`, run `43348171110`, `0` RTL edits)

## Provenance Tier Separation (R4)

| Track | Provenance Tier | Scope |
|---|---|---|
| **Track 1** — Offline Observation-Record Verifier (`astro-ts-v1`) | `OFFLINE_SYNTHETIC_FIXTURE` | Synthetic SHOC/SEXTA-inspired fixtures, R2 JSON/CSV adapters, R3 clean-room Python + Node.js readers, conventional baseline comparison (zero live observatory connections) |
| **Track 2** — Frozen `v1.0.0` Optical-Witness Trigger Boundary | `MODEL_SIMULATION` | `25/128`-word `od128-sram-v1` firmware verified bit-exact on `tools/od128_sim.py` and `web/src/studio/od128_engine.mjs` |

## Track 1 — Dual-Reader (`R3`) & Baseline Comparison (`OFFLINE_SYNTHETIC_FIXTURE`)

- **Required verdicts covered:** `6/6` (`CONSISTENT, DRIFT_DETECTED, FIXED_OFFSET, INSUFFICIENT_DATA, MISSING_FRAME, UNRELIABLE_REFERENCE`)
- **R3 max numeric delta (Python vs. Node.js):** `0.0` (`0` disagreements across all fixtures)
- **R2 CSV/JSON adapter parity:** `2/2` exact match without touching core verifier code

| Fixture | Expected | Python | Node.js | Max Delta | Mean Offset (ms) | Drift (ppm) | Conventional Baseline |
|---|---|---|---|---:|---:|---:|---|
| `consistent.json` | `CONSISTENT` | `CONSISTENT` | `CONSISTENT` | `0.0` | `0.120 ± 0.036` | `1.21 ± 12.69` | `OK` |
| `fixed_offset.json` | `FIXED_OFFSET` | `FIXED_OFFSET` | `FIXED_OFFSET` | `0.0` | `100.120 ± 0.036` | `1.21 ± 12.69` | `OFFSET_EXCEEDED` |
| `drift_detected.json` | `DRIFT_DETECTED` | `DRIFT_DETECTED` | `DRIFT_DETECTED` | `0.0` | `9.010 ± 1.912` | `199.70 ± 1.32` | `OFFSET_EXCEEDED` |
| `drift_zero_mean.json` | `DRIFT_DETECTED` | `DRIFT_DETECTED` | `DRIFT_DETECTED` | `0.0` | `0.000 ± 1.918` | `200.24 ± 1.33` | `OK` |
| `missing_frame.json` | `MISSING_FRAME` | `MISSING_FRAME` | `MISSING_FRAME` | `0.0` | `0.110 ± 0.038` | `-0.49 ± 12.54` | `OK` |
| `unreliable_reference.json` | `UNRELIABLE_REFERENCE` | `UNRELIABLE_REFERENCE` | `UNRELIABLE_REFERENCE` | `0.0` | `—` | `—` | `OK` |
| `insufficient_data.json` | `INSUFFICIENT_DATA` | `INSUFFICIENT_DATA` | `INSUFFICIENT_DATA` | `0.0` | `—` | `—` | `OK` |

**Conventional baseline finding:** Plain mean-threshold baseline missed 4 fault datasets as OK (shoc-syn-drift-zero-mean-004, shoc-syn-missing-frame-005, shoc-syn-unreliable-ref-006, shoc-syn-insufficient-data-007) and conflated 1 drift dataset with FIXED_OFFSET (shoc-syn-drift-003).

### Track 1 Mandatory Negative Controls

| Control | Outcome | Status |
|---|---|---|
| `json_negative:nan_timestamp.json` | Python=`SCHEMA_ERROR`, Node=`SCHEMA_ERROR` (fail-closed, not `CONSISTENT`) | `PASS` |
| `json_negative:negative_timestamp.json` | Python=`SCHEMA_ERROR`, Node=`SCHEMA_ERROR` (fail-closed, not `CONSISTENT`) | `PASS` |
| `json_negative:out_of_order_camera.json` | Python=`SCHEMA_ERROR`, Node=`SCHEMA_ERROR` (fail-closed, not `CONSISTENT`) | `PASS` |
| `json_negative:corrupt_ref_flag.json` | Python=`UNRELIABLE_REFERENCE`, Node=`UNRELIABLE_REFERENCE` (fail-closed, not `CONSISTENT`) | `PASS` |
| `json_negative:empty_references.json` | Python=`INSUFFICIENT_DATA`, Node=`INSUFFICIENT_DATA` (fail-closed, not `CONSISTENT`) | `PASS` |
| `csv_negative:malformed_csv_missing_header.csv` | Rejected by adapter (`AdapterError`): `experiments/astronomy_timestamp/fixtures/negative_controls/malformed_csv_missing_header.csv: missing required shoc-csv-v1 metadata keys: camera_name, epoch_origin_utc, exposure_duration_ms, max_abs_offset_ms, max_drift_rate_ppm, max_residual_rms_ms, min_reference_quality, min_valid_matches, nominal_cadence_ms, provenance, reference_source` | `PASS` |
| `injected_r3_reader_disagreement` | `agree=False`, verbatim diff fields=`metrics.mean_offset_ms, verdict` | `PASS` |

## Track 2 — Frozen `v1.0.0` Optical-Witness Trigger Boundary (`MODEL_SIMULATION`)

- **Program:** `experiments/astronomy_timestamp/optical_witness_trigger.asm` (`25/128` words = `19.53%`, `0` assembler warnings, `0` RTL edits)
- **Binary SHA-256:** `4f3a71b63dec6e290ea551cf2a77b0df852005b736a5b9fef7860a0a55853cac`
- **Cross-checked simulators:** `tools/od128_sim.py` vs. `web/src/studio/od128_engine.mjs`

| Scenario | `TX0` | Halt Edge | Terminal | LED Pulses (clks) | Tag Decoded | Alarm Pulses (clks) | Py vs. JS Trace SHA-256 |
|---|---|---:|---|---|---|---|---|
| `trigger_matched_default_tx0` | `0xa5` | `151` | `HALTED` | `[10, 10, 10]` | `0xa5` | `[]` | `EXACT` (`5afe72fd6811d707...`) |
| `pps_timeout_no_trigger` | `0xa5` | `52` | `HALTED` | `[]` | `—` | `[8]` | `EXACT` (`3e7fe86b678da2e3...`) |
| `shutter_timeout_after_pps` | `0xa5` | `47` | `HALTED` | `[]` | `—` | `[4, 4]` | `EXACT` (`76c8f6db4f74164a...`) |
| `reprogrammed_witness_tag_0x5c` | `0x5c` | `153` | `HALTED` | `[10, 10, 10]` | `0x5c` | `[]` | `EXACT` (`6730790363e17e42...`) |

### Frozen `v1.0.0` Substrate Boundary (Input to `G10` / `R5`)

- **`REPRESENTABLE_ON_V1`:** Bounded GPS-1PPS + shutter-gated optical LED witness flash sequence (`10`-clock HIGH/LOW, zero jitter at 50 MHz flow target), bounded differentiated timeout alarms (`1x 8`-clock vs `2x 4`-clock), and reprogrammable 8-bit serial event tag (`TX0`).
- **`REPRESENTABLE_WITH_HOST_ADAPTER`:** Multi-exposure calibration campaigns where host software reloads `TX0` tags and records wall-clock UTC metadata between exposures.
- **`UNSUPPORTED_BY_V1_ISA`:** Long-duration monotonic UTC wall-clock timekeeping (no 32/64-bit hardware counter; 16-bit `WAIT` max `65,536` cycles = `1.31 ms` @ 50 MHz), continuous streaming capture/re-arming without host reload (no FIFO/DMA), FITS/log parsing & floating-point OLS regression, and in-loop non-aborting timeout polling (`E0075` T3).

## Claim Boundary

Track 1 results use strictly offline synthetic fixtures (`OFFLINE_SYNTHETIC_FIXTURE`) with zero live telescope or observatory hardware connections. Track 2 results are cycle-exact model simulations (`MODEL_SIMULATION`) against the frozen `v1.0.0` ISA (`od128-sram-v1`); fabricated silicon and physical telescope timing measurements remain `NOT_EVALUATED`.
