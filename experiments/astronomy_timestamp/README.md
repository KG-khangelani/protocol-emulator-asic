# G8 — Offline Astronomy Timestamp Verifier, Dual-Reader Portability & `v1.0.0` Trigger Boundary

This experiment implements **G8 (Stage B, Wave 1B)** of the Programmability Research Programme v0.2 (`D86`), inspired by SAAO SHOC high-speed optical camera timestamping (Coppejans et al., 2013, *PASP* 125:976) and SEXTA GPS-disciplined optical-LED flash timestamp verification (Barry et al., 2015, *MNRAS* 448:2344).

It enforces a strict separation between **Track 1** (offline software verification, `R2` extensibility, `R3` clean-room portability) and **Track 2** (frozen `v1.0.0` `od128-sram-v1` hardware-interface trigger boundary) so offline software analysis is never misrepresented as new silicon capability or live telescope instrumentation.

## Directory Layout

| Path | Role |
|---|---|
| `schema.md`, `schema.json` | Frozen `astro-ts-v1` specification & JSON Schema (sole shared spec for R3 readers) |
| `adapters/` | `R2` pluggable observation-record adapter registry (`AstroTsJsonAdapter`, `ShocCsvLogAdapter`) |
| `ref_verifier.py` | Clean-room Python reference verifier (Python stdlib only; no adapter imports in core logic) |
| `independent_reader.mjs` | Independent clean-room Node.js reader (Node stdlib only; zero shared code with Python) |
| `r3_compare.py` | Verbatim R3 dual-reader comparator (fails closed and emits raw diffs on any disagreement) |
| `conventional_baseline.py` | Plain mean-offset threshold-diff baseline for behavioral and complexity comparison |
| `fixtures/` | 7 primary JSON fixtures covering all 6 diagnostic verdicts, 2 R2 CSV twins, and 6 negative controls |
| `optical_witness_trigger.asm` | Track 2 frozen-`v1.0.0` (`od128-sram-v1`) GPS-1PPS / shutter-gated optical LED witness firmware (`25/128` words) |
| `track2_verify.py`, `track2_sim_cross_check.mjs` | Bit-exact dual-simulator cross-verification (`tools/od128_sim.py` vs. `web/src/studio/od128_engine.mjs`) |
| `run_demo.py` | End-to-end runner (`--write-evidence` generates `evidence/E0085-astronomy-timestamp-demo/`) |

## Track 1 — Offline Observation-Record Verifier (`OFFLINE_SYNTHETIC_FIXTURE`)

1. **Six diagnostic verdicts + fail-closed schema validation:**
   - `CONSISTENT` — reliable GPS/optical reference, complete frame sequence, offset, drift, and RMS residuals within declared tolerances.
   - `FIXED_OFFSET` — constant systematic shift (e.g., SHOC `+100 ms` shutter/readout delay) with negligible clock-rate drift.
   - `DRIFT_DETECTED` — monotonic clock-rate drift exceeding `max_drift_rate_ppm` (tested on both one-sided `+200 ppm` and zero-mean `-9 ms..+9 ms` drift).
   - `MISSING_FRAME` — dropped camera exposure sequence gap and/or unmatched optical flash event.
   - `UNRELIABLE_REFERENCE` — GPS unlocked, low quality, disqualifying reference flag (`HOLDOVER`, `CORRUPT`, `PPS_UNLOCKED`), non-monotonic reference timestamps, or excessive scatter.
   - `INSUFFICIENT_DATA` — fewer valid matched reference points than `min_valid_matches`.
   - `SCHEMA_ERROR` — fail-closed rejection of `NaN`/non-finite values, negative timestamps, out-of-order camera logs, or invalid cross-references.
2. **R2 extensibility:** `adapters/csv_adapter.py` (`shoc-csv-v1`) converts CSV camera/reference logs into canonical `astro-ts-v1` records that pass through untouched `ref_verifier.py` and `independent_reader.mjs` with exact numerical parity against their JSON twins.
3. **R3 clean-room portability:** Python and Node.js readers share **only** `schema.md`/`schema.json` and achieve `0.0` numeric delta across all fixtures. Perturbing either reader triggers immediate verbatim diff failure in `r3_compare.py`.
4. **Conventional baseline comparison:** A naive `|mean(cam - ref)| <= tol` script misses `UNRELIABLE_REFERENCE`, `MISSING_FRAME`, `INSUFFICIENT_DATA`, and zero-mean `DRIFT_DETECTED` as false-negative `OK`, and conflates one-sided `DRIFT_DETECTED` with `FIXED_OFFSET`.

## Track 2 — Frozen `v1.0.0` Substrate Boundary (`MODEL_SIMULATION`)

`optical_witness_trigger.asm` targets the unchanged frozen `v1.0.0` chip (`od128-sram-v1`, interface `0x22`, `25/128` words, zero RTL changes) and cross-verifies bit-exact across `tools/od128_sim.py` and `web/src/studio/od128_engine.mjs` across four scenarios:
- `trigger_matched_default_tx0` (`TX0=0xA5`): GPS 1PPS (`uio[7]`) + shutter gate (`uio[6]`) trigger 3 exact 10-clock optical LED pulses (`uio[0]`), an 8-bit MSB-first serial witness tag (`uio[4]`), and a 4-clock `WITNESS_DONE` strobe (`uio[2]`).
- `pps_timeout_no_trigger`: absent GPS 1PPS triggers a single 8-clock `TIMEOUT_ALARM` (`uio[3]`) with zero optical LED flashes.
- `shutter_timeout_after_pps`: absent shutter gate triggers a distinct double 4-clock `TIMEOUT_ALARM` (`uio[3]`) with zero optical LED flashes.
- `reprogrammed_witness_tag_0x5c`: same frozen binary reloaded with `TX0=0x5C` emits tag `0x5C` with zero RTL or program-word changes.

### Explicit `v1.0.0` Capability Classification (R1 / R5 Boundary)

| Classification | Capabilities / Workloads | Concrete Reason on `od128-sram-v1` |
|---|---|---|
| **`REPRESENTABLE_ON_V1`** | Bounded GPS-1PPS + shutter-gated optical LED witness flash sequence, bounded differentiated timeout alarms, reprogrammable 8-bit serial witness ID (`TX0`) | Fits in `25/128` words (`19.53%`), zero RTL changes, deterministic 0-jitter timing at 50 MHz flow target |
| **`REPRESENTABLE_WITH_HOST_ADAPTER`** | Multi-exposure calibration campaigns across minutes/hours | Host MCU/PC reloads `TX0` tag and re-arms chip between exposures while logging host UTC timestamps |
| **`UNSUPPORTED_BY_V1_ISA`** | Long-duration monotonic UTC wall-clock timekeeping | No free-running 32/64-bit hardware timestamp counter; `WAIT` max is 16-bit (`65,536` cycles = `1.31 ms` @ 50 MHz) |
| **`UNSUPPORTED_BY_V1_ISA`** | Continuous streaming frame-event capture / autonomous re-arming | Only 1-byte `RX` register (no FIFO/DMA) and single-shot `HALT` without counter increment |
| **`UNSUPPORTED_BY_V1_ISA`** | FITS header parsing, CSV/JSON log parsing, floating-point OLS drift regression | No ALU, memory indexing, or FP arithmetic; belongs in Track 1 host software |
| **`UNSUPPORTED_BY_V1_ISA`** | In-loop non-aborting timeout polling | T3 Abort-Coupling Obstruction (`WAIT_PIN` timeout jump clears loop/shift state; see `E0075`) |

## Reproduce

```powershell
.venv\Scripts\python.exe experiments\astronomy_timestamp\run_demo.py --write-evidence
.venv\Scripts\python.exe -m pytest -q -o cache_dir=build/pytest_g8 test\test_astronomy_timestamp.py
```
