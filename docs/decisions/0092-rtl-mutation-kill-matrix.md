# D92 — Adopt Automated 3-Layer RTL Mutation-Testing Kill Matrix across Frozen `v1.0.0` Silicon (`E0089`)

Date: **2026-12-07**

## Context

Prior verification milestones (`E0045`–`E0088`) verified the frozen `v1.0.0` (`od128-sram`, interface `0x22`) RTL using directed protocol regressions, differential fuzzing (`E0073`), and unit/theorem formal proofs, with only isolated spot-check negative controls (single mutants in `E0042`, `E0073`, and `E0077`). A systematic, whole-chip mutation-testing benchmark spanning all five frozen production Verilog modules (`src/project.v`, `src/m1_engine.v`, `src/m1_program_store.v`, `src/m1_data_store.v`, `src/m1_input_sync.v`) was needed to measure real fault-detection sensitivity across simulation and formal verification layers and expose any genuine layer blind spots.

## Decision

1. **Adopt [`experiments/rtl_mutation/`](../../experiments/rtl_mutation/README.md) and [`evidence/E0089-rtl-mutation-kill-matrix/`](../../evidence/E0089-rtl-mutation-kill-matrix/README.md)** as the retained 30-mutant, 3-layer RTL mutation-testing audit for frozen `v1.0.0` silicon (`src/*.v` unchanged; all 20 locked physical inputs verified identical via `tools/production_sram.py`).
2. **Record the measured 3-layer kill matrix (`BASELINE`: 0 mismatches across `34,997` vectors + `7/7` k-induction PASS; `156.47 s` inside locked Docker workbench `--network=none`):**
   - **Layer 1 (Directed Protocol & Loader, `26,046` vectors / 9 workloads):** `29 / 30` (`96.67%`).
   - **Layer 2 (40-Seed Constrained-Random Full-ISA Differential Fuzzer, `8,951` vectors):** `28 / 30` (`93.33%`).
   - **Layer 3 (Active `od128-sram` SymbiYosys + Z3 Formal Suite, 7 k-induction proofs):** `24 / 30` (`80.00%` overall; `14 / 14` = `100%` on `m1_program_store`, `m1_data_store`, `m1_input_sync`, and `project.v`; `10 / 16` = `62.5%` on `m1_engine.v`).
   - **Combined Union (`L1 ∪ L2 ∪ L3`):** **`30 / 30` (`100.00%`), `0` survivors**.
3. **Retain the three empirically discovered layer-complementarity findings without hiding gaps behind tailored assertions:**
   - **Formal-only kill (`M27`, `sync_rst_n_clear_omitted`):** provably masked at public Tiny Tapeout pins because `m1_program_store` reset forces at least two `rst_n = 1` clock edges before any `sampled_inputs`-dependent instruction can execute; caught solely by unit-level `formal/m1_input_sync.sby`.
   - **Directed + Formal kill / Fuzzer blind spot (`M17`, `word_zero_shadow_bypassed`):** masked in Layer 2 by the standard 2-cycle `ena = 0, load_mode = 0` flush prologue prefetching SRAM word `0`; caught by Layer 1 zero-flush entry and Layer 3 `sram_store_formal`.
   - **Simulation-only kills / Scoped formal blind spots (`M01, M04, M12, M14, M15, M16`):** the active `od128-sram` engine formal proofs intentionally bound control-flow, abort, reset/enable, open-drain, and prefetch invariants rather than full-ISA transition equivalence, leaving `WAIT` countdown, `SET` field swap, `SHIFT_BURST` bit count, `SAMPLE` RX latch, reserved `SET` faulting, and `HALT` stickiness to simulation Layers 1 and 2 (and as future full-ISA formal expansion candidates strictly post-deadline under `v2`).
4. **Gate host-Python CI without Docker** via [`test/test_rtl_mutation.py`](../../test/test_rtl_mutation.py) and `run_mutation_audit.py --verify-retained`, verifying unique `count == 1` mutant hooks on frozen `src/*.v`, 20-file production lock consistency, baseline pass, deterministic Layer 1/Layer 2 golden vector digests, exact kill-rate arithmetic, and fail-closed negative controls.
