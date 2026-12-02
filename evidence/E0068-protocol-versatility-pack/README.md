# E0068 — Firmware-only protocol versatility pack (WS2812B, JTAG TAP, PS/2 RX) on unchanged `v0.1.0`

Executed **2026-12-02** inside the locked workbench container (`protocol-emulator-asic-workbench:2026-07-29`, network disabled) against the **exact unchanged `v0.1.0` RTL and submitted CMOS5L gate-level netlist**.

## Result summary

- **Status:** `PASS_PATH1_RTL_AND_SUBMITTED_NETLIST` ([`result.json`](result.json))
- **Hardware edits:** **Zero.** All twenty SHA-locked inputs in [`tools/production-profile.json`](../../tools/production-profile.json) verified identical before and after execution.
- **Submitted netlist verified:** `tt_submission/tt_um_khangelani_protocol_emulator.v` from [`evidence/E0047-g4-submission-candidate/ci-43543626249/14094673928.zip`](../E0047-g4-submission-candidate/ci-43543626249/14094673928.zip) (SHA-256 `2a0304aebbb2c9a287cc16ac0e61221116c4f2001420baa7df9c0ab1f035cd2e`).
- **Cross-backend agreement:** All 24 public-pin case trace SHA-256 digests match **byte for byte** across:
  - **Icarus Verilog RTL:** 24/24 cases PASS (`14.82 s`)
  - **Verilator RTL:** 24/24 cases PASS (`28.03 s`)
  - **Submitted `v0.1.0` CMOS5L gate-level netlist (Icarus):** 24/24 cases PASS (`26.08 s`)

## Assembled programs (`od128-sram-v1`, interface `0x22`)

| Program | Words | Bytes | Schedule | Source SHA-256 (prefix) | Binary SHA-256 (prefix) |
|---|---:|---:|---|---|---|
| [`ws2812b_tx.asm`](../../experiments/protocol_pack/ws2812b_tx.asm) | 18 / 128 | 72 | `FIXED_DISPATCH` (HALT edge 3597) | `8be1011cea5014ea` | `049be0ba51ef2020` |
| [`jtag_tap_scan.asm`](../../experiments/protocol_pack/jtag_tap_scan.asm) | 60 / 128 | 240 | `FIXED_DISPATCH` (HALT edge 1635) | `8da85ccf5d1fc1f4` | `b7f12abab11bf1fc` |
| [`ps2_rx.asm`](../../experiments/protocol_pack/ps2_rx.asm) | 24 / 128 | 96 | `INPUT_DEPENDENT` | `4830024d892546e1` | `b41459a665515384` |

## Scored public-pin matrix (24 cases per backend)

| Protocol | Positive cases | Targeted negative controls | Key independent oracle checks |
|---|---:|---:|---|
| **WS2812B** (pulse-width NZR, 800 kHz) | 5 (`0xA5/0x3C`, `0x00/0x00`, `0xFF/0xFF`, `0x55/0xAA`, `0x81/0x01`) | 2 (`short-t0h-fault` → `high_width_out_of_spec`; `short-reset-fault` → `reset_latch_too_short` 143 < 2,500 clocks) | Pure wire-level pulse decoder on `uio_out[0]`/`uio_oe[0]`: `T0H = 20` clocks (400 ns), `T1H = 40` clocks (800 ns), bit period `62–63` clocks (1,240–1,260 ns), reset latch `>= 2,622` clocks (>52 µs), pin released at `HALT`. |
| **IEEE 1149.1 JTAG TAP** (4-wire scan, 1 MHz) | 4 (`IDCODE=0x5A`, `SCRATCH` write `0x9E` returning `0xC3`, persistent `SCRATCH` readback `0x9E` → `0x47`, `BYPASS=0x00`) | 2 (`tms-setup-fault` → `tdi_tms_changed_on_rising_tck` at edge 1484; `missing-exit-fault` → stalls in `PAUSE_DR`, fails `missing_tap_transition` + `dr_write_mismatch`) | Independent 16-state IEEE 1149.1 TAP model driven only by `(TCK, TMS, TDI)`; enforces `TDO` never driven by controller, setup stability across rising `TCK`, exact TAP state traversal, and `rx_result` readback (`0x62`/`0x63`). |
| **PS/2 RX** (externally clocked open-drain, 12.5 kHz & fast) | 6 (real-time 12.5 kHz `half=2,000` clocks on `0x1C` & `0xF0`, plus `0x00`, `0xFF`, `0x5A`, `0x29` across both parity polarities) | 5 (`bad-parity` caught by host odd-parity validator via `PARITY_BIT` pin; `bad-start`, `bad-stop`, `clock-stall` timeout abort all halt with `FRAME_ERR=1`; `loader-corrupt-readback` aborts at step 115 before commit) | Enforces `uio_oe & 0x07 == 0` on every cycle (never drives `CLK`/`DATA`/dummy TX), `FRAME_OK`/`PARITY_BIT`/`FRAME_ERR` markers, `rx_result` scancode match, and bounded `CLK_TIMEOUT=4,000` abort out of active `LOOP` + `SHIFT_STEP`. |

## Reproducing locally

```powershell
# Dual-simulator RTL qualification (matches .github/workflows/protocol-pack.yaml)
docker run --rm --pull=never --network=none --init --env HOME=/tmp `
  --mount "type=bind,source=$PWD,target=/workspace" --workdir /workspace `
  protocol-emulator-asic-workbench:2026-07-29 `
  python3 experiments/protocol_pack/run.py --out build/protocol-pack-replay

# Add --with-netlist (when CMOS5L stdcell Verilog views are staged at build/local-gl/pdk)
```

## Boundaries

- Digital public-pin RTL and zero-delay functional gate-level netlist simulation at the 50 MHz (20 ns) flow target.
- Does not claim fabricated-silicon measurement, measured Fmax, analog LED/cable/pull-up margins, or owner G6 fluency.
- WS2812B transmits two arbitrary payload bytes (`TX0`/`TX1`, 16 bits) per run because `od128-sram-v1` has no streaming TX FIFO; JTAG scans 8-bit IR and 8-bit DR per transaction; PS/2 validates odd parity in the external host using the chip's latched `PARITY_BIT` pin (`uio[4]`).
