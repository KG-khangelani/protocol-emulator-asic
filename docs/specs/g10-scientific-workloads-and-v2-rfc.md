# G10 — Multi-Domain Scientific Workloads & R5 `v2` Evolution RFC (Stage C, Wave 2)

- **Programme:** [Programmability Research Specification v0.2](https://docs.google.com/document/d/1s6fgl5HiN8o1RkjdIvv0A8agxz9ShSYYFK5fIGMyyNg/edit?tab=t.0) · [Programme DAG](../programme/README.md) · [D86](../decisions/0086-adopt-programmability-research-programme-v0.2.md)
- **Wave / Execution mode:** **Wave 2 (chained)** — starts ONLY after `G7`, `G8`, and `G9` handoff receipts all pass verification.
- **Depends on:** `G7` (`E0084`), `G8` (`E0085`), `G9` (`E0086`).
- **Unlocks:** `G11` (Stage D).
- **Requirements addressed:** `R1` (Programmability), `R2` (Extensibility), `R4` (Evidence integrity), `R5` (Evolution).

## Scope and objective

Evaluate at least two **additional, genuinely distinct** benign scientific or educational workloads beyond the astronomy demonstrator (`G8`) using the frozen `G7` capability inventory and `G9` comparative rubric, catalog every concrete boundary failure encountered on `v1.0.0`, and author an evidence-backed **R5 `v2` Architectural Evolution RFC** deciding whether an experimental `v2` substrate is justified — and if so, specifying the smallest candidate hardware delta to evaluate later under `CHIP_COMPLETE`.

## Strict file ownership

### Owned paths (only files `G10` may create or modify)
- `experiments/scientific_workloads/` (workload adapters/programs, runner `run_suite.py`, `README.md`)
- `docs/research/v2-evolution-rfc.md`
- `test/test_scientific_workloads.py`
- `evidence/E0087-scientific-workloads-and-v2-rfc/` (including `README.md` and `result.json`)
- `docs/decisions/0090-g10-scientific-workloads-and-v2-rfc.md`
- `docs/programme/handoffs/G10-status.json`

### Forbidden paths (do NOT touch during `G10`)
- Any `v1.0.0` protected input (`src/`, `info.yaml`, `tools/production-profile.json`, `docs/releases/v1.0.0.md`, `evidence/E0045`–`E0083`, `docs/learning/progress.json`). **Note:** `G10` writes the R5 RFC; it does NOT modify production `src/` RTL!
- Upstream Wave 1 artifacts (`E0084`–`E0086`, `G7`–`G9` handoffs) — treat them as immutable inputs.
- Shared index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, `evidence/README.md`) — reserved for `G11`.

## Acceptance checks

1. **Upstream verification:** `python tools/programme_goals.py next` reports `G10` as `READY` (all 3 Wave 1 handoffs verified).
2. **At least two distinct new benign workloads (no renamed duplicates per R1):**
   - Example Workload 1 (Educational laboratory / deterministic timing bench): e.g., programmable pulse-delay / logic-analyzer stimulus-response verifier compiled to frozen `v1.0.0` (`<= 128` words) and cross-checked on `od128_sim.py` + `od128_engine.mjs`.
   - Example Workload 2 (Offline scientific sensor-log / CASPER-style timing-event boundary): e.g., bounded recorded-sensor telemetry packetization or multi-event timing capture adapter exposing both what fits on `v1.0.0` and where `v1.0.0` fails (continuous rearming / buffering / monotonic counter).
3. **R1/R2 rigor:** Each workload uses a clean documented adapter interface without modifying unrelated code, classifies cleanly into `REPRESENTABLE_ON_V1` / `REPRESENTABLE_WITH_HOST_ADAPTER` / `UNSUPPORTED_BY_V1_ISA` / `INCONCLUSIVE`, and includes negative controls.
4. **Boundary failure catalog & R5 `v2` Evolution RFC (`docs/research/v2-evolution-rfc.md`):**
   - Synthesizes every measured `v1.0.0` failure across `G7`, `G8`, `G9`, and `G10` (continuous rearming without host reload, monotonic timestamp counter, multi-byte FIFO/buffer, T3 Abort-Coupling Obstruction / `council 2'b11` PnR sign-inversion from `E0075`, and `od128-min` 7-op compression from `E0075`).
   - Makes an explicit, falsifiable recommendation (`DEFER_V2`, `PROPOSE_BOUNDED_V2_BRANCH`, or `KEEP_V1_PLUS_HOST_ADAPTER`), defines exact `CHIP_COMPLETE` evaluation gates and compatibility/migration rules if a future `v2` branch is recommended, and leaves `v1.0.0` untouched.
5. **Evidence & negative controls (`test/test_scientific_workloads.py`):** `run_suite.py --write-evidence` writes `evidence/E0087-scientific-workloads-and-v2-rfc/result.json` with `"status": "PASS_G10_WORKLOADS_AND_V2_RFC"`; tests verify malformed-workload rejection and R1 classification invariants.

## Handoff gate

```powershell
.venv\Scripts\python.exe experiments\scientific_workloads\run_suite.py --write-evidence
.venv\Scripts\python.exe -m pytest -q test\test_scientific_workloads.py
.venv\Scripts\python.exe tools\verify_v1_release.py
.venv\Scripts\python.exe tools\programme_goals.py check-scope G10
.venv\Scripts\python.exe tools\programme_goals.py write-handoff G10 --v1-check PASS_V1_RELEASE_READINESS_AUDIT --summary "<one-line summary>"
.venv\Scripts\python.exe tools\programme_goals.py status
```
