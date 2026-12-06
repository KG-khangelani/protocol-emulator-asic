# D81: Audit Final Tapeout ODB PDN, Run OpenROAD PDNSim Stress Sweep + Severed-Bridge Ablation, and Bound DC Electromigration

- **Date:** 2026-12-06
- **Status:** Adopted (`E0079`, `PASS_E0079_PDN_IR_AND_EM_SIGNOFF`)
- **Related:** D48 (adopted E0045 SRAM production files), D76 (`E0074`), D80 (`E0078`)

## Context

Earlier pre-route PDN geometry checks (`build/audit_g2_sram_pdn_geometry.py`) examined an early G2 ODB before detailed routing and fill, and the official E0047 signoff reported only a single nominal typical-corner IR-drop point (`0.238 mV` VPWR). Tape-out review requires verifying the exact final post-route/post-fill ODB (`27.48 MB`), mapping all `~93k` voltage nodes per rail, stressing the resistive power grid under `69.42 MHz` `Fmax` and `100%` synthetic toggle surge, proving causal contribution of the `144` custom Metal4 SRAM bridges (`connect_sram_power.py`), and bounding DC electromigration (EM).

## Decision & Measured Evidence (`evidence/E0079-pdn-ir-drop-and-em-signoff/`)

1. **Final Post-Route/Post-Fill ODB Geometry (`77bb30a71ccc0ea6...`):**
   - `104/104` SRAM supply pin rectangles (`VDD!`, `VDDARRAY!`, `VSS!`) covered by matching Metal4 PDN (`0` shorts).
   - All `144` custom Metal4 SRAM collar bridges (`72` `VPWR`, `72` `VGND`) verified intact post-route/post-fill.
   - Full-die Metal4 `VPWR`↔`VGND` minimum spacing = `0.3 µm` (`0` opposite-net shorts); `15,531` `VPWR` vias + `15,828` `VGND` vias verified.
2. **Official E0047 2D Voltage-Node Maps (`92,923` `VPWR`, `92,922` `VGND`):**
   - `VPWR` mean `0.0279 mV`, p99 `0.2040 mV`, worst `0.2380 mV` at `FILLER_130_535 (261.37, 498.36 µm)` (SRAM worst `0.2140 mV`).
   - `VGND` mean `0.0248 mV`, p99 `0.1540 mV`, worst `0.1880 mV` at `FILLER_132_377 (184.32, 502.74 µm)`.
3. **5-Scenario OpenROAD `PDNSim` Stress Sweep & Causal Ablation:**
   - `typ_50mhz_nominal` (`1.20 V`, `0.2` activity): `2.710 mW`, combined drop `0.7060 mV` (`0.059%`).
   - `slow_50mhz_nominal` (`1.08 V`, `0.2` activity): `2.140 mW`, combined drop `0.6230 mV` (`0.058%`).
   - `slow_69p42mhz_fmax` (`1.08 V`, `69.42 MHz`): `2.960 mW`, combined drop `0.8650 mV` (`0.080%`).
   - `adversarial_100pct_toggle_slow_50mhz` (`1.08 V`, `1.0` activity): `4.890 mW`, VPWR `0.8380 mV` + VGND `0.6610 mV` = `1.4990 mV` (`0.139%`, `36×` below `5%` rail budget).
   - **75%-Severed-Bridge Ablation (`108/144` custom bridges deleted in scratch ODB):** Under identical `100%` surge (`4.890 mW`), VPWR jumps `0.8380 → 1.0000 mV` (`+19.3%`), VGND jumps `0.6610 → 0.8690 mV` (`+31.5%`), combined sag rises `+24.7%` (`1.4990 → 1.8690 mV`), causally proving the custom Metal4 collar reduces SRAM/core IR drop.
4. **DC Electromigration Margin:**
   - Worst `100%` toggle surge current (`4.528 mA`) distributed across the `36` parallel `2.1 µm` SRAM `VPWR` Metal4 columns is `0.05989 mA/µm` (`16.7×` below conservative `1.0 mA/µm` AlCu DC EM limit; `33.5×` at nominal `50 MHz`).

## Claim Boundary

Static resistive IR-drop (`OpenROAD PDNSim`) and DC EM current-density bounds are evaluated on the locked post-route ODB without touching any production file (`PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM`). Dynamic `L·di/dt` package/bondwire droop and fabricated-silicon pad measurements remain `NOT EVALUATED`.
