# D70 — Qualify firmware-only protocol versatility pack (WS2812B, JTAG TAP, PS/2 RX) on unchanged `v0.1.0`

Date: **2026-12-02**

## Context

The frozen `v0.1.0` silicon candidate (`od128-sram-v1`, interface `0x22`) is physically closed, twice reproduced, and passes all 10 Tiny Tapeout CMOS5L prechecks using ~9.17% of the 8×4 core. Rather than reopening RTL and risking physical churn before the 18 January 2027 deadline, Path 1 tests the competition's core reprogrammability thesis directly: how far can the **exact frozen `v0.1.0` GDS** reach across brand-new protocol and modulation families through firmware alone?

## Decision

1. **Keep `v0.1.0` RTL and all twenty SHA-locked physical inputs completely unchanged.**
2. **Add and qualify three new firmware-only protocol families under [`experiments/protocol_pack/`](../../experiments/protocol_pack/)**:
   - **WS2812B / NeoPixel transmitter (`ws2812b_tx.asm`, 18 words):** Pulse-width-encoded single-wire NZR at 800 kHz for arbitrary `TX0`/`TX1` payloads using `SET HIGH (400 ns) -> DRIVE bit (400 ns) -> SET LOW + SAMPLE (440 ns)` inside `LOOP count=8`, followed by a >50 µs LOW reset latch.
   - **IEEE 1149.1 JTAG TAP master (`jtag_tap_scan.asm`, 60 words):** Full 4-wire scan (`TDI`/`TDO`/`TCK`/`TMS`) walking `Test-Logic-Reset -> Run-Test/Idle -> Shift-IR (TX0) -> Update-IR -> Shift-DR (TX1, capturing TDO into rx_result) -> Update-DR -> Run-Test/Idle`, including atomic last-bit `TMS=1` exit via `DRIVE`'s auxiliary mask.
   - **Externally clocked open-drain PS/2 receiver (`ps2_rx.asm`, 24 words):** Captures arbitrary 8-bit scancodes at real-time 12.5 kHz (`40 µs` half-period) and fast rates while keeping `CLK`/`DATA` strictly released (`oe=0`), validating start/stop bits, latching the sampled 9th parity bit onto `uio[4]` for host odd-parity verification, and aborting cleanly on stalled clocks (`CLK_TIMEOUT=4,000`).
3. **Require independent wire-level oracles, negative controls, cross-simulator agreement, and submitted-netlist verification:** Recorded in [E0068](../../evidence/E0068-protocol-versatility-pack/README.md) (`PASS_PATH1_RTL_AND_SUBMITTED_NETLIST`: 24/24 cases with byte-for-byte identical public-pin trace hashes across Icarus RTL, Verilator RTL, and the submitted `v0.1.0` CMOS5L gate-level netlist).
4. **Add a dedicated pinned-workbench CI workflow** ([`.github/workflows/protocol-pack.yaml`](../../.github/workflows/protocol-pack.yaml)) so all 24 dual-simulator cases stay continuously verified without disturbing G3's frozen 13-example catalog.

## Explicit versatility boundaries

- Single-run payload capacity remains bounded by `v0.1.0`'s two TX bytes and one RX byte (no FIFOs); protocols requiring dynamic bit-stuffing/CRC (CAN, low-speed USB) or 2.5-clock Manchester recovery (10BASE-T) remain outside `v0.1.0`'s scope and are documented transparently as architectural boundaries rather than workarounds.
- E0068 provides digital RTL and zero-delay functional gate-level netlist evidence only; fabricated silicon and physical board margins remain separate.
