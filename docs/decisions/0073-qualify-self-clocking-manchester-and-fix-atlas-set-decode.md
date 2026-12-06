# D73 — Qualify self-clocking Manchester TX/CDR RX on frozen `v0.1.0` and fix Protocol Atlas `SET` decode swap

Date: **2026-12-06**

## Context

1. **Silent reference-model defect in Protocol Atlas:** Inspection of `web/src/model.ts` line 10 against `src/m1_engine.v:337-340`, `docs/decisions/0009-m1-provisional-encoding.md`, `docs/isa.md`, and `tools/assembler.py:140` exposed an inverted bit-field extraction for `SET` instructions (`[15:8]` decoded as `value` and `[7:0]` as `oe` instead of `[15:8] = oe`, `[7:0] = value`). All 23 existing Atlas unit tests missed the defect because `test/test_atlas_model.mjs` duplicated the swapped formula while passing pre-decoded structs to `tools/atlas_model_oracle.py`, and `Cycles.tsx`'s specimen used symmetric `0x00010101` (`oe == value == 1`).
2. **Self-clocking bi-phase line coding & clock recovery on frozen `v0.1.0`:** Prior firmware packs covered NRZ (UART), synchronous clocked push-pull (SPI host/target, JTAG), open-drain clocked (I²C, PS/2), time-slot (1-Wire), and pulse-width NZR (WS2812B), but had not tested self-clocking bi-phase encoding or per-bit clock-and-data recovery (CDR) without an external clock wire.

## Decision

1. **Fix `web/src/model.ts` and lock `test/test_atlas_model.mjs` to `tools/assembler.py`:** Restore the hardware `SET` field order `(mask << 16) | (oe << 8) | value` in `web/src/model.ts`, correct `test/test_atlas_model.mjs`, and add a regression test asserting that asymmetric `SET` words emitted directly by `tools/assembler.py` (`0x00010100`, `0x00010001`, `0x00aaf00f`) decode and execute identically.
2. **Keep `v0.1.0` RTL and all twenty SHA-locked physical inputs completely unchanged.**
3. **Add and qualify [`experiments/manchester/`](../../experiments/manchester/) in [E0071](../../evidence/E0071-manchester-cdr/README.md):**
   - `manchester_tx.asm` (92 words): 1.000 Mbit/s (`H = 25` clocks) G.E. Thomas Manchester transmitter for arbitrary 8-bit `TX0` with exact 0-clock skew and constant-time execution (`HALT` at edge 539), combining non-destructive mid-shift `WAIT_PIN(on_timeout=skip)`, non-destructive `LOOP(count=0)` forward jumps, and bidirectional pad self-sensing.
   - `manchester_rx.asm` (65 words): single-wire per-bit CDR receiver (`uio_oe & 0x03 == 0` on every edge) that re-locks phase on every mid-bit transition, tracking +19.0% fast (`H = 21`) through −13.8% slow (`H = 29`) transmitter clock drift while catching mid-frame and final-bit Manchester coding violations (`FRAME_ERR = 1`).
   - All 24 public-pin cases (TX, RX/CDR, negative controls, and 4 end-to-end TX→RX self-loopback runs) pass with byte-for-byte identical trace SHA-256 digests across Icarus RTL, Verilator RTL, and the submitted `v0.1.0` CMOS5L gate-level netlist (`2a0304ae...`).
4. **Clarify `LOOP count=0` forward-jump behavior in [`docs/isa.md`](../isa.md)** to match `src/m1_engine.v:349-351`.

## Boundaries

- Digital RTL and zero-delay functional gate-level netlist evidence only (50 MHz flow target).
- `manchester_tx.asm` relies on uncontested bidirectional pad feedback settling within 420 ns; external contention is explicitly tested as a failing control.
- 1.000 Mbit/s baseband Manchester does not claim 10BASE-T Ethernet compliance (2.5 clocks/half-bit at 50 MHz, differential drivers, CRC-32).
