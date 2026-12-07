# G8 — Offline Astronomy Timestamp Verifier, Dual-Reader Portability & `v1.0.0` Trigger Boundary (Stage B, Wave 1B)

- **Programme:** [Programmability Research Specification v0.2](https://docs.google.com/document/d/1s6fgl5HiN8o1RkjdIvv0A8agxz9ShSYYFK5fIGMyyNg/edit?tab=t.0) · [Programme DAG](../programme/README.md) · [D86](../decisions/0086-adopt-programmability-research-programme-v0.2.md)
- **Wave / Execution mode:** **Wave 1B** — runs **in parallel** with `G7` and `G9`, or second in a chained sequence.
- **Depends on:** Frozen `v1.0.0` baseline (`E0083`, `20/20` locked physical inputs). Ready immediately.
- **Unlocks:** Contributes 1 of 3 prerequisites for `G10` (Stage C).
- **Requirements addressed:** `R1` (Programmability), `R2` (Extensibility), `R3` (Portability), `R4` (Evidence integrity).

## Scope and objective

Build an independently reviewable offline optical-astronomy timestamp-verification demonstrator inspired by SAAO SHOC (Coppejans et al., 2013) and SEXTA (Barry et al., 2015) prior art, explicitly separating **Track 1 (software analysis & R3 portability boundary)** from **Track 2 (frozen `v1.0.0` hardware-interface timing boundary)** so scientific relevance is never misrepresented as new silicon capability or live observatory instrumentation.

## Strict file ownership (zero overlap with `G7` / `G9`)

### Owned paths (only files `G8` may create or modify)
- `experiments/astronomy_timestamp/` (schema, synthetic fixtures, Python reference verifier, independent Node.js/JS clean-room reader, conventional baseline comparator, Track 2 `od128-sram-v1` optical-witness trigger firmware & simulation harness, runner `run_demo.py`, `README.md`)
- `test/test_astronomy_timestamp.py`
- `evidence/E0085-astronomy-timestamp-demo/` (including `README.md` and `result.json`)
- `docs/decisions/0088-g8-astronomy-timestamp-demo.md`
- `docs/programme/handoffs/G8-status.json`

### Forbidden paths (do NOT touch during `G8`)
- Any `v1.0.0` protected input (`src/`, `info.yaml`, `tools/production-profile.json`, `docs/releases/v1.0.0.md`, `docs/research/source-lock.json`, `evidence/E0045`–`E0083`, `docs/learning/progress.json`).
- Shared index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, `evidence/README.md`) — reserved for Wave 3 (`G11`).
- Any path owned by `G7`, `G9`, `G10`, or `G11`.

## Acceptance checks

### Track 1 — Offline observation-record verifier (Provenance: `OFFLINE_SYNTHETIC_FIXTURE`)
1. **Versioned schema (`astro-ts-v1`):** Documented JSON schema and synthetic SHOC/SEXTA-inspired fixtures representing camera exposure timestamp logs paired with independent optical/GPS reference events (zero live telescope connections).
2. **Diagnostic verdict coverage:** Fixtures and classifiers cleanly distinguish all six required outcomes with explicit uncertainty bounds:
   - `CONSISTENT` (within declared tolerance)
   - `FIXED_OFFSET` (constant systematic offset beyond tolerance, e.g., integer-frame or shutter-delay shift)
   - `DRIFT_DETECTED` (monotonic clock-rate drift exceeding tolerance)
   - `MISSING_FRAME` (dropped/unmatched exposure sequence gap)
   - `UNRELIABLE_REFERENCE` (corrupted/non-monotonic/low-quality GPS/optical reference record)
   - `INSUFFICIENT_DATA` (too few valid matched reference events to decide)
3. **R2 extensibility contract:** Pluggable adapter boundary (`experiments/astronomy_timestamp/adapters/`) documented so a second observation-record format (e.g., CSV vs. JSON camera log) plugs in without modifying core comparison logic, plus malformed-input negative controls.
4. **R3 clean-room portability:** Two completely separate implementations sharing ONLY the frozen schema and written spec:
   - Python reference verifier (`experiments/astronomy_timestamp/ref_verifier.py`)
   - Independent Node.js/JS reader (`experiments/astronomy_timestamp/independent_reader.mjs`)
   Both must produce identical diagnostic verdicts and numeric residuals across every public fixture. Any disagreement must be reported verbatim (never normalized away).
5. **Conventional software baseline comparison:** Compare output clarity, failure-mode handling, and runtime/complexity against a plain conventional threshold-diff baseline script (explicitly noting where the naive baseline misses `UNRELIABLE_REFERENCE` or `DRIFT_DETECTED` vs. `FIXED_OFFSET`).

### Track 2 — Frozen `v1.0.0` substrate boundary (Provenance: `MODEL_SIMULATION`)
6. **Hardware-interface trigger witness:** Implement one bounded optical-witness / GPS-1PPS shutter-gated LED pulse firmware program (`<= 128` words, zero RTL changes) for frozen `od128-sram-v1`, verify it bit-exact on `tools/od128_sim.py` (and `od128_engine.mjs` or RTL if available), and explicitly document where `v1.0.0` stops (long-duration UTC timekeeping, continuous streaming frame capture, FITS metadata parsing → `UNSUPPORTED_BY_V1_ISA` inputs for `G10` / `R5`).

### Mandatory negative controls (`test/test_astronomy_timestamp.py`)
7. **Injected reader-disagreement control:** Deliberately perturb one reader's output and confirm the R3 comparator fails closed and surfaces the exact verbatim diff.
8. **Malformed/missing-reference controls:** Confirm NaN/negative/out-of-order timestamps and corrupt reference flags fail closed into `UNRELIABLE_REFERENCE`, `INSUFFICIENT_DATA`, or schema rejection rather than `CONSISTENT`.
9. **Evidence output:** `run_demo.py --write-evidence` writes `evidence/E0085-astronomy-timestamp-demo/result.json` with `"status": "PASS_G8_ASTRONOMY_TIMESTAMP_DEMO"` and separates Track 1 (`OFFLINE_SYNTHETIC_FIXTURE`) from Track 2 (`MODEL_SIMULATION`).

## Handoff gate

```powershell
.venv\Scripts\python.exe experiments\astronomy_timestamp\run_demo.py --write-evidence
.venv\Scripts\python.exe -m pytest -q test\test_astronomy_timestamp.py
.venv\Scripts\python.exe tools\verify_v1_release.py
.venv\Scripts\python.exe tools\programme_goals.py check-scope G8
.venv\Scripts\python.exe tools\programme_goals.py write-handoff G8 --v1-check PASS_V1_RELEASE_READINESS_AUDIT --summary "<one-line summary>"
.venv\Scripts\python.exe tools\programme_goals.py status
```
