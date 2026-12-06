# E0078 — Lower-Level Physical Silicon Audit: GDSII Lithography Masks, Magic SPICE Transistors, SPEF Parasitics & 3-Corner SDF Timed Gate-Level Simulation

## 1. Real Magic-Extracted Transistor-Level SPICE Inventory (`v0.1.0`)

- **Extracted SPICE netlist:** `4,307,208` bytes (`69-magic-spiceextraction/tt_um_khangelani_protocol_emulator.spice`, `92,922` physical layout instances verified against Netgen LVS)
- **Total physical MOSFETs (Magic instances × pinned PDK SPICE/CDL):** **`265,850`** (`36,306` in `4,679` active standard cells: `18,153` NMOS + `18,153` PMOS; `170,400` in `85,200` decoupling cells; **`59,144`** in the `RM_IHPSG13_1P_256x32` 6T SRAM macro)
- **Total MOSFET channel gate width:** **`560.39 mm`** (`46.83 mm` active logic + `34.46 mm` SRAM + `479.09 mm` decap)

## 2. Extracted SPEF Parasitic RC Database (`v0.1.0`, 6.28 MB)

- **Annotated routed nets:** `4,687`
- **Total routed interconnect capacitance:** **`38.76 pF`** (clock tree: `1.41 pF`)
- **Total routed metal resistance:** **`737.39 kΩ`**

## 3. GDSII Lithography Mask Polygon & Density Audit (`v0.1.0` via KLayout 0.30.12)

| GDS Layer | GDS/DT | Description | Raw Shapes | Merged Polygons | Area (µm²) | Die Density % |
|---|---|---|---:|---:|---:|---:|
| `Activ` | `1/0` | Active Diffusion | `503,128` | `197,939` | `499,991.4` | `40.81%` |
| `GatPoly` | `5/0` | Polysilicon Gate | `381,447` | `304,958` | `451,459.7` | `36.85%` |
| `Cont` | `6/0` | Contact | `2,942,874` | `2,219,796` | `57,490.7` | `4.69%` |
| `Metal1` | `8/0` | Metal 1 Signal/Stdcell | `458,825` | `78,366` | `535,935.5` | `43.74%` |
| `Via1` | `19/0` | Via 1 (M1-M2) | `158,006` | `116,892` | `4,219.8` | `0.34%` |
| `Metal2` | `10/0` | Metal 2 Routing | `178,776` | `36,094` | `40,791.8` | `3.33%` |
| `Via2` | `29/0` | Via 2 (M2-M3) | `109,940` | `97,796` | `3,530.4` | `0.29%` |
| `Metal3` | `30/0` | Metal 3 Routing | `90,101` | `18,203` | `49,998.8` | `4.08%` |
| `Via3` | `49/0` | Via 3 (M3-M4) | `79,054` | `79,054` | `2,853.8` | `0.23%` |
| `Metal4` | `50/0` | Metal 4 Power/Signal | `17,814` | `1,019` | `196,182.8` | `16.01%` |

## 4. True 3-Corner SDF Back-Annotated Post-Route Timed Simulation (`v0.1.0`)

Annotates all post-route cell & SRAM `IOPATH` propagation delays from E0047's Slow (`1.08 V, 125 °C`), Typical (`1.20 V, 25 °C`), and Fast (`1.32 V, −40 °C`) SDF files (filtering only top-level `INTERCONNECT` lines that trigger Icarus's 1-port antenna VPI crash). Executes a 7-word SRAM-prefetch + GPIO sequence at swept clock periods (`20 ns` down to `6 ns`):

| PVT Corner | Annotated Cells / IOPATHs | 50 MHz `T_co` (`clk→uio_out`) | Pin-to-Pin Skew | Fastest Passing Sweep | First Timed Breakdown |
|---|---:|---:|---:|---:|---:|
| Slow (`1.08 V, 125 °C`) | `4,233` / `13,788` | `1.330..2.470 ns` | `1.140 ns` | **100.0 MHz** | 125.0 MHz (8.0 ns) |
| Typ (`1.20 V, 25 °C`) | `4,233` / `13,788` | `0.830..1.570 ns` | `0.740 ns` | **166.7 MHz** | 200.0 MHz (5.0 ns) |
| Fast (`1.32 V, −40 °C`) | `4,233` / `13,788` | `0.540..1.020 ns` | `0.480 ns` | **200.0 MHz** | None in sweep |

## Claim Boundary

Icarus Verilog `-gspecify` back-annotates real Liberty+SPEF-loaded cell & SRAM `IOPATH` propagation delays (causing authentic capture-window failure when `T_clk` drops below propagation delay), while ignoring `$setup`/`$hold` timing-check tasks and top-level `INTERCONNECT` entries; OpenSTA 2.7.0 (`E0074`) remains the authoritative signoff STA engine (`Fabricated silicon: NOT EVALUATED`).
