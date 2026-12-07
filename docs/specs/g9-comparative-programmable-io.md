# G9 — Comparative Programmable-I/O Study & Sail-Style Executable ISA Spec (Wave 1C)

- **Programme:** [Programmability Research Specification v0.2](https://docs.google.com/document/d/1s6fgl5HiN8o1RkjdIvv0A8agxz9ShSYYFK5fIGMyyNg/edit?tab=t.0) · [Programme DAG](../programme/README.md) · [D86](../decisions/0086-adopt-programmability-research-programme-v0.2.md)
- **Wave / Execution mode:** **Wave 1C** — runs **in parallel** with `G7` and `G8`, or third in a chained sequence.
- **Depends on:** Frozen `v1.0.0` baseline (`E0083`, `E0055`, `S9`, `tools/od128_sim.py`, `web/src/studio/od128_engine.mjs`). Ready immediately.
- **Unlocks:** Contributes 1 of 3 prerequisites for `G10` (Stage C).
- **Requirements addressed:** `R1` (Programmability), `R3` (Portability), `R4` (Evidence integrity).

## Scope and objective

Address Section 05 of Research Specification v0.2 with two concrete deliverables:
1. A disciplined, source-pinned comparative evaluation of `od128-sram-v1` against **Raspberry Pi PIO** and **NXP FlexIO** across four explicit rubric axes — strictly separating `MEASURED` repository evidence (including `E0055`'s PIO SPI-target abort comparison) from `UPSTREAM_OTHER_TECH` vendor specifications, with zero premature superiority claims.
2. A **RISC-V Sail-inspired machine-readable ISA reference specification** (`docs/specs/od128-isa-reference-v1.json`) decoupled from RTL and simulator code, paired with an automated conformance checker proving that the assembler (`tools/assembler.py`), Python simulator (`tools/od128_sim.py`), and JavaScript engine (`web/src/studio/od128_engine.mjs`) agree verbatim across canonical instruction-level and boundary conformance vectors.

## Strict file ownership (zero overlap with `G7` / `G8`)

### Owned paths (only files `G9` may create or modify)
- `docs/research/comparative-programmable-io.md`
- `docs/research/comparative-source-lock.json` *(separate from `docs/research/source-lock.json`, which is locked by `tools/check_project.py`)*
- `docs/specs/od128-isa-reference-v1.json`
- `tools/check_isa_spec_conformance.py`
- `test/test_isa_spec_conformance.py`
- `evidence/E0086-comparative-programmable-io/` (including `README.md` and `result.json`)
- `docs/decisions/0089-g9-comparative-programmable-io.md`
- `docs/programme/handoffs/G9-status.json`

### Forbidden paths (do NOT touch during `G9`)
- **`docs/research/source-lock.json`** (strictly checked by `tools/check_project.py` for `{S9..S12, S13, C1..C3}`). Put new comparative source pins in `docs/research/comparative-source-lock.json`!
- Any `v1.0.0` protected input (`src/`, `info.yaml`, `tools/production-profile.json`, `docs/releases/v1.0.0.md`, `evidence/E0045`–`E0083`, `docs/learning/progress.json`).
- Shared index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, `evidence/README.md`) — reserved for Wave 3 (`G11`).
- Any path owned by `G7`, `G8`, `G10`, or `G11`.

## Acceptance checks

1. **Pinned comparative sources (`docs/research/comparative-source-lock.json`):** Records exact URLs, observation dates, document versions/commits, and explicit `UPSTREAM_OTHER_TECH` claim boundaries for Raspberry Pi PIO (cross-referencing `S9`), NXP FlexIO (`AN12174`), RISC-V Sail (`riscv/sail-riscv`), SAAO SHOC, SEXTA, and CASPER.
2. **Four-axis comparative study (`docs/research/comparative-programmable-io.md`):**
   - **Axis 1:** Capabilities, instruction/shift/FIFO/timer resources, synchronizer semantics, and state limits (explicitly crediting where PIO/FlexIO outperform `od128-sram-v1`, e.g., hardware FIFOs, DMA, multi-SM concurrency).
   - **Axis 2:** Specification clarity & Sail-style decoupling of behavioral ISA semantics from implementations.
   - **Axis 3:** Evidence & reproducibility chain (source locks, formal proofs, post-route signoff, clean replay).
   - **Axis 4:** Adaptation cost on matched bounded workloads (reusing `E0055`'s measured PIO vs. VM SPI-target abort data and contrasting against bounded trigger/protocol adaptation).
3. **Sail-inspired machine-readable ISA spec (`docs/specs/od128-isa-reference-v1.json`):** Encodes runtime ID `0x22`, architectural state registers, bitfield layouts for all 9 opcodes (`SET`, `WAIT`, `HALT`, `WAIT_PIN`, `LOOP`, `SHIFT_STEP`, `SHIFT_BURST`, `SHIFT_IN`, `SHIFT_OUT` — verified directly against `tools/assembler.py` and `src/m1_engine.v`), invalid-opcode fault rules, priority rules, and canonical golden instruction conformance vectors.
4. **Cross-implementation conformance checker (`tools/check_isa_spec_conformance.py`):**
   - Validates `od128-isa-reference-v1.json` bit-encodings directly against `tools/assembler.py`,
   - Executes all golden conformance vectors on BOTH `tools/od128_sim.py` (Python) AND `web/src/studio/od128_engine.mjs` (Node.js), asserting zero disagreements (R3),
   - Writes `evidence/E0086-comparative-programmable-io/result.json` with `"status": "PASS_G9_COMPARATIVE_AND_ISA_SPEC"`.
5. **Mandatory negative controls (`test/test_isa_spec_conformance.py`):**
   - Mutating a bitfield offset in an in-memory copy of `od128-isa-reference-v1.json` is immediately caught by the conformance checker.
   - Injecting an illegal/reserved opcode vector confirms both Python and JS implementations fail closed into `FAULT`.

## Handoff gate

```powershell
.venv\Scripts\python.exe tools\check_isa_spec_conformance.py --write-evidence
.venv\Scripts\python.exe -m pytest -q test\test_isa_spec_conformance.py
.venv\Scripts\python.exe tools\verify_v1_release.py
.venv\Scripts\python.exe tools\programme_goals.py check-scope G9
.venv\Scripts\python.exe tools\programme_goals.py write-handoff G9 --v1-check PASS_V1_RELEASE_READINESS_AUDIT --summary "<one-line summary>"
.venv\Scripts\python.exe tools\programme_goals.py status
```
