# E0086 — G9 Comparative Programmable-I/O Study & Sail-Style ISA Conformance

Generated deterministically via `.venv\Scripts\python.exe tools\check_isa_spec_conformance.py --write-evidence` → **`PASS_G9_COMPARATIVE_AND_ISA_SPEC`**.

## Summary

- **Target:** `od128-sram-v1` (runtime interface `0x22`, frozen commit `45c55f7cd95db2a883b0ffb5e864decd62d53601`)
- **Comparative artifacts verified:** [`docs/research/comparative-source-lock.json`](../../docs/research/comparative-source-lock.json) (`6` pinned `UPSTREAM_OTHER_TECH` sources, observed `2026-12-07`) and [`docs/research/comparative-programmable-io.md`](../../docs/research/comparative-programmable-io.md) (4-axis PIO/FlexIO/Sail comparison citing `E0055` `MEASURED` SPI-target data)
- **Sail-style ISA spec:** [`docs/specs/od128-isa-reference-v1.json`](../../docs/specs/od128-isa-reference-v1.json) (`9` opcodes with exact non-overlapping `[31:0]` bitfield partitions)
- **3-way encoding parity (declarative JSON spec == Python `tools/assembler.py` == Node.js `web/src/studio/od128_engine.mjs`):** `18/18` PASS
- **Cycle-by-cycle R3 execution parity (`tools/od128_sim.py` vs. `web/src/studio/od128_engine.mjs`):** `17` vectors, **`196` edges compared, `0` disagreements**, `415` golden checkpoints verified

## 1. Declarative Bitfield Encoding Parity (`od128-isa-reference-v1.json` vs. Assemblers)

| Case | Mnemonic | Spec Pack | Python Assembler | JS Assembler | Status |
|---|---|---|---|---|---|
| `SET_basic_mask` | `SET` | `0x00ffaa55` | `0x00ffaa55` | `0x00ffaa55` | `PASS` |
| `SET_all_zero` | `SET` | `0x00000000` | `0x00000000` | `0x00000000` | `PASS` |
| `WAIT_zero` | `WAIT` | `0x40000000` | `0x40000000` | `0x40000000` | `PASS` |
| `WAIT_max` | `WAIT` | `0x4000ffff` | `0x4000ffff` | `0x4000ffff` | `PASS` |
| `LOOP_zero_skip` | `LOOP` | `0x61000000` | `0x61000000` | `0x61000000` | `PASS` |
| `LOOP_count_255_body_3` | `LOOP` | `0x630000ff` | `0x630000ff` | `0x630000ff` | `PASS` |
| `HALT_canonical` | `HALT` | `0x80000000` | `0x80000000` | `0x80000000` | `PASS` |
| `SHIFT_STEP_lsb_tx0_pp` | `SHIFT_STEP` | `0xa0400000` | `0xa0400000` | `0xa0400000` | `PASS` |
| `SHIFT_STEP_msb_tx1_od` | `SHIFT_STEP` | `0xba800003` | `0xba800003` | `0xba800003` | `PASS` |
| `SHIFT_BURST_uart_434` | `SHIFT_BURST` | `0xa0603640` | `0xa0603640` | `0xa0603640` | `PASS` |
| `SHIFT_BURST_min_period_msb` | `SHIFT_BURST` | `0xb7a00040` | `0xb7a00040` | `0xb7a00040` | `PASS` |
| `DRIVE_spi_aux_clk` | `DRIVE` | `0xb0482020` | `0xb0482020` | `0xb0482020` | `PASS` |
| `DRIVE_od_tx1` | `DRIVE` | `0xa4c88003` | `0xa4c88003` | `0xa4c88003` | `PASS` |
| `SAMPLE_delay_zero` | `SAMPLE` | `0xb0500000` | `0xb0500000` | `0xb0500000` | `PASS` |
| `SAMPLE_delay_12` | `SAMPLE` | `0xa9d00060` | `0xa9d00060` | `0xa9d00060` | `PASS` |
| `WAIT_PIN_fault` | `WAIT_PIN` | `0xdc000064` | `0xdc000064` | `0xdc000064` | `PASS` |
| `WAIT_PIN_skip` | `WAIT_PIN` | `0xfa000000` | `0xfa000000` | `0xfa000000` | `PASS` |
| `WAIT_PIN_jump_label` | `WAIT_PIN` | `0xd5020005` | `0xd5020005` | `0xd5020005` | `PASS` |

## 2. Cross-Implementation Conformance Vectors (Python vs. Node.js)

| Vector | Kind | Edges Compared | Py↔JS Mismatches | Terminal State | Status |
|---|---|---:|---:|---|---|
| `V01_set_mask_and_halt` | `assembly` | `6` | `0` | `HALTED` (`pc=3`) | `PASS` |
| `V02_wait_boundaries_and_ena_freeze` | `assembly` | `16` | `0` | `HALTED` (`pc=7`) | `PASS` |
| `V03_loop_count_0_1_2` | `assembly` | `10` | `0` | `HALTED` (`pc=7`) | `PASS` |
| `V04_wait_pin_hit_and_final_edge_wins` | `assembly` | `9` | `0` | `HALTED` (`pc=4`) | `PASS` |
| `V05_wait_pin_timeout_fault` | `assembly` | `6` | `0` | `FAULTED` (`pc=1`) | `PASS` |
| `V06_wait_pin_timeout_skip` | `assembly` | `8` | `0` | `HALTED` (`pc=6`) | `PASS` |
| `V07_wait_pin_timeout_jump_abort_t3` | `assembly` | `7` | `0` | `HALTED` (`pc=5`) | `PASS` |
| `V08_shift_step_lsb_pushpull_and_msb_opendrain` | `assembly` | `20` | `0` | `HALTED` (`pc=4`) | `PASS` |
| `V09_shift_burst_alternating_slots` | `assembly` | `34` | `0` | `HALTED` (`pc=2`) | `PASS` |
| `V10_drive_sample_phase_delay_0_and_2` | `assembly` | `53` | `0` | `HALTED` (`pc=6`) | `PASS` |
| `V11_reset_and_load_mode_priority` | `assembly` | `7` | `0` | `RUN` (`pc=0`) | `PASS` |
| `V12a_illegal_wait_pin_reserved_2b11` | `raw_words` | `3` | `0` | `FAULTED` (`pc=0`) | `PASS` |
| `V12b_illegal_serial_phase_2b11` | `raw_words` | `3` | `0` | `FAULTED` (`pc=0`) | `PASS` |
| `V12c_illegal_set_reserved_bits` | `raw_words` | `3` | `0` | `FAULTED` (`pc=0`) | `PASS` |
| `V12d_illegal_shift_burst_period_1` | `raw_words` | `3` | `0` | `FAULTED` (`pc=0`) | `PASS` |
| `V12e_illegal_halt_during_partial_shift` | `assembly` | `4` | `0` | `FAULTED` (`pc=1`) | `PASS` |
| `V12f_illegal_fallthrough_beyond_length` | `assembly` | `4` | `0` | `FAULTED` (`pc=1`) | `PASS` |

## 3. Reproduction & Negative Controls

```powershell
.venv\Scripts\python.exe tools\check_isa_spec_conformance.py --write-evidence
.venv\Scripts\python.exe -m pytest -q -o cache_dir=build/pytest_g9 test\test_isa_spec_conformance.py
```

`test/test_isa_spec_conformance.py` additionally verifies two mandatory negative controls:
1. Mutating a bitfield `[msb:lsb]` offset in an in-memory copy of `od128-isa-reference-v1.json` is immediately caught by `check_conformance`.
2. Injecting illegal/reserved 32-bit opcode words (including `WAIT_PIN[25:24]=2'b11` and serial `phase_op=2'b11`) causes both `tools/od128_sim.py` and `web/src/studio/od128_engine.mjs` to fail closed into `FAULTED`.

## Claim Boundary

This evidence establishes bit-exact specification conformance across the declarative ISA spec, assembler, Python simulator, and JavaScript Studio engine (which are linked to frozen `0x22` RTL and post-route netlists via `E0073` and `E0077`). External PIO, FlexIO, Sail, SHOC, SEXTA, and CASPER references remain `UPSTREAM_OTHER_TECH`; fabricated 130 nm silicon remains `NOT_EVALUATED`.
