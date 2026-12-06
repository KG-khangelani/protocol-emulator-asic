# D83: Audit 2D Local CMP Metal Density, 3-Chip Official IHP KLayout DRC, and Pure Clock-Launched Adversarial Critical-Path SDF Excitation

- **Date:** 2026-12-06
- **Status:** Adopted (`E0081`, `PASS_E0081_CMP_CRITPATH_DRC_SIGNOFF`)
- **Related:** D48, D76 (`E0074`), D77 (`E0075`), D80 (`E0078`)

## Context

`E0078` measured global GDSII mask densities and swept SDF back-annotated timing on a simple linear `SET` program (which did not break until `125 MHz` slow), while `E0047`'s internal LibreLane stages ran Magic DRC rather than the official IHP SG13CMOS5L KLayout foundry rule deck (`ihp-sg13cmos5l.drc`). Tape-out signoff requires: (1) local 2D sliding-window CMP density auditing across the `1724.16 × 710.64 µm` die, (2) matched official IHP KLayout DRC verification across all 3 routed chips (`v0.1.0`, `od128-min`, `council 2'b11`), and (3) direct dynamic SDF excitation of the exact #1 OpenSTA critical path (`store.program_memory/A_DOUT[24] → 22 combinational gates → _7498_/D`).

## Decision & Measured Evidence (`evidence/E0081-cmp-density-critpath-sdf-drc/`)

1. **KLayout 0.30.12 2D Local CMP Metal-Density Signoff (`v0.1.0.gds`):**
   - Evaluated both an `18×8` (`100×100 µm`) local tile grid and IHP's official `800×800 µm` sliding window (`sg13cmos5l_tech_default.json`). Tile-level GDS contains `0` shuttle-level CMP dummy-fill polygons (`*/22`).
   - **FEOL + Metal1 already meet IHP global and local foundry density bounds pre-fill** thanks to decap/filler cells: `Activ` `40.81%` (`800 µm` max `41.74%`, spec `25–65%`), `GatPoly` `36.85%` (spec `≥ 15%`), `Metal1` `43.74%` (`800 µm` max `45.09%`, spec `25–75%`).
   - **Upper BEOL (`Metal2–4`) exhibits strong west-core vs. east-spare contrast with `0` max-density overfill violations:** `Metal2` `3.33%` (west `8.15%`, east `0.32%`, `100 µm` peak `37.4%`, `800 µm` max `6.84%`), `Metal3` `4.08%` (west `10.69%`, east `0.24%`, peak `38.3%`, `800 µm` max `8.55%`), `Metal4` `16.01%` (west `28.91%`, east `8.73%`, peak `48.6%` over the 144 custom SRAM bridges, `800 µm` max `24.63%`, well below `75%` `MFil.k`), guaranteeing clean headroom for shuttle-level CMP dummy fill.
2. **Independent Official IHP SG13CMOS5L KLayout DRC (`ihp-sg13cmos5l.drc`, `327` Rule Categories):**
   - `v0.1.0` (`10.04 MB`, fresh single-pass E0081 run, `422.9 s`): **`0` violations** across all `327` rule categories (FEOL + BEOL + OFFGRID + ACUTE + ANGLE90 + ANGLE45 + PIN + FORBIDDEN).
   - `od128-min` (`415.1 s`, matched E0075 single-pass): **`0` violations** across all `327` rule categories.
   - `council 2'b11` (`406.7 s`, matched E0075 single-pass): **`0` violations** across all `327` rule categories.
3. **Pure Clock-Launched Adversarial Critical-Path Dynamic SDF Excitation (`A_DOUT[24] → _3913_ → _3986_ → _5386_ → _5954_ → _7498_/D`):**
   - Holding all external inputs 100% static across active `LOOP` bit-24 jump cycles and written/unwritten `word_valid` 128:1 mux transitions eliminates negedge input-launch artifacts and directly exercises `15` dynamic transitions at `dut._7498_.D`:
   - **Slow (`1.08 V, 125 °C`):** `_3913_/X = 6.440 ns` → `_3986_/X = 8.190 ns` → `_5386_/X = 11.590 ns` → **`_7498_/D = 12.200 ns`** (vs. OpenSTA static `14.818 ns`); dynamic breakdown drops **25 MHz earlier** than E0078's non-adversarial `SET` chain (passes `≤ 90.91 MHz` / `11 ns`, fails at **`100.00 MHz`** / `10 ns`).
   - **Typ (`1.20 V, 25 °C`):** `_7498_/D = 7.240 ns`; passes `≤ 142.86 MHz` (`7 ns`), fails at **`166.67 MHz`** (`6 ns`, `33.3 MHz` earlier than E0078).
   - **Fast (`1.32 V, −40 °C`):** `_7498_/D = 4.520 ns`; clean through **`200.00 MHz`** (`5 ns`).

## Claim Boundary

Tile-level CMP density precedes Tiny Tapeout / IHP full-reticle CMP dummy fill. Icarus Verilog `-gspecify` back-annotates post-route cell + SRAM `IOPATH` propagation delays without full `$setup`/`$hold` `TIMINGCHECK` assertions; OpenSTA 2.7.0 (`E0074`, `69.42 MHz` slow) remains the authoritative static timing signoff reference (`Fabricated silicon: NOT EVALUATED`).
