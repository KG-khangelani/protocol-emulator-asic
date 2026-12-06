# E0079 — Full-Die 2D PDN, OpenROAD PDNSim IR-Drop Stress Sweep, Final-ODB 144-Bridge Audit & Electromigration Signoff (`v0.1.0`)

## 1. Final Post-Route/Post-Fill ODB SRAM PDN & Clearance Verification

- **Final tapeout ODB SHA-256:** `77bb30a71ccc0ea6...` (`27.48 MB`)
- **SRAM supply pin coverage (`VDD!`, `VDDARRAY!`, `VSS!`):** **`104/104`** covered by matching Metal4 PDN (`0` opposite-net shorts)
- **Custom Metal4 SRAM collar bridges (`connect_sram_power.py`):** **`144`** verified (`72` `VPWR` + `72` `VGND`)
- **Full-die Metal4 `VPWR`↔`VGND` isolation:** `0` shorts, minimum opposite-net spacing = **`0.3 µm`**
- **Full-die PDN vias:** `VPWR` `{'VIA': 15531}`, `VGND` `{'VIA': 15828}`

## 2. Official E0047 2D Voltage-Node Distribution (`~93k` Nodes/Rail)

- **`VPWR` (`1.20 V`):** mean drop `0.0279 mV`, p99 `0.2040 mV`, worst **`0.2380 mV`** at `FILLER_130_535` (`261.37, 498.36 µm`); SRAM terminal worst = `0.2140 mV`
- **`VGND` (`0.00 V`):** mean bounce `0.0248 mV`, p99 `0.1540 mV`, worst **`0.1880 mV`** at `FILLER_132_377` (`184.32, 502.74 µm`)

## 3. OpenROAD PDNSim Multi-Corner Stress Sweep & Severed-Bridge Ablation

| Scenario | Supply | Freq | Activity | Power (mW) | VPWR Worst Drop | VGND Worst Bounce | Combined Sag |
|---|---:|---:|---:|---:|---:|---:|---:|
| `typ_50mhz_nominal` | `1.20 V` | `50.00 MHz` | `0.2` | `2.710` | `0.3900 mV` | `0.3160 mV` | **`0.7060 mV` (0.059%)** |
| `slow_50mhz_nominal` | `1.08 V` | `50.00 MHz` | `0.2` | `2.140` | `0.3440 mV` | `0.2790 mV` | **`0.6230 mV` (0.058%)** |
| `slow_69p42mhz_fmax` | `1.08 V` | `69.42 MHz` | `0.2` | `2.960` | `0.4780 mV` | `0.3870 mV` | **`0.8650 mV` (0.080%)** |
| `adversarial_100pct_toggle_slow_50mhz` | `1.08 V` | `50.00 MHz` | `1.0` | `4.890` | `0.8380 mV` | `0.6610 mV` | **`1.4990 mV` (0.139%)** |
| `ablation_75pct_sram_bridges_severed_surge` | `1.08 V` | `50.00 MHz` | `1.0` | `4.890` | `1.0000 mV` | `0.8690 mV` | **`1.8690 mV` (0.173%)** |

- **Severed-Bridge Ablation Proof:** Removing `108` of the `144` custom Metal4 SRAM bridges (`75%` severed) in a scratch ODB changes worst `VPWR` IR drop under `100%` surge from `0.8380 mV` to `1.0000 mV` (`1.19×`).

## 4. DC Electromigration (EM) Safety Margin

- **Worst-case `100%` toggle surge current (`1.08 V, 125 °C`):** `4.528 mA` (`4.890 mW`).
- Distributed across the `36` parallel `2.1 µm` Metal4 SRAM `VPWR` columns (`75.6 µm` parallel AlCu width), worst-case `100%` toggle surge current density is **`0.05989 mA/µm`** vs. conservative `1.0 mA/µm` AlCu DC EM limit (**`16.7×` safety factor**; **`33.5×` safety factor** at nominal `50 MHz` `2.71 mW`).

## Claim Boundary

OpenROAD PDNSim performs static resistive IR-drop analysis over the extracted Metal1–Metal4 power grid using Liberty switching/internal/leakage power models; dynamic L·di/dt package/bondwire inductive droop and fabricated-silicon pad measurements remain `NOT EVALUATED`.
