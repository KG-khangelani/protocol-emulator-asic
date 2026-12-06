# D74 — Record complete IHP 130 nm CMOS5L ISA Pareto frontier (`E0072`) while keeping `v0.1.0` frozen

Date: **2026-12-06**

## Context

Hypothesis `H3` ("the candidate instruction set is near minimal") remained open in `docs/research-ledger.md` after E0049 tested only a single 1-line `SHIFT_BURST` decode disable. Meanwhile, the 24 November Technical Review Council requested an area measurement for a non-aborting / dual-pin SPI target wait mechanism without speculating on unmeasured hardware costs.

## Decision

1. **Record the matched 10-variant IHP 130 nm SG13CMOS5L ablation and Pareto frontier in [E0072](../../evidence/E0072-isa-pareto-ablation/README.md)** using the exact E0049 nominal Liberty recipe (`reference` reproduces `44,717.8158 µm²` / `353` FFs to 4 decimal places).
2. **Update `H3` honestly in [`docs/research-ledger.md`](../research-ledger.md):** `H3` is falsified at the 7-instruction boundary (`minimal_complete_7op` / `od128-min` removes both `SHIFT_BURST` and `SHIFT_STEP`, saving `−6,024.75 µm²` / `−13.47%` logic, `−6.40%` total chip+SRAM area, and `−16` FFs while keeping all 10/10 protocol families within 128 words—verified functionally in Icarus Verilog).
3. **Record the first measured IHP 130 nm CMOS5L cost of breaking the Abort-Coupling Obstruction:** `council_non_abort_waitpin` (`WAIT_PIN[25:24] = 2'b11`) adds **0 flip-flops**, saves `−368.74 µm²` (`−0.82%` logic), preserves 100% backwards compatibility with `0x22`, and unlocks an 88-word full-duplex dynamic-`TX0`/dynamic-`RX` SPI Mode-0 target with 100 ns CS-abort release and stalled-clock watchdog.
4. **Keep `v0.1.0` (`od128-sram-v1`, interface `0x22`) frozen for the 18 January 2027 competition submission:** Neither `minimal_complete_7op` nor `council_non_abort_waitpin` has placed/routed GDS or precheck qualification, and `v0.1.0` already closes cleanly at ~9.17% of the 8×4 die. Both variants stand as measured architectural findings for the submission write-up and any post-competition `v0.2` tapeout.
