# D91: Publish `v0.2` Programmability Research Report, One-Command Programme Verifier & Wave 3 Shared-Index Rollup (`G11` / `E0088`)

- **Date:** 2026-12-07
- **Status:** Adopted (`G11`, Stage D / Wave 3 — final programme closure; `0` RTL or frozen `v1.0.0` baseline edits)
- **Related:** D48, D49, D84, D85, D86, D87, D88, D89, D90, [`docs/specs/g11-programmability-research-report.md`](../specs/g11-programmability-research-report.md), [`docs/reports/programmability-research-v0.2-report.md`](../reports/programmability-research-v0.2-report.md), [`evidence/E0088-programmability-research-report/result.json`](../../evidence/E0088-programmability-research-report/result.json)
- **Requirements Addressed:** `R1` (Programmability), `R2` (Extensibility), `R3` (Portability), `R4` (Evidence integrity), `R5` (Architectural evolution)

## Context

Under [`D86`](0086-adopt-programmability-research-programme-v0.2.md) and [`docs/programme/goal-graph.json`](../programme/goal-graph.json), Wave 1 (`G7` / `E0084`, `G8` / `E0085`, `G9` / `E0086`) and Wave 2 (`G10` / `E0087`) executed with strict disjoint file ownership and zero edits to shared repository index files or frozen `v1.0.0` silicon inputs. **G11 (Stage D, Wave 3)** is the final chained integration gate that:

1. Publishes the authoritative, version-specific **Programmability Research Report (`v0.2` programme on frozen `v1.0.0`)** synthesizing `G7`–`G10` with dedicated **Negative Results & Falsified Assumptions** and **Peer Critique & External Collaboration Readiness Gate (SAAO / CASPER)** sections.
2. Ships the single-command deterministic programme verifier [`tools/verify_research_programme.py`](../../tools/verify_research_programme.py) and its positive + fail-closed tamper negative-control test suite [`test/test_research_programme.py`](../../test/test_research_programme.py).
3. Performs the single conflict-free Wave 3 rollup into shared repository index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, and `evidence/README.md`) while preserving bit-exact Atlas (`npm run data:check`) and `v1.0.0` release-readiness (`tools/verify_v1_release.py`) parity.

## Decision

1. **Adopt [`docs/reports/programmability-research-v0.2-report.md`](../reports/programmability-research-v0.2-report.md)** as the authoritative synthesis of the `v0.2` research programme (`G7`–`G11`) on frozen `v1.0.0` (`45c55f7cd95db2a883b0ffb5e864decd62d53601`, interface `0x22`, `20/20` locked IHP 130 nm `SG13CMOS5L` physical inputs):
   - Maps `R1`–`R5` directly to commands, artifacts, and SHA-256 evidence records `E0084`–`E0088`.
   - Consolidates all `G7`, `G8`, and `G10` workload classifications with strict R1 disjointness and R4 provenance separation (`OFFLINE_SYNTHETIC_FIXTURE`, `MODEL_SIMULATION`, `FPGA_SURROGATE`, `POST_ROUTE_SIGNOFF`, `UPSTREAM_OTHER_TECH`, and mandatory `FABRICATED_SILICON: NOT_EVALUATED`).
   - Foregrounds all negative results and falsified assumptions (`UNSUPPORTED_BY_V1_ISA` classes, PIO/FlexIO advantages, `E0075` `council 2'b11` PnR sign-inversion `+5.28%` / `63.82 MHz`, `E0073` Theorem T3 abort-coupling, `H3` falsification via `od128-min`, `E0085` conventional baseline blind spots, and `NOT_EVALUATED` physical/observatory limits).
   - Summarizes the R5 `v2` Evolution RFC (`PROPOSE_BOUNDED_V2_BRANCH` strictly post-18-January-2027 submission, `v1.0.0` frozen) and enforces an honest external collaboration gate before approaching SAAO or CASPER peers.
2. **Adopt [`tools/verify_research_programme.py`](../../tools/verify_research_programme.py) and [`test/test_research_programme.py`](../../test/test_research_programme.py) (`E0088`):**
   - Verifies DAG validity (`programme_goals.py validate`), cryptographic handoffs `G7`–`G10` (plus `G11` when present) and `E0084`–`E0087` SHA-256/status integrity, read-only live re-execution of `G7`–`G10` runners (zero upstream SHA-256 drift), programme pytest regression, report/rollup structural checks, and full `tools/verify_v1_release.py` (`PASS_V1_RELEASE_READINESS_AUDIT`).
   - Refuses to write passing `E0088` evidence if any gate fails or if `verify_v1_release.py` is skipped.
   - Verified with mandatory fail-closed tamper negative controls (tampered upstream handoff JSON, tampered upstream `E008x/result.json` byte or status, and report missing negative-results or collaboration-gate sections).
3. **Complete the single Wave 3 shared-index rollup:**
   - Updated `docs/state.md`, `docs/goals.md` (`G7`–`G11` **COMPLETE 2026-12-07**), `docs/backlog.md` (`G7-INV-T01` through `G11-REP-T01` **DONE 2026-12-07**), `docs/research-ledger.md` (top dated section added with `| H1 |`..`| H4 |` table rows preserved verbatim for `tools/export_atlas.mjs --check`), and `evidence/README.md` (`E0084`–`E0088` indexed).

## Verification

- `.venv\Scripts\python.exe -B tools\verify_research_programme.py --write-evidence` → `PASS_G11_PROGRAMMABILITY_RESEARCH_REPORT` (writes `evidence/E0088-programmability-research-report/{README.md,result.json}`).
- `.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider test\test_research_programme.py` → all positive and fail-closed tamper negative controls pass.
- `.venv\Scripts\python.exe -B tools\verify_v1_release.py` → `PASS_V1_RELEASE_READINESS_AUDIT` (confirming `20/20` locked physical inputs, Atlas `data:check`, Studio parity, and zero `v1.0.0` regression).
- `.venv\Scripts\python.exe -B tools\programme_goals.py check-scope G11` → `PASS_SCOPE_CLEAN`.
- `.venv\Scripts\python.exe -B tools\programme_goals.py status` → `ALL_GOALS_COMPLETE`.

## Claim Boundary

D91 and `E0088` close the `v0.2` research programme strictly on the unchanged `v1.0.0` baseline (`45c55f7`, `0x22`, `0` RTL edits). Fabricated 130 nm IHP `SG13CMOS5L` silicon, flight qualification, radiation tolerance, live observatory/telescope timing accuracy, external SAAO/CASPER partner interest or suitability, proposed post-submission `v2` (`0x23`) hardware deltas, and owner teach-back fluency (`G6` / `docs/learning/progress.json`) all remain explicitly **`NOT_EVALUATED`**.
