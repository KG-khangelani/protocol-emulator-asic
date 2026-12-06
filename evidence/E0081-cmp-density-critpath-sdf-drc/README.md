# E0081 — KLayout 2D Sliding-Window CMP Local Density, 3-Chip Independent Official IHP KLayout DRC, & Adversarial Critical-Path Dynamic SDF Excitation

## 1. KLayout 0.30.12 2D Local CMP Metal-Density Signoff (`v0.1.0.gds`)

Tile-level Tiny Tapeout GDS contains `0` shuttle-level CMP dummy-fill polygons (`*/22`); IHP inserts shuttle CMP fill across the full reticle. Auditing both the `18×8` (`100×100 µm`) tile grid and the official `800×800 µm` IHP sliding window proves **`0` max-density overfill violations** anywhere on the die while quantifying the exact density gradient between the active western core (`x < 600 µm`, SRAM + 4,680 cells) and the spare eastern tiles (`x ≥ 600 µm`).

| Layer | GDS | Global (%) | West Active Avg (%) | East Spare Avg (%) | 100 µm Tile Min..Max (%) | 800 µm Max (%) | IHP Max Limit | Overfill? |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `Activ` | `1/0` | `40.81%` | `38.13%` | `39.90%` | `25.4..42.3%` | `41.74%` | `≤ 65.0%` | `0 (PASS)` |
| `GatPoly` | `5/0` | `36.85%` | `31.19%` | `37.71%` | `17.8..40.5%` | `39.60%` | `—` | `0 (PASS)` |
| `Metal1` | `8/0` | `43.74%` | `40.18%` | `42.87%` | `26.2..45.8%` | `45.09%` | `≤ 75.0%` | `0 (PASS)` |
| `Metal2` | `10/0` | `3.33%` | `8.15%` | `0.32%` | `0.2..37.4%` | `6.84%` | `≤ 75.0%` | `0 (PASS)` |
| `Metal3` | `30/0` | `4.08%` | `10.69%` | `0.24%` | `0.1..38.3%` | `8.55%` | `≤ 75.0%` | `0 (PASS)` |
| `Metal4` | `50/0` | `16.01%` | `28.91%` | `8.73%` | `5.6..48.6%` | `24.63%` | `≤ 75.0%` | `0 (PASS)` |
| `TopMetal1` | `126/0` | `0.00%` | `0.00%` | `0.00%` | `0.0..0.0%` | `0.00%` | `≤ 70.0%` | `0 (PASS)` |

## 2. Independent Official IHP SG13CMOS5L KLayout DRC (`ihp-sg13cmos5l.drc`, `327` Rule Categories) Across All 3 Routed Chips

| Chip | Routed GDS Size | Rule Categories | Total Violations | Runtime | Source | Status |
|---|---:|---:|---:|---:|---|---|
| `v0.1.0` | `10,044,774 B` | `327` | **`0`** | `422.9 s` | `fresh_E0081_single_pass` | `PASS` |
| `od128-min` | `9,713,302 B` | `327` | **`0`** | `415.1 s` | `matched_E0075_single_pass` | `PASS` |
| `council_2b11` | `10,316,266 B` | `327` | **`0`** | `406.7 s` | `matched_E0075_single_pass` | `PASS` |

## 3. True Adversarial Critical-Path (`A_DOUT[24] → 22 gates → _7498_/D`) Dynamic SDF Excitation

Directly excited the #1 OpenSTA static critical path (`store.program_memory/A_DOUT[24] → _3913_ → ... → _5954_ → _7498_/D`, OpenSTA slow static arrival `14.8175 ns`, static `Fmax = 69.42 MHz`) using alternating `LOOP` jump bit-24 flips and written/unwritten `word_valid` 128:1 mux transitions, probing internal gate arrival times in picoseconds:

| PVT Corner | `_3913_/X` (ns) | `_3986_/X` (ns) | `_5386_/X` (ns) | `_5954_/X` (ns) | **`_7498_/D` Endpoint (ns)** | Adversarial Sweep Pass | First Failing Freq |
|---|---:|---:|---:|---:|---:|---:|---:|
| Slow (`1.08 V, 125 °C`) | `6.44` | `8.19` | `11.59` | `12.2` | **`12.2 ns`** | `≤ 90.91 MHz` | `100.0 MHz` |
| Typ (`1.20 V, 25 °C`) | `3.85` | `4.87` | `6.87` | `7.24` | **`7.24 ns`** | `≤ 142.86 MHz` | `166.67 MHz` |
| Fast (`1.32 V, −40 °C`) | `2.39` | `3.04` | `4.28` | `4.52` | **`4.52 ns`** | `≤ 200.0 MHz` | `>200 MHz` |

## Claim Boundary

Tile-level CMP density is evaluated before Tiny Tapeout / IHP full-reticle CMP fill insertion. Icarus Verilog `-gspecify` back-annotates post-route cell IOPATH delays from the 3-corner SDFs (not full setup/hold `TIMINGCHECK` assertions), providing dynamic propagation arrival measurements complementary to OpenSTA static signoff (`Fabricated silicon: NOT EVALUATED`).
