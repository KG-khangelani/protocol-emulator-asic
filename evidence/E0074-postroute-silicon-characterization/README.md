# E0074 — Post-Route 3-Corner OpenSTA Fmax, Power, Hold-Cliff & Physical Die Characterization (`v0.1.0`)

## Scope & claim boundary

Model-based post-route static timing and power analysis executed with **OpenSTA 2.7.0** inside the pinned LibreLane container on the **exact submitted `v0.1.0` routed netlist, 6.28 MB parasitic SPEF, official Tiny Tapeout SDC, and 14.1 MB routed DEF** from E0047 (`ci-43543626249/14094913228.zip`), using the pinned IHP SG13CMOS5L PDK (`89d42ee6`).

- **What this proves:** Exact post-route STA timing ceilings (`Fmax`), critical-path delay attribution, hold-margin uncertainty cliff, corner power scaling, and placed physical cell coordinates for the submitted `v0.1.0` layout.
- **What this does NOT prove:** Fabricated silicon `Fmax` or measured board power (`Fabricated silicon: NOT EVALUATED`). The fast corner mixes `-40 °C` stdcells with the vendor `-55 °C` SRAM Liberty view (matching E0047 signoff).

## 3-Corner Post-Route Timing & `Fmax` Envelope

| PVT Corner | 50 MHz Setup Slack (All / R2R) | 50 MHz Hold Slack | Hold Uncertainty Cliff | Full-Chip `Fmax` (4 ns I/O) | Core Reg-to-Reg `Fmax` |
|---|---:|---:|---:|---:|---:|
| Slow (`1.08 V, 125 °C`) | `+5.5959` / `+5.5959` ns | `+0.6680` ns | `0.918` ns | **69.42 MHz** (`14.404` ns) | **69.42 MHz** (`14.404` ns) |
| Typical (`1.20 V, 25 °C`) | `+8.8861` / `+11.0842` ns | `+0.3233` ns | `0.573` ns | **89.98 MHz** (`11.114` ns) | **112.16 MHz** (`8.916` ns) |
| Fast (`1.32 V, -40/-55 °C`) | `+9.8931` / `+14.2156` ns | `+0.1208` ns | **`0.371` ns** | **98.94 MHz** (`10.107` ns) | **172.88 MHz** (`5.784` ns) |

## Slow-Corner Critical-Path Anatomy (`store.program_memory` → `_7498_`)

- **Startpoint:** `store.program_memory` (`RM_IHPSG13_1P_256x32_c2_bm_bist`)
- **Endpoint:** `_7498_` (RTL register **`store.read_present`**)
- **Stages:** `47` timing hops, arrival `14.8175` ns vs. required `20.4134` ns at 20.0 ns (`+5.5959` ns slack)
- **Delay decomposition:** launch clock `0.8738` ns · SRAM `A_CLK→A_DOUT` **`5.4155` ns** · combinational cells `8.4573` ns · routed RC interconnect `0.0707` ns

## Power & Physical Layout Summary (`v0.1.0`)

- **Die area:** `1724.16 × 710.64 µm` (`1,225,257.06 µm²`, Tiny Tapeout 8×4)
- **Active placed instances:** `4,680` (`61,294.10 µm²` stdcells + `49,488.50 µm²` SRAM macro = **`110,782.60 µm²`**)
- **Total routed wirelength:** `226,973 µm` (`226.97 mm`), worst IR drop `0.2380 mV`
- **Typical power (`1.20 V, 25 °C`):** `0.482 mW` at 12.5 MHz · **`1.652 mW`** at 50 MHz (`0.0678 mW` static leakage)

## Reproduction

```bash
python experiments/silicon_characterization/analyze_v010.py
```
