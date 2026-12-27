# Firmware protocol versatility pack (`ws2812b_tx`, `jtag_tap_scan`, `ps2_rx`)

> **This page describes the earlier 0x22 chip.** The entry is now interface `0x24`. Run the commands of this page in the
> copy made by `python tools/use_0x22.py --out build/0x22`. For 0x24, the [programs](../experiments/two_channel/README.md#programs)
> include WS2812, JTAG and both sides of PS/2 with longer data. [Run the 0x22 checks](../reference/0x22/README.md)

Beyond the three baseline protocols (UART, four-mode SPI, Standard-mode I²C), the triggered waveform fault injector (G5), the 126-word externally clocked SPI target (`E0056`), and the 85-word 1-Wire power query (`E0061`–`E0062`), **three additional protocol families** run on the **exact unchanged frozen `v0.1.0` silicon candidate** (`od128-sram-v1`, interface `0x22`) — verified in [E0068](../evidence/E0068-protocol-versatility-pack/README.md) across Icarus RTL, Verilator RTL, and the submitted `v0.1.0` CMOS5L gate-level netlist.

Together, these demonstrate **eight distinct protocol and modulation paradigms** on one 817-line programmable core with zero protocol-specific RTL blocks.

## 1. WS2812B / NeoPixel (`experiments/protocol_pack/ws2812b_tx.asm` — 18 words)

- **Paradigm:** Single-wire pulse-width-encoded NZR (800 kHz @ 50 MHz).
- **Pins:** `uio[0]` = `DIN` (push-pull output, released after reset latch), `uio[1]` = unused RX (always released).
- **Key ISA insight:** `od128-sram-v1` has no dedicated PWM peripheral, yet arbitrary `TX0`/`TX1` bytes modulate exact WS2812B pulses inside `LOOP count=8`:
  1. `SET` drives `DIN = 1` for 20 clocks (400 ns — unconditional `T0H`).
  2. `DRIVE` outputs the next MSB serial bit `b` for 20 clocks (400 ns — stays HIGH for 800 ns `T1H` if `b=1`, drops LOW if `b=0`).
  3. `SET` drives `DIN = 0` + `SAMPLE delay=20` holds LOW for 22 clocks (440 ns — advancing the shift register at 62 clocks = 1,240 ns/bit, inside WS2812B's 1,250 ± 150 ns window).
  4. `WAIT cycles=2599` holds `DIN = 0` for >52 µs (>50 µs reset latch) before releasing `DIN` and `HALT`ing.
- **Limit:** Sends two arbitrary payload bytes (16 bits) per run (no TX FIFO).

## 2. IEEE 1149.1 JTAG TAP controller (`experiments/protocol_pack/jtag_tap_scan.asm` — 60 words)

- **Paradigm:** 4-wire synchronous TAP state-machine scan bus (1 MHz `TCK` @ 50 MHz).
- **Pins:** `uio[0]` = `TDI`, `uio[1]` = `TDO` (always input), `uio[2]` = `TCK`, `uio[3]` = `TMS`.
- **Key ISA insight:** `DRIVE`'s auxiliary GPIO mask updates `TDI`, `TCK=0`, and `TMS` atomically on the falling edge, while `SAMPLE` captures synchronized `TDO` during `TCK=1`. A `LOOP count=7` with `TMS=0` followed by one final `DRIVE` with `TMS=1` executes IEEE 1149.1's simultaneous last-bit shift and `Shift-IR/DR -> Exit1-IR/DR` transition. One 60-word run resets the TAP (`5× TMS=1`), loads arbitrary 8-bit `IR` (`TX0`), shifts arbitrary 8-bit `DR` (`TX1`) while capturing `TDO` into `rx_result`, updates `DR`, returns to `Run-Test/Idle`, and releases all pins.
- **Verified behavior:** Tested against an independent 16-state IEEE 1149.1 TAP behavioral model (`IDCODE = 0x5A`, persistent writable `SCRATCH` register verified across sequential write/readback scans, `BYPASS = 0x00`, plus TMS-setup and missing-exit negative controls).

## 3. PS/2 device-to-host receiver (`experiments/protocol_pack/ps2_rx.asm` — 24 words)

- **Paradigm:** Externally clocked open-drain serial frame (10–16.7 kHz, verified at real-time 12.5 kHz / 40 µs half-period and fast rates).
- **Pins:** `uio[0]` = `PS2_CLK` (open-drain input, always released), `uio[1]` = `PS2_DATA` (open-drain input, always released), `uio[2]` = dummy TX pin (`TX0=0xFF` with `drive=open_drain` keeps `oe=0` on every cycle), `uio[3]` = `FRAME_OK`, `uio[4]` = `PARITY_BIT`, `uio[5]` = `FRAME_ERR`.
- **Key ISA insight:** Captures arbitrary 8-bit scancodes (`0x00`..`0xFF`) LSB-first on falling `CLK` edges into `rx_result`, validates start (`0`) and stop (`1`) bits, branches on the 9th bit to latch the sampled parity level onto `uio[4]` so the external host validates odd parity, and exits cleanly with `FRAME_ERR=1` if a clock stalls (`CLK_TIMEOUT = 4,000` clocks = 80 µs).

## Running the suite

```powershell
# Offline oracle + assembler unit tests (host Python, < 1 second)
python -m unittest discover -s test -p "test_protocol_pack_oracles.py" -v

# Full dual-simulator RTL qualification inside the locked Docker workbench (~45 seconds)
docker run --rm --pull=never --network=none --init --env HOME=/tmp `
  --mount "type=bind,source=$PWD,target=/workspace" --workdir /workspace `
  protocol-emulator-asic-workbench:2026-07-29 `
  python3 experiments/protocol_pack/run.py --out build/protocol-pack-local
```

See [D70](decisions/0070-qualify-firmware-protocol-versatility-pack.md) and [E0068](../evidence/E0068-protocol-versatility-pack/README.md) for full receipts, binary digests, and claim boundaries.
