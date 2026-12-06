# D77 — Close full-flow IHP 130 nm SG13CMOS5L routed Pareto comparison (`od128-min` & `council 2'b11` vs. `v0.1.0`)

Date: 2026-12-06
Status: Accepted (next-generation routed physical evaluation; submitted `v0.1.0` remains frozen)
Evidence: [E0075](../../evidence/E0075-routed-cmos5l-pareto/README.md) · [E0072](../../evidence/E0072-isa-pareto-ablation/README.md) · [E0074](../../evidence/E0074-postroute-silicon-characterization/README.md)

## Context

`docs/goals.md` requires routing competing architectures under matched physical conditions before claiming routed cost differences (*"A mapped saving alone is not a routed saving"*). E0072 mapped 10 ISA variants in Yosys 0.69 + ABC; E0075 takes the two leading candidates — `minimal_complete_7op` (`od128-min`) and `council_non_abort_waitpin` (`WAIT_PIN[25:24]=2'b11`) — all the way through the exact `SramPortsClassic` 8×4 IHP 130 nm SG13CMOS5L LibreLane RTL-to-GDS flow, 3-corner OpenSTA 2.7.0, KLayout DRC, Netgen LVS, and Icarus post-route gate-level netlist simulation.

## Decision & measured routed outcomes

Record E0075 as the first matched full-flow routed physical comparison against submitted `v0.1.0`, while keeping submitted `v0.1.0` (`45c55f7`, interface `0x22`) **100% frozen**:

1. **`minimal_complete_7op` (`od128-min`, 7-op) — Routed Pareto Winner:**
   - Pre-PnR mapped logic saving (`−13.47%` in E0072) **compressed to `−5.75%` routed stdcell area** (`57,766.9` vs `61,294.1 µm²`) after real CTS, hold repair, and routing around the fixed `49,488.5 µm²` SRAM macro.
   - Real routed wirelength fell **`−12.22%`** (`199.24` vs `226.97 mm`), FFs dropped `−16` (`337` vs `353`), slow-corner `Fmax` rose **`69.42` → `71.73 MHz`** (`+463 ps` slack), typ-corner `Fmax` rose **`89.98` → `95.99 MHz`**, and typ 50 MHz power fell **`1.652` → `1.594 mW` (`−3.5%`)**.
   - Passed **0 Route DRC, 0 KLayout DRC, 0 Netgen LVS, 0 3-corner timing/DRV violations**, and **7/7 post-route gate-level protocol checks** (`nl_sha=4d5aabc5eec9`).
   - **Upgrades `H3` falsification from mapped-only to full placed-and-routed CMOS5L silicon closure.**
2. **`council_non_abort_waitpin` (`WAIT_PIN[25:24]=2'b11`) — Routed Sign-Inversion & Clean Closure:**
   - Pre-PnR Yosys (`−0.82%` in E0072) **inverted sign after real PnR** to **`+5.28%` routed stdcell area** (`64,529.1 µm²`), **`+13.32%` wirelength** (`257.22 mm`), and **`63.82 MHz` slow `Fmax`** (`−5.60 MHz` vs `v0.1.0`), directly proving the necessity of full physical closure over synthesis-only comparisons.
   - Still passed **Verilator lint (`RUN_LINTER=1`), `+0` FFs (`353`), 0 Route DRC, 0 KLayout DRC, 0 Netgen LVS, 0 3-corner timing/DRV violations (`+4.33 ns` slow setup slack at 50 MHz)**, and **6/6 post-route gate-level checks** (`nl_sha=ff70095b7e36`) running the 88-word dynamic-`TX0` full-duplex SPI Mode-0 target with 100 ns CS-abort MISO release.

## Claim boundary

Local LibreLane runs used `RUN_MAGIC_DRC=0` while running full KLayout SG13CMOS5L DRC (`0` errors), OpenROAD DRT DRC (`0`), Antenna (`0`), Netgen LVS (`0`), and 3-corner Post-Route OpenSTA (`0` violations). OpenSTA `Fmax`/power are model-based post-route SPEF estimates (`Fabricated silicon: NOT EVALUATED`). Production `v0.1.0` (`tools/production-profile.json`) is unchanged.
