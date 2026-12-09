# D88: Record G8 Offline Astronomy Timestamp Verifier, Clean-Room Dual-Reader Portability & `v1.0.0` Optical-Witness Trigger Boundary

- **Date:** 2026-12-07
- **Status:** Adopted (`G8`, Stage B / Wave 1B — zero RTL or `v1.0.0` baseline changes)
- **Related:** D48, D86, [`docs/specs/g8-astronomy-timestamp-demo.md`](../specs/g8-astronomy-timestamp-demo.md), [`evidence/E0085-astronomy-timestamp-demo/result.json`](../../evidence/E0085-astronomy-timestamp-demo/result.json)

## Context

Under the Programmability Research Programme v0.2 (`D86`), **G8 (Stage B, Wave 1B)** evaluates programmability (`R1`), extensibility (`R2`), clean-room portability (`R3`), and evidence integrity (`R4`) on a concrete scientific domain inspired by ground-based optical-astronomy timestamp verification — specifically SAAO SHOC (Coppejans et al., 2013) and SEXTA (Barry et al., 2015) GPS-disciplined optical-LED flash checks — while keeping offline software analysis strictly separate from frozen `v1.0.0` ASIC timing capability.

## Decision

1. **Freeze Track 1 (`OFFLINE_SYNTHETIC_FIXTURE`) under schema `astro-ts-v1`:**
   - Adopt [`experiments/astronomy_timestamp/schema.md`](../../experiments/astronomy_timestamp/schema.md) and [`schema.json`](../../experiments/astronomy_timestamp/schema.json) defining strict RFC 8259 validation (`SCHEMA_ERROR`), deterministic reference-integrity gating (`UNRELIABLE_REFERENCE`), completeness/gap checks (`INSUFFICIENT_DATA`, `MISSING_FRAME`), and OLS linear drift + 1-sigma uncertainty classification (`DRIFT_DETECTED`, `FIXED_OFFSET`, `CONSISTENT`).
   - Implement an `R2` pluggable adapter layer under [`experiments/astronomy_timestamp/adapters/`](../../experiments/astronomy_timestamp/adapters/) supporting both native JSON (`astro-ts-v1-json`) and SHOC-inspired CSV camera logs (`shoc-csv-v1`) without modifying core verification logic.
   - Implement two completely independent clean-room readers (`R3`) sharing only the frozen specification: Python [`ref_verifier.py`](../../experiments/astronomy_timestamp/ref_verifier.py) (stdlib only) and Node.js [`independent_reader.mjs`](../../experiments/astronomy_timestamp/independent_reader.mjs) (Node stdlib only), compared verbatim without normalization by [`r3_compare.py`](../../experiments/astronomy_timestamp/r3_compare.py).
   - Benchmark and contrast against a plain conventional mean-threshold baseline ([`conventional_baseline.py`](../../experiments/astronomy_timestamp/conventional_baseline.py)), documenting exact false negatives (`UNRELIABLE_REFERENCE`, `MISSING_FRAME`, `INSUFFICIENT_DATA`, zero-mean `DRIFT_DETECTED`) and conflated drift (`DRIFT_DETECTED` vs. `FIXED_OFFSET`).

2. **Freeze Track 2 (`MODEL_SIMULATION`) optical-witness trigger witness on unchanged `v1.0.0`:**
   - Implement [`experiments/astronomy_timestamp/optical_witness_trigger.asm`](../../experiments/astronomy_timestamp/optical_witness_trigger.asm) (`25/128` words on `od128-sram-v1`, interface `0x22`, `0` assembler warnings, `0` RTL edits) realizing a bounded GPS-1PPS + camera-shutter gated 3-pulse optical LED witness burst, reprogrammable 8-bit serial event tag (`TX0`), and differentiated bounded timeout alarms (`1x 8`-clock for absent GPS 1PPS; `2x 4`-clock for absent shutter gate).
   - Cross-verify all four scenarios bit-exact across `tools/od128_sim.py` and `web/src/studio/od128_engine.mjs`.

3. **Record the explicit `v1.0.0` substrate boundary as an input to `G10` (`R5`):**
   - `REPRESENTABLE_ON_V1`: bounded deterministic optical-witness pulse generation, differentiated timeout alarms, and 8-bit runtime-reprogrammable witness tags.
   - `REPRESENTABLE_WITH_HOST_ADAPTER`: multi-exposure campaigns where host software reloads `TX0` tags and records wall-clock UTC metadata between exposures.
   - `UNSUPPORTED_BY_V1_ISA`: long-duration monotonic UTC wall-clock timekeeping (no 32/64-bit hardware counter; 16-bit `WAIT` max `65,536` cycles = `1.31 ms` @ 50 MHz), continuous streaming multi-frame capture/re-arming without host reload (1-byte `RX` register, no FIFO/DMA), FITS/log parsing & floating-point OLS regression, and in-loop non-aborting timeout polling (`E0075` T3).

## Verification

- `experiments/astronomy_timestamp/run_demo.py --write-evidence` emits `evidence/E0085-astronomy-timestamp-demo/result.json` with `"status": "PASS_G8_ASTRONOMY_TIMESTAMP_DEMO"`, `0.0` max numeric delta between Python and Node.js readers across all fixtures, `6/6` required verdicts covered, `4/4` Track 2 scenarios bit-exact across Python and Node.js simulators, and `PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM`.
- `test/test_astronomy_timestamp.py` verifies all positive fixtures, R2 CSV/JSON parity, custom R2 adapter registration, conventional baseline blind spots, mandatory injected R3 reader-disagreement fail-closed diff, malformed/NaN/negative/out-of-order/corrupt-reference controls, and Track 2 bit-exact simulation parity.

## Claim Boundary

Track 1 evidence is strictly `OFFLINE_SYNTHETIC_FIXTURE` with zero live observatory or telescope network connections. Track 2 evidence is cycle-exact `MODEL_SIMULATION` on the frozen `v1.0.0` ISA (`50 MHz` flow target, not a fabricated Fmax guarantee). Fabricated silicon measurements and live observatory instrumentation remain `NOT_EVALUATED`.

## 2026-12-09 maintenance requalification (PR #21)

Retain the original E0085 result, report, and handoff byte-for-byte under
`evidence/E0085-astronomy-timestamp-demo/history/2026-12-07/`. Qualify the bounded
readers and Unicode/compact-JSON fixes through a fresh demo run, regression
tests, release audit, and regenerated G8 handoff; do not reuse the original run
as proof of patched behavior. The [requalification record](../../evidence/E0085-astronomy-timestamp-demo/requalification-2026-12-09.md)
records the commands and failures. Track 1/Track 2 claim boundaries are unchanged.
