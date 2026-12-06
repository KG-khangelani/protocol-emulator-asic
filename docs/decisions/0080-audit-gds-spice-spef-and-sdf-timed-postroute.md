# D80 — Audit GDSII Lithography Masks, Magic SPICE Transistors, SPEF Parasitics, Routed Metal2–4 Geometry, and 3-Corner SDF Timed Post-Route Simulation (`E0078`)

- **Status:** Accepted (physical audit & telemetry; production lock `v0.1.0` unchanged)
- **Date:** 2026-12-06
- **Evidence:** [E0078-gds-spice-spef-sdf-audit](../../evidence/E0078-gds-spice-spef-sdf-audit/README.md) (`result.json`, `PASS_E0078_LOWER_LEVEL_PHYSICAL_AUDIT`)

## Context

Prior post-route signoff (`E0047`, `E0074`, `E0075`) proved DRC/LVS cleanliness and 3-corner OpenSTA static timing/power, but had not audited the lower physical artifacts inside the tapeout archive: GDSII lithography mask-layer polygon counts and CMP densities, Magic-extracted transistor-level SPICE device counts and gate channel width, extracted SPEF parasitic RC distributions, routed Metal2–Metal4 track geometry, or dynamic 3-corner SDF back-annotated post-route timed simulation.

## Decision

Execute and record `experiments/lower_levels/audit_physical_stack.py` (`E0078`) across all three routed 130 nm SG13CMOS5L chips (`v0.1.0`, `od128-min`, `council 2'b11`):

1. **KLayout 0.30.12 GDSII Lithography Audit (`klayout.db`):** Audited all 10 physical mask layers (`Activ`, `GatPoly`, `Cont`, `Metal1`–`Metal4`, `Via1`–`Via3`) across all three 10 MB GDS files (`v0.1.0`: `458,825` Metal1 shapes at `43.74%` density; `2,942,874` Contact shapes; `16.01%` Metal4 density).
2. **Magic SPICE + Pinned PDK Transistor Inventory (`v0.1.0`):** Cross-referenced `92,922` Magic-extracted layout instances (`4.31 MB` SPICE, Netgen LVS 0 errors) against pinned PDK stdcell SPICE and `RM_IHPSG13_1P_256x32_c2_bm_bist.cdl`: **`265,850` total physical MOSFETs** (`36,306` in `4,679` active stdcells = `18,153` NMOS + `18,153` PMOS; **`59,144`** in the 6T SRAM macro; `170,400` in `85,200` decoupling cells) totaling **`560.39 mm`** of 130 nm gate channel width.
3. **SPEF Parasitic RC Audit (`v0.1.0`, `6.28 MB`):** `4,687` annotated routed nets totaling **`38.76 pF`** wire capacitance (`1.41 pF` clock tree) and **`737.39 kΩ`** total wire resistance, with top-10 capacitive and Elmore-RC nets exported.
4. **DEF Routed Metal2–Metal4 Track Extraction:** Extracted real signal wire segments across all three routed DEFs (`v0.1.0`: `79.78 mm` M2, `127.89 mm` M3, `19.31 mm` M4 = `226.98 mm`) for live layer-by-layer rendering in the React 19 Silicon Studio Die X-Ray.
5. **True 3-Corner SDF Back-Annotated Post-Route Timed Simulation (`Icarus -gspecify`):** Annotated all `4,233` timed cells / `13,788` `IOPATH` propagation delays (including the SRAM macro's `A_CLK → A_DOUT` propagation delay) across Slow (`1.08 V, 125 °C`), Typ (`1.20 V, 25 °C`), and Fast (`1.32 V, −40 °C`) corners with `0` SDF errors:
   - **Slow:** 50 MHz `T_co = 1.330..2.470 ns` (skew `1.140 ns`), passing up to `100.0 MHz`, first dynamic timed breakdown at **`125.0 MHz` (`8.0 ns`)**.
   - **Typ:** 50 MHz `T_co = 0.830..1.570 ns` (skew `0.740 ns`), passing up to `166.7 MHz`, first dynamic timed breakdown at **`200.0 MHz` (`5.0 ns`)**.
   - **Fast:** 50 MHz `T_co = 0.540..1.020 ns` (skew `0.480 ns`), passing through **`200.0 MHz` (`5.0 ns`)**.

## Claim Boundary

Icarus `-gspecify` simulates cell and SRAM `IOPATH` propagation delays while ignoring `$setup`/`$hold` checks and top-level `INTERCONNECT` entries; OpenSTA 2.7.0 (`E0074`) remains the authoritative signoff STA `Fmax` reference (`69.42 MHz` slow / `89.98 MHz` typ / `98.94 MHz` fast). Fabricated silicon remains `NOT EVALUATED`. Production lock `v0.1.0` (`tools/production-profile.json`) is unchanged.
