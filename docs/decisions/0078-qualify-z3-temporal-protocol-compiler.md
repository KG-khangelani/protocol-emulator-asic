# D78 — Qualify Z3 SMT optimal temporal protocol compiler and formal physical-clock feasibility proofs

Date: 2026-12-06
Status: Accepted (software toolchain extension; zero RTL or production changes)
Evidence: [E0076](../../evidence/E0076-z3-temporal-compiler/README.md)

## Context

Retargeting cycle-exact `od128-sram-v1` programs across clock domains (`12.5 MHz` FabricFox FPGA, `50.0 MHz` Tiny Tapeout target, `69.42 MHz` E0074 Slow STA `Fmax`, `89.98 MHz` Typ STA `Fmax`) and proving whether demanding protocols (such as 10BASE-T Ethernet or low-clock WS2812B) are physically realizable without dedicated RTL previously relied on manual cycle arithmetic.

## Decision

Adopt `tools/temporal_compiler.py` (backed by Z3 4.15.5 SMT-LIB2 `QF_LIA` optimization) and its E0076 RTL-verified campaign:

1. **Formal feasibility theorems proved by Z3 4.15.5:**
   - **WS2812B 800 kHz NZR (intra + inter-byte strict ±150 ns Worldsemi spec):** Exact minimum feasible clock = **`5.00 MHz`** (highest `UNSAT` below min on 0.25 MHz grid: `4.75 MHz`). **12.50 MHz FabricFox FPGA** is proved feasible (`18 words`, `+100.0 ns` minimum datasheet margin).
   - **Self-clocking arbitrary-`TX0` G.E. Thomas Manchester TX (0-clock half-bit skew):** Exact minimum half-bit lower bound **`H_min = 5 clocks`** (enforcing `DRIVE` + 2-FF input synchronizer settle + `WAIT_PIN skip` + branch balance), yielding maximum 0-skew bitrates of **`5.000 Mbit/s` @ 50 MHz**, **`6.942 Mbit/s` @ 69.42 MHz Slow `Fmax`**, and **`8.998 Mbit/s` @ 89.98 MHz Typ Full-Chip `Fmax`**.
   - **10BASE-T Ethernet (`10 Mbit/s`, 50 ns half-bit):** Proved **`UNSAT`** at `50.0`, `69.42`, and `89.98 MHz` (requires `≥ 100.0 MHz` silicon clock; even `112.16 MHz` Typ R2R falls in the integer-divider quantization gap between `H=5` and `H=6` for ±5% rate tolerance).
2. **End-to-end RTL verification:** All `10/10` Z3-synthesized binaries (4 WS2812B across `12.5–89.98 MHz`, 3 Manchester TX up to `5.00 / 6.94 Mbit/s` 0-skew limits, 3 UART 8N1 targeting both 9-op `od128-sram-v1` and 7-op `od128-min`) passed independent wire-level oracles AND matched real Icarus Verilog production RTL (`src/*.v`) edge-for-edge (`10/10 PASS`).

## Claim boundary

Digital cycle-accurate synthesis verified on unchanged production RTL and `tools/od128_sim.py`. High-frequency schedules (`69.42 / 89.98 MHz`) target E0074 model-based STA `Fmax` corners, not measured silicon.
