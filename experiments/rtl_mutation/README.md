# Automated RTL Mutation-Testing Kill Matrix (`G12` / `E0089` / `D92`)

Automated 3-layer mutation-testing harness quantifying the bug-catching strength and complementarity of our simulation and formal verification suites across all **five frozen production Verilog modules** (`src/project.v`, `src/m1_engine.v`, `src/m1_program_store.v`, `src/m1_data_store.v`, `src/m1_input_sync.v`) without editing any frozen `src/` file.

## Architecture

| File | Role |
|---|---|
| [`mutants.py`](mutants.py) | Curated 30-mutant catalog (`M01`–`M30`: 16 engine, 6 program store, 3 data store, 2 input sync, 3 top-level `project.v`). Every mutant uses an exact unique substring replacement (`count == 1`) applied only to scratch copies under `build/rtl_mutation/`. |
| [`workloads.py`](workloads.py) | Deterministic golden stimulus/output generator backed by [`tools/od128_sim.py`](../../tools/od128_sim.py). Emits packed 64-bit `$readmemh` hex vectors for Layer 1 (9 directed protocol & loader cases, `26,046` vectors) and Layer 2 (40 seeded constrained-random full-ISA programs, `8,951` vectors). |
| [`tb_vector_replay.v`](tb_vector_replay.v) | Public-pin-only Verilog testbench (`tt_um_khangelani_protocol_emulator`) replaying `$readmemh` vectors in `iverilog`/`vvp` with strict 4-state (`===`) checking on `(uo_out, uio_out, uio_oe)` and combinational runtime register probes (`0x61..0x67`). |
| [`run_mutation_audit.py`](run_mutation_audit.py) | End-to-end Docker workbench runner (verifies `BASELINE` passes all 3 layers with `0` mismatches, scores all 30 mutants in parallel, writes [`evidence/E0089-rtl-mutation-kill-matrix/result.json`](../../evidence/E0089-rtl-mutation-kill-matrix/result.json)) plus fast host-Python `--verify-retained` verifier (no Docker required). |

## Verification Layers

1. **Layer 1 — Directed Protocol & Loader Suite (`iverilog`/`vvp`):** `26,046` vectors (`25,955` clock edges + `91` combinational register probes) across 9 public-pin cases: `loader_bank_wordzero_id_reset`, `uart_tx_dual_payload`, `spi_mode0_msb_rx`, `spi_mode3_lsb_rx`, `i2c_write_open_drain`, `ws2812b_tx_nzr`, `manchester_tx_self_sense`, `wait_pin_final_edge_skip_jump_abort`, and `ena_freeze_rst_gpio_illegal_fault`.
2. **Layer 2 — Constrained-Random Full-ISA Differential Fuzzer (`iverilog`/`vvp`):** `8,951` vectors (`7,671` clock edges + `1,280` combinational probes) across `40` seeded randomized programs (`seed = 0x20261207`) spanning all 9 opcodes, illegal/reserved encodings, multi-bank loads, invalid commits (`0`, `129`), `ena=0` freezes, `load_mode=1` warm rearms, mid-run `rst_n=0` resets, and randomized `uio_in`.
3. **Layer 3 — Active `od128-sram` SymbiYosys + Z3 Formal Suite (`sby`):** executes the active repository k-induction proof(s) for each mutant's module:
   - `src/m1_engine.v` → `formal_isa_theorems` ([`formal_isa_theorems.sv`](../full_isa_sim/formal_isa_theorems.sv)), `general_properties` ([`general_properties.vh`](../i2c/general_properties.vh) with `-D SERIAL_OPTIONS`), `prefetch_invariant` ([`run_prefetch_invariant.py`](../i2c/run_prefetch_invariant.py))
   - `src/m1_program_store.v` → `sram_store_formal` ([`sram_store_properties.vh`](../i2c/sram_store_properties.vh) + pinned IHP SRAM behavioral models)
   - `src/m1_data_store.v` → [`formal/m1_data_store.sby`](../../formal/m1_data_store.sby)
   - `src/m1_input_sync.v` → [`formal/m1_input_sync.sby`](../../formal/m1_input_sync.sby)
   - `src/project.v` → [`formal/m1_public_readout.sby`](../../formal/m1_public_readout.sby) (compiled with `-D FUNCTIONAL -D SYNTHESIS -flatten` and pinned IHP SRAM models)

*(Note: legacy 5-bit-PC [`formal/m1_engine.sby`](../../formal/m1_engine.sby) and [`formal/m1_program_store.sby`](../../formal/m1_program_store.sby) belong to the archived `legacy8` baseline and do not match the 8-bit-PC, 128-word SRAM `od128-sram` production RTL.)*

## Commands

```powershell
# Fast host-Python audit of retained E0089 evidence & mutant catalog (no Docker needed)
.venv\Scripts\python.exe -B experiments\rtl_mutation\run_mutation_audit.py --verify-retained
.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider test\test_rtl_mutation.py

# Full 3-layer baseline + 30-mutant rerun inside locked Docker workbench (~2.6 min at 6 workers)
docker run --rm --pull=never --network=none --init --env HOME=/tmp `
  --mount "type=bind,source=$PWD,target=/workspace" --workdir /workspace `
  protocol-emulator-asic-workbench:2026-07-29 `
  python3 -B experiments/rtl_mutation/run_mutation_audit.py --workers 6 --work-dir /workspace/build/rtl_mutation/e0089_replay
```
