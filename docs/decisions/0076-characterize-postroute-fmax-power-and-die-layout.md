# D76 — Characterize post-route 3-corner OpenSTA Fmax, power, hold cliff, and physical die layout of submitted `v0.1.0`

Date: 2026-12-06
Status: Accepted (analytical characterization; zero RTL or production changes)
Evidence: [E0074](../../evidence/E0074-postroute-silicon-characterization/README.md)

## Context

Prior to E0074, submitted `v0.1.0` (`45c55f7` / E0047) carried 50 MHz (`20.0 ns`) pass/fail signoff slacks (`+5.5959 ns` slow setup, `+0.1208 ns` fast hold) without an explicit 3-corner post-route `Fmax` ceiling, clock-uncertainty hold cliff, critical-path delay attribution to named RTL registers, frequency-power curve, or spatially extracted physical floorplan.

## Decision

Adopt `experiments/silicon_characterization/analyze_v010.py` and the curated E0074 characterization record as the authoritative model-based post-route timing, power, and physical-layout reference for submitted `v0.1.0`:

1. **Exact 3-corner post-route OpenSTA 2.7.0 `Fmax` envelope** (on E0047's exact 6.28 MB SPEF + official 4.0 ns I/O SDC + pinned IHP SG13CMOS5L PDK):
   - Slow (`1.08 V, 125 °C`): Full-chip `Fmax` = **69.42 MHz** (`14.404 ns`), Core Reg-to-Reg `Fmax` = **69.42 MHz**.
   - Typical (`1.20 V, 25 °C`): Full-chip `Fmax` = **89.98 MHz** (`11.114 ns`), Core Reg-to-Reg `Fmax` = **112.16 MHz** (`8.916 ns`).
   - Fast (`1.32 V, −40/−55 °C`): Full-chip `Fmax` = **98.94 MHz** (`10.107 ns`), Core Reg-to-Reg `Fmax` = **172.88 MHz** (`5.784 ns`).
2. **Primary slow-corner bottleneck identified at RTL level:** `store.program_memory/A_DOUT[24]` (`5.4155 ns` SRAM read = ~39% of active data-path delay) → 22 combinational decode/next-PC gates → `_7498_` (`store.read_present`).
3. **Hold-margin sensitivity cliff:** At the limiting fast corner (`1.32 V, −40/−55 °C`), hold timing fails once clock uncertainty exceeds **`0.371 ns`** (`+120.8 ps` above the `0.250 ns` signoff budget).
4. **Power scaling (`1.20 V, 25 °C`):** `0.482 mW` at `12.5 MHz` · `1.652 mW` at `50.0 MHz` (`0.0678 mW` static leakage).
5. **Physical layout extraction:** All `4,680` active placed standard cells + `RM_IHPSG13_1P_256x32_c2_bm_bist` macro (`49,488.50 µm²`) + `43` perimeter I/O pins extracted directly from E0047's 14.1 MB routed DEF for interactive die inspection.

## Claim boundary

Model-based OpenSTA 2.7.0 post-route signoff characterization only; NOT measured silicon `Fmax` or silicon power (`Fabricated silicon: NOT EVALUATED`). All 20 locked physical inputs of `v0.1.0` remain byte-identical.
