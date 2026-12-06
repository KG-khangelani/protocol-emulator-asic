# E0076 — Z3 SMT Optimal Temporal Protocol Compiler & Physical-Clock Feasibility Proofs

## Summary

`tools/temporal_compiler.py` encodes the exact cycle-accurate `src/m1_engine.v` execution semantics into SMT-LIB2 `QF_LIA` optimization problems solved by **Z3 4.15.5**. It synthesizes provably minimum-word, maximum-margin `od128-sram-v1` (and 7-op `od128-min`) firmware for arbitrary clock frequencies and produces mathematical `UNSAT` feasibility lower bounds.

## Formal Physical-Clock Feasibility Theorems (Z3 4.15.5)

1. **WS2812B 800 kHz Minimum Clock Frequency:** Exact minimum feasible clock = **5.0 MHz** (highest `UNSAT` below minimum on 0.25 MHz grid: `4.75 MHz`). Notably, **12.50 MHz (FabricFox FPGA)** IS mathematically feasible (`18 words` — automatically omitting `WAIT` inside `T0H` — with `+100.0 ns` margin across both intra-byte and inter-byte transitions!).
2. **Self-Clocking Manchester TX (0-clock skew, arbitrary `TX0`):** Z3 proves exact lower bound `H_min = 5 clocks/half-bit` (`DRIVE` + 2-FF input sync + `WAIT_PIN skip` + branch balance):
   - At `50.00 MHz` (Tiny Tapeout target): max 0-skew arbitrary-byte rate = **5.00 Mbit/s** (`10BASE-T 10 Mbit/s` = **`UNSAT`**).
   - At `69.42 MHz` (E0074 Slow STA `Fmax`): max 0-skew arbitrary-byte rate = **6.942 Mbit/s** (`10BASE-T` = **`UNSAT`**).
   - At `89.98 MHz` (E0074 Typ Full-Chip `Fmax`): max 0-skew arbitrary-byte rate = **8.998 Mbit/s** (`10BASE-T` = **`UNSAT`**).
   - Minimum silicon clock for `10BASE-T` (`10 Mbit/s`) baseband Manchester on `od128-sram-v1` = **`100.0 MHz`** (exceeds full-chip STA `Fmax`, reachable only in core reg-to-reg typ `112.16 MHz` if I/O pads allowed it).

## Synthesized & Real-RTL-Verified Programs (10/10 PASS on Icarus Verilog `src/*.v`)

| Case ID | Protocol | Clock (MHz) | ISA Target | Words | Halt Edge | Key Z3-Certified Metric | RTL Match |
|---|---|---:|---|---:|---:|---|---|
| `ws2812b_12p5mhz_fabricfox` | `ws2812b_800k` | `12.50` | `od128-sram-v1 (7-op compatible)` | `18` | `894` | margin `+100.0 ns`, T0H `400.0 ns`, T1H `800.0 ns` | **EXACT** |
| `ws2812b_50mhz_tt` | `ws2812b_800k` | `50.00` | `od128-sram-v1 (7-op compatible)` | `18` | `3596` | margin `+140.0 ns`, T0H `400.0 ns`, T1H `800.0 ns` | **EXACT** |
| `ws2812b_69p42mhz_slow_fmax` | `ws2812b_800k` | `69.42` | `od128-sram-v1 (7-op compatible)` | `18` | `4990` | margin `+135.7 ns`, T0H `388.94 ns`, T1H `792.27 ns` | **EXACT** |
| `ws2812b_89p98mhz_typ_fmax` | `ws2812b_800k` | `89.98` | `od128-sram-v1 (7-op compatible)` | `18` | `6475` | margin `+144.1 ns`, T0H `400.1 ns`, T1H `800.21 ns` | **EXACT** |
| `manchester_50mhz_1mbps` | `manchester_tx` | `50.00` | `od128-sram-v1 (7-op compatible)` | `92` | `551` | `H=25` clks (`1.000 Mbit/s`), `0`-clk skew | **EXACT** |
| `manchester_50mhz_5mbps_limit` | `manchester_tx` | `50.00` | `od128-sram-v1 (7-op compatible)` | `92` | `118` | `H=5` clks (`5.000 Mbit/s`), `0`-clk skew | **EXACT** |
| `manchester_69p42mhz_6p94mbps_fmax_limit` | `manchester_tx` | `69.42` | `od128-sram-v1 (7-op compatible)` | `92` | `118` | `H=5` clks (`6.942 Mbit/s`), `0`-clk skew | **EXACT** |
| `uart_12p5mhz_115200_9op` | `uart_tx_8n1` | `12.50` | `od128-sram-v1` | `8` | `2182` | `P=109` clks (`114678.9` baud, err `0.4523%`) | **EXACT** |
| `uart_69p42mhz_115200_9op` | `uart_tx_8n1` | `69.42` | `od128-sram-v1` | `8` | `12062` | `P=603` clks (`115124.4` baud, err `0.0656%`) | **EXACT** |
| `uart_69p42mhz_1mbaud_7op` | `uart_tx_8n1` | `69.42` | `od128-min` | `16` | `1381` | `P=69` clks (`1006087.0` baud, err `0.6087%`) | **EXACT** |

## Claim Boundary

Digital cycle-accurate synthesis verified on unchanged production RTL (`src/*.v`) and `tools/od128_sim.py`. Retargeting to `69.42 MHz` / `89.98 MHz` uses E0074 model-based OpenSTA `Fmax` values (`Fabricated silicon: NOT EVALUATED`).
