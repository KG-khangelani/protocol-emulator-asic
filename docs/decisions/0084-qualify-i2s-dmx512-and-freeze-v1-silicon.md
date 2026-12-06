# D84: Retain Frozen `v0.1.0` (`0x22`) as the `v1.0.0` Tape-Out Silicon and Qualify Philips I²S Stereo Audio & ANSI E1.11 DMX512-A in Firmware Alone

- **Date:** 2026-12-07
- **Status:** Adopted (`E0082`, `PASS_E0082_I2S_AND_DMX512_QUALIFIED`)
- **Related:** D48, D49 (`v0.1.0` freeze), D70 (`E0068`), D73 (`E0071`), D77 (`E0075`)

## Context

Preparing for a competition-grade `v1.0.0` submission package posed one core architectural decision: whether to reopen the 20-file production lock (`tools/production-profile.json`) to promote the smaller 7-op `od128-min` variant (`E0075`), or keep the exact frozen `v0.1.0` (`0x22`, 9-op) silicon while presenting `od128-min` and `council 2'b11` as full-flow routed 130 nm CMOS5L comparative Pareto ablations.

## Decision

1. **Retain the exact frozen `v0.1.0` (`45c55f7`, interface `0x22`) hardware for `v1.0.0` tape-out continuity.** Promoting `od128-min` would save only `3,527 µm²` (`0.29%` of the `1,225,260 µm²` 8×4 die) while breaking byte-identical continuity with both official G4 CI GDS runs (`43543626249` / `43543629839`), all four live FabricFox FPGA hardware campaigns (`E0052`–`E0066`), and `E0079`–`E0081` final-ODB physical signoff. Retaining `v0.1.0` as the frozen tape-out silicon while keeping `od128-min` and `council 2'b11` as routed 130 nm CMOS5L ablations (`0` DRC, `0` LVS, formal EQY proven) delivers both an unbroken tape-out candidate and a routed physical answer to the research question.
2. **Expand the zero-RTL firmware proof to 12 distinct protocol & modulation families (`E0082`):** Qualify **Philips I²S Stereo Digital Audio** (`30` words, `1.000 MHz` zero-jitter `BCLK`, exact Philips 1-BCLK WS-to-MSB delay, arbitrary Left `TX0` / Right `TX1` 8-bit PCM) and **ANSI E1.11 DMX512-A Stage Lighting** (`18` words, exact `92.00 µs` BREAK, `12.00 µs` MAB, `250.000 kbaud` `8N2`, Null Start Code `0x00` + arbitrary Dimmer Slots `TX0` / `TX1`) across all three silicon backends (`Icarus RTL`, `Verilator RTL`, and submitted `v0.1.0` CMOS5L gate-level netlist `2a0304ae...`) with 16/16 byte-for-byte identical public-pin traces, plus live wire-level peers inside the React 19 Silicon Studio.

## Claim Boundary

Digital RTL and zero-delay functional gate-level netlist evidence on the frozen 50 MHz flow target (`Fabricated silicon: NOT EVALUATED`). All 20 locked physical inputs of `v0.1.0` remain unchanged (`PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM`).
