# E0089 — Automated 3-Layer RTL Mutation-Testing Kill Matrix across Frozen `v1.0.0` Silicon (`D92`)

Executed **2026-12-07** inside the locked workbench container (`protocol-emulator-asic-workbench:2026-07-29`, `--network=none`, 6 parallel workers, total wall-clock **`156.47 s`**) against all **five frozen production Verilog modules** (`src/project.v`, `src/m1_engine.v`, `src/m1_program_store.v`, `src/m1_data_store.v`, `src/m1_input_sync.v`) with **zero modifications** to `src/*` or any of the 20 SHA-locked physical inputs (`production_profile_sha256 = 85b0c9620200ef90...`).

- **Decision:** [`D92`](../../docs/decisions/0092-rtl-mutation-kill-matrix.md)
- **Harness:** [`experiments/rtl_mutation/`](../../experiments/rtl_mutation/README.md)
- **Machine-readable manifest:** [`result.json`](result.json) (`status = PASS_E0089_RTL_MUTATION_KILL_MATRIX`)
- **Host CI verifier (no Docker):** [`test/test_rtl_mutation.py`](../../test/test_rtl_mutation.py)

## Toolchain & Golden Baseline Control

- **Simulators & Formal Solvers:** `Icarus Verilog 14.0 (devel)`, `SBY v0.67-4-gfea6e46`, `Z3 4.15.5`, `Yosys 0.67+111`, `Python 3.11.16`.
- **`BASELINE` (unmutated frozen `src/*.v`) Verification:** **PASS** across all three layers before scoring any mutant:
  - **Layer 1 (Directed Protocol & Loader):** `26,046 / 26,046` vectors checked (`25,955` clock edges + `91` comb probes across 9 workloads), **`0` mismatches** (`0.3238 s`).
  - **Layer 2 (40-Seed Constrained-Random Differential Fuzzer):** `8,951 / 8,951` vectors checked (`7,671` clock edges + `1,280` comb probes across 40 seeds), **`0` mismatches** (`0.1819 s`).
  - **Layer 3 (Active Repository SymbiYosys + Z3 Formal Suite):** **`7 / 7`** k-induction proofs **PASS** (`formal_isa_theorems`, `general_properties`, `prefetch_invariant`, `sram_store_formal`, `m1_data_store`, `m1_input_sync`, `m1_public_readout`).

## Headline Kill Rates & Per-Module Summary

| Module | Mutants | Layer 1 (Directed) | Layer 2 (40-Seed Fuzz) | Layer 3 (SymbiYosys + Z3) | Combined (`L1 ∪ L2 ∪ L3`) |
|---|---:|---:|---:|---:|---:|
| [`src/m1_engine.v`](../../reference/0x22/src/m1_engine.v) | 16 | 16 / 16 (100.00%) | 16 / 16 (100.00%) | 10 / 16 (62.50%) | **16 / 16 (100.00%)** |
| [`src/m1_program_store.v`](../../reference/0x22/src/m1_program_store.v) | 6 | 6 / 6 (100.00%) | 5 / 6 (83.33%) | 6 / 6 (100.00%) | **6 / 6 (100.00%)** |
| [`src/m1_data_store.v`](../../reference/0x22/src/m1_data_store.v) | 3 | 3 / 3 (100.00%) | 3 / 3 (100.00%) | 3 / 3 (100.00%) | **3 / 3 (100.00%)** |
| [`src/m1_input_sync.v`](../../reference/0x22/src/m1_input_sync.v) | 2 | 1 / 2 (50.00%) | 1 / 2 (50.00%) | 2 / 2 (100.00%) | **2 / 2 (100.00%)** |
| [`src/project.v`](../../reference/0x22/src/project.v) | 3 | 3 / 3 (100.00%) | 3 / 3 (100.00%) | 3 / 3 (100.00%) | **3 / 3 (100.00%)** |
| **Total (all 5 modules)** | **30** | **29 / 30 (96.67%)** | **28 / 30 (93.33%)** | **24 / 30 (80.00%)** | **30 / 30 (100.00%)** |

- **Overall survivors:** **`0 / 30`** (`100.00%` combined kill rate).
- **Complementarity breakdown:**
  - **Killed by both simulation and formal (`23 / 30`):** `M02, M03, M05, M06, M07, M08, M09, M10, M11, M13, M17, M18, M19, M20, M21, M22, M23, M24, M25, M26, M28, M29, M30`.
  - **Killed by simulation only (`6 / 30`):** `M01, M04, M12, M14, M15, M16` (all in `src/m1_engine.v`).
  - **Killed by formal only (`1 / 30`):** `M27` (`sync_rst_n_clear_omitted` in `src/m1_input_sync.v`).

## Key Verification Findings (Honest Layer-Gap Analysis)

1. **Why `M27` (`sync_rst_n_clear_omitted`) survives both public-pin simulation layers (`L1`, `L2`) and is killed only by Layer 3 formal:**
   When `rst_n = 0` is sampled at edge `t`, `m1_program_store` clears `program_ready <= 0` and `word_zero <= 0`, forcing `engine_rst_n = 0`. Re-enabling execution requires at least edge `t+1` (`rst_n = 1`) to commit `program_length` (leaving `word_zero == 32'h00000000`, a no-op `SET` that ignores `sampled_inputs`), or `>= 2` edges (`t+1`, `t+2`) to write any `sampled_inputs`-dependent instruction. Because `m1_input_sync` shifts unconditionally on every `rst_n = 1` clock edge, two rising edges flush all pre-reset state out of both flip-flop stages before any instruction can observe `sampled_inputs`. Thus `M27` is **architecturally masked at the top-level Tiny Tapeout pins**, proving why unit-level formal verification (`formal/m1_input_sync.sby`, which kills `M27` in `0.7–2.0 s`) cannot be replaced by chip-level simulation alone.
2. **Why `M17` (`word_zero_shadow_bypassed`) survives Layer 2 (`L2`) and is killed by Layer 1 (`L1`) and Layer 3 (`L3`):**
   Layer 2 follows the standard 2-cycle `ena = 0, load_mode = 0` synchronizer-flush prologue after program commit. During those idle flush cycles, `program_access = 0` and `prefetch_pc = 0`, so the SRAM prefetches address `0` into `memory_data` before `ena = 1` begins execution, masking the bypassed `word_zero` shadow register. Layer 1's `loader_bank_wordzero_id_reset` enters runtime directly after reading bank `0` byte `31` (`read_address = 7 != 0`) with zero flush cycles, killing `M17` on its very first runtime edge (`offset 60`), while Layer 3 (`sram_store_formal`) independently proves `word_zero` unconditionally.
3. **Scoped formal blind spots on `src/m1_engine.v` (`M01, M04, M12, M14, M15, M16`):**
   On the four non-engine modules, the active SymbiYosys + Z3 suite kills **`14 / 14` (`100%`)** of mutants. On `src/m1_engine.v`, the active `od128-sram` formal proofs (`formal_isa_theorems.sv`, `general_properties.vh`, `prefetch_invariant`) are scoped to reset/enable, `WAIT_PIN` final-edge/skip/abort, `LOOP(count=0)` and loop-end transitions, serial open-drain/bit-order/drive checks, and next-PC prefetch — killing **`10 / 16` (`62.5%`)**. They do not assert exact `WAIT` countdown (`M01`), `SET` `value`/`oe` field placement (`M04`), `SHIFT_BURST` 8-bit termination (`M12`), `SAMPLE` RX latching (`M14`), reserved `SET` bit faulting (`M15`), or `HALT` stickiness (`M16`). All 6 are cleanly caught by both Layer 1 and Layer 2.
4. **Formal suite alignment note:**
   Legacy `formal/m1_engine.sby` and `formal/m1_program_store.sby` belong to the archived 5-bit-PC `legacy8` baseline (`Makefile` / `tools/current_sram.py`). Layer 3 evaluates the real active `od128-sram` formal suite (`7` k-induction tasks across all 5 modules) without fabricating mutant-tailored assertions.

## Complete 30-Mutant Kill Matrix

| ID | Module | Category | Mutant Slug | Layer 1 First Failure | Layer 2 First Failure | Layer 3 Failing Formal Task(s) | Any |
|---|---|---|---|---|---|---|---|
| `M01` | `src/m1_engine.v` | `timing` | `wait_countdown_off_by_one` | `uart_tx_dual_payload@515` | `fuzz_seed_25@70` | *(survived)* | **KILL** |
| `M02` | `src/m1_engine.v` | `control_reset` | `ena_freeze_bypassed` | `uart_tx_dual_payload@74` | `fuzz_seed_00@53` | `general_properties` | **KILL** |
| `M03` | `src/m1_engine.v` | `control_reset` | `rst_n_gpio_not_cleared` | `loader_bank_wordzero_id_reset@0` | `fuzz_seed_00@0` | `general_properties` | **KILL** |
| `M04` | `src/m1_engine.v` | `gpio` | `set_value_oe_swapped` | `loader_bank_wordzero_id_reset@60` | `fuzz_seed_11@297` | *(survived)* | **KILL** |
| `M05` | `src/m1_engine.v` | `branch_wait` | `wait_pin_final_edge_priority` | `wait_pin_final_edge_skip_jump_abort@158` | `fuzz_seed_31@187` | `general_properties` | **KILL** |
| `M06` | `src/m1_engine.v` | `branch_wait` | `wait_pin_skip_clears_shift` | `manchester_tx_self_sense@909` | `fuzz_seed_31@173` | `formal_isa_theorems` | **KILL** |
| `M07` | `src/m1_engine.v` | `branch_wait` | `wait_pin_jump_keeps_loop_shift` | `wait_pin_final_edge_skip_jump_abort@173` | `fuzz_seed_34@132` | `formal_isa_theorems`, `general_properties` | **KILL** |
| `M08` | `src/m1_engine.v` | `control_flow` | `loop_zero_count_no_jump` | `manchester_tx_self_sense@908` | `fuzz_seed_09@99` | `formal_isa_theorems` | **KILL** |
| `M09` | `src/m1_engine.v` | `control_flow` | `loop_off_by_one_iterations` | `uart_tx_dual_payload@8762` | `fuzz_seed_12@83` | `general_properties` | **KILL** |
| `M10` | `src/m1_engine.v` | `serial_shift` | `shift_msb_lsb_flipped` | `uart_tx_dual_payload@517` | `fuzz_seed_03@106` | `general_properties` | **KILL** |
| `M11` | `src/m1_engine.v` | `serial_shift` | `open_drain_drives_high_oe` | `i2c_write_open_drain@897` | `fuzz_seed_11@296` | `general_properties` | **KILL** |
| `M12` | `src/m1_engine.v` | `serial_shift` | `shift_burst_seven_bits` | `uart_tx_dual_payload@3554` | `fuzz_seed_03@116` | *(survived)* | **KILL** |
| `M13` | `src/m1_engine.v` | `serial_shift` | `drive_drops_tx_pin_value` | `spi_mode0_msb_rx@78` | `fuzz_seed_04@20` | `general_properties` | **KILL** |
| `M14` | `src/m1_engine.v` | `serial_shift` | `sample_drops_rx_latch` | `spi_mode0_msb_rx@481` | `fuzz_seed_30@114` | *(survived)* | **KILL** |
| `M15` | `src/m1_engine.v` | `fault_safety` | `reserved_set_bits_no_fault` | `ena_freeze_rst_gpio_illegal_fault@93` | `fuzz_seed_03@124` | *(survived)* | **KILL** |
| `M16` | `src/m1_engine.v` | `fault_safety` | `halt_not_sticky` | `uart_tx_dual_payload@8764` | `fuzz_seed_00@56` | *(survived)* | **KILL** |
| `M17` | `src/m1_program_store.v` | `memory_fetch` | `word_zero_shadow_bypassed` | `loader_bank_wordzero_id_reset@60` | *(survived)* | `sram_store_formal` | **KILL** |
| `M18` | `src/m1_program_store.v` | `memory_addressing` | `wrong_bank_address_bit` | `loader_bank_wordzero_id_reset@30` | `fuzz_seed_02@68` | `sram_store_formal` | **KILL** |
| `M19` | `src/m1_program_store.v` | `memory_reset` | `stale_word_valid_across_reset` | `loader_bank_wordzero_id_reset@58` | `fuzz_seed_04@1` | `sram_store_formal` | **KILL** |
| `M20` | `src/m1_program_store.v` | `loader_control` | `program_ready_accepts_zero_length` | `loader_bank_wordzero_id_reset@49` | `fuzz_seed_07@14` | `sram_store_formal` | **KILL** |
| `M21` | `src/m1_program_store.v` | `loader_readback` | `readback_byte_lanes_swapped` | `loader_bank_wordzero_id_reset@6` | `fuzz_seed_00@11` | `sram_store_formal` | **KILL** |
| `M22` | `src/m1_program_store.v` | `memory_fetch` | `current_pc_instead_of_prefetch` | `loader_bank_wordzero_id_reset@61` | `fuzz_seed_03@122` | `sram_store_formal` | **KILL** |
| `M23` | `src/m1_data_store.v` | `data_registers` | `tx1_write_overwrites_tx0` | `loader_bank_wordzero_id_reset@53` | `fuzz_seed_00@52` | `m1_data_store` | **KILL** |
| `M24` | `src/m1_data_store.v` | `data_registers` | `rx_valid_not_set_on_shift_done` | `uart_tx_dual_payload@8773` | `fuzz_seed_03@131` | `m1_data_store` | **KILL** |
| `M25` | `src/m1_data_store.v` | `data_registers` | `rx_result_not_held_after_capture` | `spi_mode0_msb_rx@481` | `fuzz_seed_03@130` | `m1_data_store` | **KILL** |
| `M26` | `src/m1_input_sync.v` | `cdc_sync` | `sync_single_stage_bypass` | `i2c_write_open_drain@1161` | `fuzz_seed_03@130` | `m1_input_sync` | **KILL** |
| `M27` | `src/m1_input_sync.v` | `cdc_sync` | `sync_rst_n_clear_omitted` | *(masked at public pins)* | *(masked at public pins)* | `m1_input_sync` | **KILL** |
| `M28` | `src/project.v` | `top_interface` | `wrong_runtime_interface_id` | `loader_bank_wordzero_id_reset@1` | `fuzz_seed_00@81` | `m1_public_readout` | **KILL** |
| `M29` | `src/project.v` | `top_interface` | `load_mode_uio_oe_contention` | `loader_bank_wordzero_id_reset@4` | `fuzz_seed_00@1` | `m1_public_readout` | **KILL** |
| `M30` | `src/project.v` | `top_interface` | `engine_rst_n_omits_load_mode` | `loader_bank_wordzero_id_reset@52` | `fuzz_seed_00@51` | `m1_public_readout` | **KILL** |

## Reproducing & Host Verification

```powershell
# Host-only verification (no Docker required, < 2 s)
.venv\Scripts\python.exe -B experiments\rtl_mutation\run_mutation_audit.py --verify-retained
.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider test\test_rtl_mutation.py
.venv\Scripts\python.exe -B tools\production_sram.py
```

## Boundaries

- Evaluates functional digital mutation sensitivity against the frozen `v1.0.0` (`0x22`) RTL and pinned IHP SRAM behavioral models (`RM_IHPSG13_1P_256x32_c2_bm_bist.v`); does not test post-route gate-level netlist faults (covered separately by `E0077` EQY single-gate mutant and `E0078`/`E0081` SDF timing signoff) or analog CDC metastability.
- All 20 locked physical inputs in [`tools/production-profile.json`](../../tools/production-profile.json) verified unchanged before and after execution (`PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM`).
