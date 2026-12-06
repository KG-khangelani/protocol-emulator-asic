# E0080 — Physical CTS Clock-Tree Topology, 3-Corner Skew, On-Chip Variation (OCV) Derate Cliffs & Signal-Integrity / Antenna Signoff (`v0.1.0`)

## 1. Physical Clock Tree (CTS) Topology & 3-Corner Skew (`354` Sinks)

- **Extracted from final ODB:** `76` active CTS buffers + `28` dummy balancing loads, max depth `7` stages, driving `353` flip-flops + `1` SRAM `A_CLK` sink (`458` routed clock branches).

| PVT Corner | FF Arrival Range (ps) | Total FF Skew (ps) | Max Clock Slew (ps) | SRAM `A_CLK` Arrival (ps) | SRAM − FF Median (ps) |
|---|---:|---:|---:|---:|---:|
| Slow (`1.08 V, 125 °C`) | `818.06..1004.14` | **`186.08 ps`** | `133.18` | `873.78` | `-79.28` |
| Typ (`1.20 V, 25 °C`) | `527.99..649.79` | **`121.8 ps`** | `91.1` | `560.72` | `-54.07` |
| Fast (`1.32 V, −40 °C`) | `360.66..441.95` | **`81.29 ps`** | `64.88` | `387.46` | `-32.81` |

## 2. Industrial On-Chip Variation (OCV) Timing-Derate Failure Cliffs

Swept symmetric intra-die timing derating (`early = 1 − d`, `late = 1 + d`) from `±0%` up to `±45%` (Tiny Tapeout signoff baseline is `±5%`):

- **50 MHz Slow Setup OCV Cliff:** Passes through **`±40.0%`** OCV derate (exact zero-crossing **`±42.24%`**, first failing point `±42.5%`, i.e., `8.4×` standard `±5%` OCV).
- **Fast Hold OCV Cliff:** Passes through **`±12.5%`** OCV derate (exact zero-crossing **`±13.08%`**, first failing point `±15.0%`, i.e., `2.6×` standard `±5%` OCV).

| OCV Derate (±%) | Slow 50 MHz Setup WNS (ns) | Slow R2R WNS (ns) | Fast Hold WNS (ns) | Fast Hold R2R (ns) |
|---:|---:|---:|---:|---:|
| `±0.0%` | `+6.3472` | `+6.3472` | `+0.1444` | `+0.1444` |
| `±5.0%` | `+5.5959` | `+5.5959` | `+0.1208` | `+0.1208` |
| `±7.5%` | `+5.2203` | `+5.2203` | `+0.0834` | `+0.0834` |
| `±10.0%` | `+4.8446` | `+4.8446` | `+0.0460` | `+0.0460` |
| `±12.5%` | `+4.4690` | `+4.4690` | `+0.0087` | `+0.0087` |
| `±15.0%` | `+4.0933` | `+4.0933` | `-0.0287` | `-0.0287` |
| `±17.5%` | `+3.7177` | `+3.7177` | `-0.0661` | `-0.0661` |
| `±20.0%` | `+3.3421` | `+3.3421` | `-0.1034` | `-0.1034` |
| `±25.0%` | `+2.5908` | `+2.5908` | `-0.1782` | `-0.1782` |
| `±30.0%` | `+1.8395` | `+1.8395` | `-0.2529` | `-0.2529` |
| `±35.0%` | `+1.0883` | `+1.0883` | — | — |
| `±40.0%` | `+0.3370` | `+0.3370` | — | — |
| `±42.5%` | `-0.0386` | `-0.0386` | — | — |
| `±45.0%` | `-0.4143` | `-0.4143` | — | — |

## 3. Signal Integrity (Slew) & Process Antenna Signoff

- **Worst post-route slow signal slew:** **`1.6679 ns`** at `_5274_/A1` (`0` max-slew / max-cap / max-fanout DRV violations).
- **Process Antenna Repair:** Pre-repair `7` violating nets (`7` pins) → `12` repair diodes inserted in stage 46 (`15` total `sg13cmos5l_antennanp` diodes in final GDS) → post-repair **`0` nets / `0` pins (`0` violations)**.

## Claim Boundary

OpenSTA 2.7.0 evaluates static lumped/RC-tree timing, flat OCV derating, and transition-time signoff on the extracted 6.28 MB SPEF (`Fabricated silicon: NOT EVALUATED`).
