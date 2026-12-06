# D82: Audit Physical CTS Clock Tree, 3-Corner Skew, Industrial OCV Derate Failure Cliffs, and Signal-Integrity / Antenna Signoff

- **Date:** 2026-12-06
- **Status:** Adopted (`E0080`, `PASS_E0080_CTS_OCV_SI_SIGNOFF`)
- **Related:** D48, D76 (`E0074`), D81 (`E0079`)

## Context

`E0074` established 3-corner OpenSTA WNS/Fmax under Tiny Tapeout's baseline `±5%` OCV derating, but did not inspect the physical CTS buffer tree graph, per-sink clock arrival and slew distributions across all `353` flip-flops + `1` SRAM `A_CLK` sink, the exact OCV derating failure cliffs where setup and hold break, worst post-route signal transitions, or pre- vs. post-diode process antenna violations.

## Decision & Measured Evidence (`evidence/E0080-cts-ocv-si-antenna-signoff/`)

1. **Physical CTS Graph (Extracted from Final `v0.1.0` ODB):**
   - `76` active CTS clock buffers (`clkbuf_*`) + `28` dummy balancing loads, maximum buffer depth = `7` stages, driving `353` flip-flops + `1` SRAM `A_CLK` sink across `458` routed clock branches.
2. **3-Corner Propagated Clock Skew & Slew (`OpenSTA 2.7.0` on `6.28 MB` SPEF):**
   - **Slow (`1.08 V, 125 °C`):** FF arrivals `818.06..1004.14 ps`, total FF skew **`186.08 ps`**, max clock slew `133.18 ps`, SRAM `A_CLK = 873.78 ps` (`-79.28 ps` vs. FF median).
   - **Typ (`1.20 V, 25 °C`):** FF arrivals `527.99..649.79 ps`, total FF skew **`121.80 ps`**, max clock slew `91.10 ps`, SRAM `A_CLK = 560.72 ps`.
   - **Fast (`1.32 V, −40 °C`):** FF arrivals `360.66..441.95 ps`, total FF skew **`81.29 ps`**, max clock slew `64.88 ps`, SRAM `A_CLK = 387.46 ps`.
3. **Industrial OCV Timing-Derate Failure Cliffs (`early = 1 − d`, `late = 1 + d`):**
   - **50 MHz Slow Setup Cliff:** Passes through `±40.0%` (`+0.3370 ns`), fails at `±42.5%` (`-0.0386 ns`); exact zero-crossing **`±42.24%`** (`8.4×` Tiny Tapeout `±5%` baseline).
   - **Fast Hold Cliff:** Passes through `±12.5%` (`+0.0087 ns`), fails at `±15.0%` (`-0.0287 ns`); exact zero-crossing **`±13.08%`** (`2.6×` Tiny Tapeout `±5%` baseline). Hold — not setup — is the tighter OCV sensitivity margin on the submitted chip.
4. **Signal Integrity & Process Antenna Repair:**
   - Worst post-route slow signal slew: **`1.6679 ns`** at `_5274_/A1` (`0` max-slew, max-capacitance, or max-fanout DRV violations).
   - Process antenna repair in E0047: **`7` violating Metal3 I/O nets / `7` pins** before repair (worst `uio_in[7]` P/R `1.44`, `287.54/200.0`) → `12` stage-46 repair diodes (`15` total `sg13cmos5l_antennanp` diodes in final GDS) → **`0` nets / `0` pins violations** post-repair.

## Claim Boundary

Flat symmetric OpenSTA OCV derating bounds intra-die process sensitivity on the extracted SPEF without modeling spatial correlation (AOCV/POCV) or dynamic crosstalk noise (`Fabricated silicon: NOT EVALUATED`).
