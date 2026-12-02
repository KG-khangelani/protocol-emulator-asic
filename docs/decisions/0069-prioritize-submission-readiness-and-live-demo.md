# D69 — Cap iCE40 pad-turnoff characterization; focus remaining time on submission readiness, fluency, and live demo

Date: **2026-12-02**

## Context

Between 24 and 26 November 2026, seventeen post-release experiments (`E0051`–`E0067`) exercised the frozen `v0.1.0` design on physical Welland FabricFox iCE40UP5K + RP2350 boards (12.5 MHz) and prepared local breakout/sensor tooling. Those campaigns demonstrated live physical UART (exact rate, ±2% baud offsets, independent HFOSC/crystal oscillators), scaled 126-word SPI target abort/stall recovery, native I²C reads/stretching/timeout, and 1-Wire 17-slot peer exchanges.

However, the remaining open electrical tasks (`SPI-TARGET-T04`, `BENCH-T01` current calibration, `I2C-BENCH-T01` threshold crossings) converged on measuring 56 ns–77 ns RC settling across 13–17 pF oscilloscope probes on an **iCE40UP5K FPGA breakout** — potentially requiring calibrated scope rental or ~R45,825 instrument outlays. At the same time:

1. Measuring an iCE40UP5K FPGA pad's turnoff current characterizes the **FPGA surrogate and breadboard jig**, not the IHP 130 nm CMOS5L ASIC pads.
2. The `atlas` CI workflow had been failing on `main` since 25 November due to hypothesis-table drift between `docs/research-ledger.md` and `web/src/data/atlas.json`.
3. Public-facing entry points (`README.md`, Tiny Tapeout datasheet `docs/info.md`, `docs/submission.md`) lagged behind the closed G4/G5 releases and FabricFox physical results.
4. Shuttle-policy compatibility of our custom `SramPortsClassic` flow and `sram_magicrc.tcl` alignment had not yet been audited against Tiny Tapeout's official CMOS5L SRAM reference (`TinyTapeout/ttihp-cmos5l-sram-example`).
5. Owner fluency (`G6`, including M0 teach-back and `od128-sram-v1` technical defense) remained at 0/5 demonstrated criteria.

## Decision

1. **Cap the iCE40 pad-turnoff / calibrated-scope branch (`SPI-TARGET-T04`, `BENCH-T01` analog branch current, `I2C-BENCH-T01` analog threshold sweep) as optional/deferred.** Retain `E0051`–`E0067` and their honest electrical limits intact; do **not** purchase high-cost lab instruments or block submission work chasing FPGA-surrogate nanoseconds.
2. **Prioritize the four highest-leverage submission activities ahead of the 11 January 2027 package checkpoint (18 January 2027 deadline):**
   - Keep all CI workflows green (including `atlas`, restored in `baf6cae`).
   - Maintain a crisp, judge-readable front door (`README.md`, `docs/info.md`, `docs/submission.md`) without altering the twenty SHA-locked `v0.1.0` physical inputs or rewriting historical evidence.
   - Track the three concrete shuttle-intake confirmation items from the [2026-12-02 Tiny Tapeout CMOS5L shuttle-policy audit](../research/shuttle-policy-audit-2026-12-02.md) once the competition entry form opens.
   - Support owner fluency (`G6`) using [`docs/learning/od128-sram-defense.md`](../learning/od128-sram-defense.md) when the owner resumes learning checkpoints (never auto-promoting `progress.json`).
3. **Keep optional local hardware spending minimal:** If a live local demo or real DS18B20 trial (`ONEWIRE-BENCH-T01`) is run, limit it to the low-cost Pico + sensor breadboard setup (~R160–R200) and a concise recorded demonstration of UART, SPI, I²C, and 1-Wire rather than high-cost analog turnoff instrumentation.

## Consequences and boundaries

- The frozen `v0.1.0` physical candidate (`45c55f7`, 20 locked inputs in `tools/production-profile.json`) and `v0.1.1` software release remain unchanged.
- Unmeasured electrical quantities (calibrated MISO/UART turnoff current, I²C receiver threshold margin, and fabricated IHP 130 nm pad electricals) remain explicitly recorded as open boundaries — none is converted into a pass.
