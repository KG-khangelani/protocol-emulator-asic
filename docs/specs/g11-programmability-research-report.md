# G11 — Version-Specific Research Report, Programme Verifier & Shared-Index Rollup (Stage D, Wave 3)

- **Programme:** [Programmability Research Specification v0.2](https://docs.google.com/document/d/1s6fgl5HiN8o1RkjdIvv0A8agxz9ShSYYFK5fIGMyyNg/edit?tab=t.0) · [Programme DAG](../programme/README.md) · [D86](../decisions/0086-adopt-programmability-research-programme-v0.2.md)
- **Wave / Execution mode:** **Wave 3 (final chained integration)** — starts ONLY after `G10` (and transitively `G7`–`G9`) handoff receipts pass verification.
- **Depends on:** `G10` (`E0087`) — transitively `G7` (`E0084`), `G8` (`E0085`), `G9` (`E0086`).
- **Requirements addressed:** `R1`, `R2`, `R3`, `R4`, `R5` (complete programme closure).

## Scope and objective

Publish the version-specific **Programmability Research Report (`v0.2` programme on `v1.0.0` baseline)** with explicit negative results, peer-critique readiness, and an honest external-collaboration gate (CASPER / SAAO), ship a single-command reproducibility verifier (`tools/verify_research_programme.py`) covering `E0084`–`E0088`, and perform the **single conflict-free rollup** into shared repository index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, `evidence/README.md`).

## Strict file ownership

### Owned paths (files `G11` creates or modifies)
- `docs/reports/programmability-research-v0.2-report.md`
- `tools/verify_research_programme.py`
- `test/test_research_programme.py`
- `evidence/E0088-programmability-research-report/` (including `README.md` and `result.json`)
- `docs/decisions/0091-g11-programmability-research-report.md`
- `docs/programme/handoffs/G11-status.json`
- **Authorized shared-index rollup (Wave 3 only):** `docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md` (preserving `H1`–`H4` table format for `tools/export_atlas.mjs`!), and `evidence/README.md`.

### Forbidden paths (do NOT touch during `G11`)
- Any `v1.0.0` protected input (`src/`, `info.yaml`, `tools/production-profile.json`, `docs/releases/v1.0.0.md`, `docs/research/source-lock.json`, `evidence/E0045`–`E0083`, `docs/learning/progress.json`).
- Upstream evidence outputs `E0084`–`E0087` (audit them read-only; do not rewrite historical results).

## Acceptance checks

1. **Upstream verification:** `python tools/programme_goals.py next` reports `G11` as `READY` (`G7`–`G10` handoffs all cryptographically verified).
2. **Version-specific research report (`docs/reports/programmability-research-v0.2-report.md`):**
   - Synthesizes `G7`–`G10` with exact links to every artifact, command, and SHA-256 manifest.
   - Dedicated **Negative Results & Falsified Assumptions** section (explicitly listing `UNSUPPORTED_BY_V1_ISA` workloads, where PIO/FlexIO outperform `od128-sram-v1`, `E0075` PnR sign-inversion, and `NOT_EVALUATED` physical/observatory claims).
   - Dedicated **Peer Critique & Collaboration Readiness Gate** explicitly stating what scientific questions and independent measurements are required *before* approaching external collaborators (e.g., SAAO / CASPER).
3. **One-command programme verifier (`tools/verify_research_programme.py`):**
   - Runs `tools/verify_v1_release.py` (proving `v1.0.0` zero-regression),
   - Re-verifies `G7` (`audit_v1_inventory.py`), `G8` (`astronomy_timestamp/run_demo.py`), `G9` (`check_isa_spec_conformance.py`), and `G10` (`scientific_workloads/run_suite.py`),
   - Validates all handoffs via `tools/programme_goals.py status`,
   - Writes `evidence/E0088-programmability-research-report/result.json` with `"status": "PASS_G11_PROGRAMMABILITY_RESEARCH_REPORT"`.
4. **Shared-index rollup & Atlas parity:** Updates `docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, and `evidence/README.md`, confirming `npm run data:check` (Atlas) and `tools/verify_v1_release.py` stay 100% green.
5. **Mandatory negative controls (`test/test_research_programme.py`):** Verifies that a tampered upstream handoff or evidence file causes `verify_research_programme.py` to fail closed.

## Handoff gate

```powershell
.venv\Scripts\python.exe tools\verify_research_programme.py --write-evidence
.venv\Scripts\python.exe -m pytest -q test\test_research_programme.py
.venv\Scripts\python.exe tools\verify_v1_release.py
.venv\Scripts\python.exe tools\programme_goals.py write-handoff G11 --v1-check PASS_V1_RELEASE_READINESS_AUDIT --summary "<one-line summary>"
.venv\Scripts\python.exe tools\programme_goals.py status
```
