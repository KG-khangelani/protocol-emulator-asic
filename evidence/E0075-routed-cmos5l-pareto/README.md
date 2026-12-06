# E0075 — Full-Flow IHP 130 nm SG13CMOS5L Placed-and-Routed ISA Pareto Closure (`od128-min` & `council 2'b11` vs. `v0.1.0`)

## Objective

`docs/goals.md` states a strict physical-flow rule: *"A mapped saving alone is not a routed saving; route both variants before claiming a routed cost comparison."* E0072 mapped 10 ISA variants with Yosys 0.69 + ABC. E0075 closes the physical loop by running the **exact `SramPortsClassic` LibreLane v3.1.0.dev4 RTL-to-GDS flow** (pinned IHP SG13CMOS5L PDK `89d42ee6`, identical `1724.16 × 710.64 µm` 8×4 die, identical `RM_IHPSG13_1P_256x32_c2_bm_bist` SRAM macro placement `(20.16, 302.40) FS`, identical PDN/buffer plugins, 3-corner Post-Route OpenSTA 2.7.0, KLayout DRC, Netgen LVS, and Icarus post-route gate-level netlist verification) on isolated copies of both top architectural candidates — with zero edits to the 20 locked physical inputs of submitted `v0.1.0`.

## Matched 130 nm CMOS5L Post-Route Comparison

| Routed 130 nm Chip | FFs | Stdcell Area (µm²) | Total Active (µm²) | Routed Wire (mm) | Slow `Fmax` (50 MHz slack) | Typ `Fmax` (50 MHz slack) | Fast Hold Cliff | Typ Power @ 50 MHz | Route / KLayout DRC / LVS | Post-Route GL Sim |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| Submitted `v0.1.0` (9-op frozen) | `353` | `61,294.1` (+0.00%) | `110,782.6` (+0.00%) | `226.97` (+0.00%) | **69.42 MHz** (`+5.5959` ns) | **89.98 MHz** (`+8.8861` ns) | `0.371` ns | `1.652` mW | `0 / 0 / 0` | E0047 18/18 PASS |
| Routed `od128-min` (7-op, no `SHIFT_BURST`/`STEP`) | `337` | `57,766.9` (-5.75%) | `107,255.4` (-3.18%) | `199.24` (-12.22%) | **71.73 MHz** (`+6.0590` ns) | **95.99 MHz** (`+9.5822` ns) | `0.366` ns | `1.594` mW | `0 / 0 / 0` | 7/7 PASS (`4d5aabc5ee`) |
| Routed `council 2'b11` (shift-preserving `WAIT_PIN`) | `353` | `64,529.1` (+5.28%) | `114,017.6` (+2.92%) | `257.22` (+13.32%) | **63.82 MHz** (`+4.3299` ns) | **96.51 MHz** (`+9.6380` ns) | `0.376` ns | `1.846` mW | `0 / 0 / 0` | 6/6 PASS (`ff70095b7e`) |

## Key Silicon Findings

1. **Mapped vs. routed area compression (`od128-min` 7-op):** Removing `SHIFT_BURST` + `SHIFT_STEP` saved `−13.47%` combinational+sequential area in pre-PnR Yosys mapping (`E0072`), which **compressed to `−5.75%` routed stdcell area (`−3,527.2 µm²`)** after real CTS, hold repair, and routing around the fixed `49,488.5 µm²` SRAM macro — directly demonstrating why nominal synthesis alone overstates routed silicon savings.
2. **Real routed wins on `od128-min` (7-op):** Despite area compression, real post-route **wirelength fell by `−12.22%` (`−27.73 mm`)**, **slow-corner `Fmax` rose from `69.42` → `71.73 MHz` (`+463 ps` slack)**, **typical `Fmax` rose from `89.98` → `95.99 MHz` (`+696 ps`)**, and **typical power dropped `−3.0%`**, passing **0 KLayout DRC, 0 Netgen LVS, 0 Route DRC, 0 setup/hold/slew/cap violations**, and **7/7 post-route gate-level protocol checks** (`nl_sha=4d5aabc5eec9`).
3. **Routed sign-inversion discovery on `council_non_abort_waitpin` (`WAIT_PIN[25:24]=2'b11`):** In pre-PnR Yosys mapping (`E0072`), `council_non_abort_waitpin` measured `−0.82%` smaller than `v0.1.0`. After **real 130 nm placement, CTS, routing, and resizer closure**, stdcell area **flipped sign to `+5.28%` (`64,529.1` vs `61,294.1 µm²`)**, routed wirelength rose **`+13.32%` (`257.22` vs `226.97 mm`)**, and slow-corner `Fmax` dipped from **`69.42` → `63.82 MHz`** as the critical path moved to `store.program_memory` (`A_ADDR`). Yet it still closes **50 MHz with `+4.33 ns` slow setup slack**, **`+0` FFs (`353` FFs)**, **Verilator lint (`RUN_LINTER=1`)**, **0 KLayout DRC**, **0 Netgen LVS**, **0 Route DRC**, **0 timing/electrical violations across all 3 corners**, and **6/6 post-route gate-level checks** (`nl_sha=ff70095b7e36`) executing an **88-word full-duplex dynamic-`TX0` SPI Mode-0 target** with **100 ns MISO release on mid-frame `CS` abort with `SCK` held HIGH**.

## Claim Boundary & Production Freeze

- Local LibreLane runs set `RUN_MAGIC_DRC=0` (saving ~49 min/run) while running complete **KLayout SG13CMOS5L DRC (`0` violations)**, **OpenROAD DRT DRC (`0`)**, **Antenna (`0`)**, **Netgen LVS (`0`)**, and **3-corner Post-Route OpenSTA (`0` violations)** — matching upstream `TinyTapeout/ttihp-cmos5l-sram-example`'s KLayout-DRC policy.
- OpenSTA `Fmax` and power are model-based post-route SPEF estimates (`Fabricated silicon: NOT EVALUATED`).
- Submitted `v0.1.0` (`45c55f7`, interface `0x22`) remains **100% frozen** for the competition deadline; `od128-min` and `council_non_abort_waitpin` are qualified next-generation (`v0.2`) architectural candidates.
