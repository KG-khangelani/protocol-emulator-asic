# G7 — Versioned `v1.0.0` Capability Inventory & Immutability Audit (Stage A, Wave 1A)

- **Programme:** [Programmability Research Specification v0.2](https://docs.google.com/document/d/1s6fgl5HiN8o1RkjdIvv0A8agxz9ShSYYFK5fIGMyyNg/edit?tab=t.0) · [Programme DAG](../programme/README.md) · [D86](../decisions/0086-adopt-programmability-research-programme-v0.2.md)
- **Wave / Execution mode:** **Wave 1A** — runs **in parallel** with `G8` and `G9`, or first in a chained sequence.
- **Depends on:** Frozen `v1.0.0` baseline (`E0083`, `20/20` locked physical inputs). Ready immediately.
- **Unlocks:** Contributes 1 of 3 prerequisites for `G10` (Stage C).
- **Requirements addressed:** `R1` (Programmability), `R4` (Evidence integrity).

## Scope and objective

Freeze a versioned, machine-checkable capability inventory for `v1.0.0` (`od128-sram-v1`, runtime ID `0x22`, frozen silicon commit `45c55f7`) that explicitly classifies every demonstrated, bounded, unsupported, and unverified claim across the repository, and proves that the historical release evidence chain (`v0.1.0`, `v0.1.1`, `v1.0.0`, `E0045`–`E0083`) remains immutable.

## Strict file ownership (zero overlap with `G8` / `G9`)

### Owned paths (only files `G7` may create or modify)
- `docs/research/v1-capability-inventory.md`
- `docs/research/v1-capability-inventory.json`
- `tools/audit_v1_inventory.py`
- `test/test_v1_inventory.py`
- `evidence/E0084-v1-capability-inventory/` (including `README.md` and `result.json`)
- `docs/decisions/0087-g7-v1-capability-inventory.md`
- `docs/programme/handoffs/G7-status.json`

### Forbidden paths (do NOT touch during `G7`)
- Any `v1.0.0` protected input (`src/`, `info.yaml`, `tools/production-profile.json`, `docs/releases/v1.0.0.md`, `docs/research/source-lock.json`, `evidence/E0045`–`E0083`, `docs/learning/progress.json`).
- Shared index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, `evidence/README.md`) — reserved for Wave 3 (`G11`) rollup so parallel sessions never conflict.
- Any path owned by `G8`, `G9`, `G10`, or `G11`.

## Acceptance checks

1. **R1 workload taxonomy:** `docs/research/v1-capability-inventory.json` (and human-readable `.md`) classifies all distinct `v1.0.0` workloads — the 12 qualified protocol/waveform families (`E0045`–`E0082`), the `E0070` bounded JSON event fixtures (`detector`, `feed_fixture`), and explicit unsupported/negative workload classes (e.g., 10BASE-T 10 Mbit/s `< 100 MHz` per `E0076`, dynamic CRC/bit-stuffing like CAN/USB-LS, continuous autonomous rearming, monotonic wall-clock UTC timestamping, FITS parsing, dynamic-`TX0` SPI target abort without `council 2'b11` per `E0073`/`E0075`) — using the four disjoint labels:
   - `REPRESENTABLE_ON_V1`
   - `REPRESENTABLE_WITH_HOST_ADAPTER`
   - `UNSUPPORTED_BY_V1_ISA`
   - `INCONCLUSIVE`
2. **No double-counting:** Each entry cites unique behavioral capability, word footprint (`<= 128`), RTL delta (`0` for `v1.0.0`), and exact evidence IDs; renamed or parameter-tweaked variants must be grouped rather than counted as new families.
3. **R4 provenance separation:** Every claim explicitly tags both execution status (`PASS`, `FAIL`, `BLOCKED`, `NOT_EVALUATED`, `NOT_APPLICABLE`) and provenance tier (`MODEL_SIMULATION`, `POST_ROUTE_SIGNOFF`, `FPGA_SURROGATE`, `FABRICATED_SILICON`, `OFFLINE_SYNTHETIC_FIXTURE`, `UPSTREAM_OTHER_TECH`). Fabricated 130 nm silicon, flight qualification, radiation tolerance, and field accuracy must be explicitly recorded as `NOT_EVALUATED`.
4. **Immutability audit:** `tools/audit_v1_inventory.py` verifies `git rev-parse v1.0.0`, all 20 locked production inputs via `tools/production_sram.py`, SHA-256 digests of all referenced `E0045`–`E0083` manifests, and writes `evidence/E0084-v1-capability-inventory/result.json` with `"status": "PASS_G7_V1_CAPABILITY_INVENTORY"`.
5. **Mandatory negative controls (`test/test_v1_inventory.py`):**
   - Rejects an inventory entry that claims `REPRESENTABLE_ON_V1` with a word count `> 128` or missing evidence file.
   - Rejects an inventory entry that promotes `FABRICATED_SILICON` from `NOT_EVALUATED` to `PASS`.
   - Rejects a tampered SHA-256 digest in a referenced `v1.0.0` manifest.

## Handoff gate

Run all commands below, then emit `docs/programme/handoffs/G7-status.json`:

```powershell
.venv\Scripts\python.exe tools\audit_v1_inventory.py --write-evidence
.venv\Scripts\python.exe -m pytest -q test\test_v1_inventory.py
.venv\Scripts\python.exe tools\verify_v1_release.py
.venv\Scripts\python.exe tools\programme_goals.py check-scope G7
.venv\Scripts\python.exe tools\programme_goals.py write-handoff G7 --v1-check PASS_V1_RELEASE_READINESS_AUDIT --summary "<one-line summary>"
.venv\Scripts\python.exe tools\programme_goals.py status
```
