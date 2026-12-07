# D86: Adopt Programmability Research Programme v0.2 as a Chained & Parallel Non-Overlapping Goal DAG (`G7`–`G11`)

- **Date:** 2026-12-07
- **Status:** Adopted (planning & coordination contract; no RTL or `v1.0.0` baseline changes)
- **Related:** D49, D69, D84, D85, [Research Specification v0.2 (Google Doc)](https://docs.google.com/document/d/1s6fgl5HiN8o1RkjdIvv0A8agxz9ShSYYFK5fIGMyyNg/edit?tab=t.0)

## Context

With `v1.0.0` frozen and verified (`E0082`–`E0083`, `20/20` locked `v0.1.0` physical inputs intact, 12 zero-RTL protocol/waveform families), the post-`v1.0.0` research specification (*Programmability as a research substrate*, v0.2) defines a four-stage programme (Stages A–D) examining programmability (`R1`), extensibility (`R2`), clean-room portability (`R3`), evidence integrity (`R4`), and architecture evolution (`R5`), using ground-based optical astronomy timestamp verification (SAAO SHOC / SEXTA prior art) and programmable-I/O comparisons (Raspberry Pi PIO, NXP FlexIO, RISC-V Sail).

Review of v0.2 identified five improvements, applied directly to the specification document:
1. Grounded Section 02 in the exact verified `v1.0.0` hardware/formal/STA parameters and structural limits (`od128-sram-v1`, 128 words, `E0070`–`E0083`).
2. Made `R1`–`R5` mechanically testable (disjoint R1 workload labels, clean-room R3 dual-reader mismatch controls, R4 provenance tiers aligned with `docs/research/evaluation-contract.md`).
3. Split Section 04 (Astronomy) into **Track 1 (offline software verifier)** and **Track 2 (frozen `v1.0.0` optical-witness trigger boundary)** to bridge the astronomy domain cleanly to the ASIC substrate without conflating software analysis with silicon capability.
4. Operationalized Section 05 into a 4-axis PIO/FlexIO/Sail comparative rubric including a Sail-inspired machine-readable ISA reference spec (`od128-isa-reference-v1.json`).
5. Restructured the linear Stage A–D waterfall into a **3-Wave DAG (`G7`–`G11`)** so non-overlapping work can execute either simultaneously across separate sessions or sequentially in a single chained run.

## Decision

1. **Adopt goals `G7`–`G11`** in [`docs/programme/goal-graph.json`](../programme/goal-graph.json) with frozen acceptance contracts under `docs/specs/g7`–`g11`:
   - **Wave 1 (Parallel, zero-overlap):**
     - `G7` (Stage A — `v1.0.0` Capability Inventory & Immutability Audit, reserved `E0084` / `D87`)
     - `G8` (Stage B — Offline Astronomy Timestamp Verifier & `v1.0.0` Trigger Boundary, reserved `E0085` / `D88`)
     - `G9` (Comparative Programmable-I/O Study & Sail-Style ISA Reference Spec, reserved `E0086` / `D89`)
   - **Wave 2 (Chained on `G7` + `G8` + `G9`):**
     - `G10` (Stage C — Multi-Domain Scientific Workloads & R5 `v2` Evolution RFC, reserved `E0087` / `D90`)
   - **Wave 3 (Chained on `G10`):**
     - `G11` (Stage D — Research Report, One-Command Programme Verifier & Shared-Index Rollup, reserved `E0088` / `D91`)
2. **Enforce strict multi-session isolation via [`tools/programme_goals.py`](../../tools/programme_goals.py) and [`test/test_programme_goals.py`](../../test/test_programme_goals.py):**
   - Every goal has strictly disjoint `owned_paths`, pre-reserved evidence/decision IDs, and an atomic SHA-256-verified handoff receipt (`docs/programme/handoffs/G<n>-status.json`).
   - `G7`–`G10` are forbidden from editing shared index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, `evidence/README.md`) or `docs/research/source-lock.json`; `G11` performs the single conflict-free index rollup.
   - All `v1.0.0` physical inputs (`src/`, `info.yaml`, `tools/production-profile.json`, `docs/releases/v1.0.0.md`, `evidence/E0045`–`E0083`) remain strictly immutable across `G7`–`G11`, verified at every handoff by `tools/verify_v1_release.py`.

## Claim Boundary

D86 establishes the research programme plan, frozen contracts, and coordination tooling only. It supplies no new hardware qualification, astronomy results, or comparative evidence; those claims remain `NOT_EVALUATED` until `G7`–`G11` execute and pass their respective gates.
