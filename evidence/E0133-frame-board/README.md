# E0133. The USB and Ethernet candidate runs on FPGA boards

26 December 2026 · [Bench](../../experiments/frame_board/) · [Candidate](../../experiments/frame_unit/README.md) · [Image](image.json) · [Simulation](simulation.json)

**The candidate with interface ID 0x23 ran on two public Tiny Tapeout iCE40UP5K boards. The full
suite passed 263 of 263 tests on each. No fault in the candidate's RTL was found.** USB ran at the
real low-speed rate, 1.5 Mbit/s. Ethernet framing ran at 2 Mbit/s, one fifth of the real rate.

The board's RP2350 plays the USB host and the Ethernet peer with PIO and DMA, and records the pins.
It gives no verdict. [check.py](../../experiments/frame_board/check.py) decodes the recorded samples
on another computer, with the project's separate USB decoder and zlib's CRC-32.

| Run | Board | Suite | Result |
|---|---|---|---|
| r01 | fpga-3 | short USB | Failed. The bench began recording 55 µs early and could not restore the display. Restored by hand |
| r02 | fpga-3 | short USB | Passed, 25 of 25 |
| r03 | fpga-1 | full | 260 of 263. The bench fed long Ethernet frames too slowly (2 tests) and set a wrong idle level for UART (1) |
| r04 | fpga-4 | Ethernet, UART | 8 of 10. The same two Ethernet tests, bench still too slow |
| r05 | fpga-3 | Ethernet, UART | 9 of 10. The checker misread the released TX+ pin. The same log passes the corrected checker |
| **r06** | **fpga-4** | **full** | **Passed, 263 of 263** |
| **r07** | **fpga-1** | **full** | **Passed, 263 of 263** |

All runs used one image. Its slowest path allows 16.54 MHz and the boards ran it at 12 MHz. It uses
2,857 of 5,280 logic cells and 6 of 30 RAM blocks.

## What the two full runs show

- **Loading.** All 123 program words and 18 configuration bytes read back correctly. One byte was
  damaged on purpose (243 to 247), and the readback showed exactly that byte.
- **USB enumeration.** Bus reset, descriptor reads, NAK, STALL, a lost ACK with a retry, SET_ADDRESS
  and silence at the old address: 26 transactions at each of three host rates, all correct.
- **USB damage.** 121 of 131 transactions had to stay unanswered and did. They cover every cell after
  SYNC of an IN token and of a data packet, wrong lengths, addresses and endpoints. The other 10 were
  good packets in between, and all were answered.
- **Ethernet.** 60-byte frames each way, 1,514 bytes both ways at once for 5.8 ms, then 60, 333 and
  60 bytes both ways with 96 bit times between frames. Peer rate ±100 ppm with ±67 ns edge jitter.
  All bytes and check sequences were right, and a frame with one wrong bit was marked bad.
- **Older programs.** The released UART receive and transmit programs worked at 27,650 baud, and a
  bad stop bit was reported.

| Reply gap in USB bit times (2 to 6.5 allowed) | Simulation | r06 | r07 |
|---|---|---|---|
| Host at 1.5 Mbit/s | 2.925 to 3.675 | 2.975 to 3.7 | 2.925 to 3.775 |
| Host 1.25% fast | 2.95 to 3.675 | 2.95 to 3.7 | 3.025 to 3.7 |
| Host 1.25% slow | 2.875 to 3.65 | 2.925 to 3.675 | 2.875 to 3.675 |
| Between damaged packets | 3.225 to 3.6 | 3.275 to 3.65 | 3.2 to 3.65 |

## Where the boards differ from the simulation, and one weak point

- Between frames the chip releases its transmit pins. On these boards TX+ then falls slowly and picks
  up short pulses from the receive line. A real board needs a pull resistor or a driver enable.
- After a host packet that stops without its end mark, the chip also misses the next packet and then
  recovers. Simulation does the same. A host's retries should cover it.

## Limits

- This is an FPGA, not silicon. FPGA RAM stands in for the chip's SRAM.
- There were no USB or Ethernet drivers, transformers or cables. The pins were joined at logic level.
- The FPGA clock came from the RP2350, so both sides shared one oscillator. Rate errors were made by
  changing the peer's bit lengths. Two free-running oscillators were not tested.
- The chip ran at 12 MHz, so USB had 8 clocks per bit instead of 40, with
  [adjusted waits](../../experiments/frame_board/firmware.py). The generator reproduces the 40-clock
  program word for word, but that program itself did not run here. Ethernet kept its 6 clocks per bit.
- [A wrapper](../../experiments/frame_board/bench_top.v) moves four pins and buffers the load bytes,
  because the board ties some pins together.
- It is not a USB or Ethernet compliance test.

## Reproduce

Yosys, nextpnr and Verilator must be on the path, and Python needs `websockets` 15.

    python3 -m experiments.frame_board.build
    python3 -m experiments.frame_board.sim --suite full --out build/frame_board/sim-full
    python3 -m experiments.frame_board.tamper build/frame_board/sim-full/terminal.log.gz
    python3 -m experiments.frame_board.run --board fpga-4 --suite full --out build/frame_board/run
    python3 -m experiments.frame_board.check --suite full evidence/E0133-frame-board/r07-fpga-1-full.log.gz

`tamper` changes 13 things in a passing log, and the checker catches all 13. Each JSON file keeps the
verdict of its day. Today's checker cannot read the Ethernet part of the older r03 and r04 logs.
