<!-- Written to docs/info.md by experiments/frame_unit/official.py. Edit it in experiments/frame_unit/info.md. -->
## How it works

A reloadable engine turns short programs into protocols. It runs up to one 32-bit instruction per clock from a 255-word program store in one IHP SRAM macro (`RM_IHPSG13_1P_256x32_c2_bm_bist`). The nine instruction families of the earlier 0x22 chip keep their encoding and exact timing, counted in clock cycles, so its programs run unchanged: UART, SPI, I2C, 1-Wire, WS2812B, JTAG, PS/2, Manchester, I2S and DMX512-A. They were written for 50 MHz. At another clock their rates scale with it, so run them at 50 MHz or adjust their constants.

This version (interface ID **0x23**) adds one configurable serial unit beside the engine. The unit does line coding (NRZI or Manchester), clock recovery, bit stuffing and two CRCs in hardware, with a 16-byte queue in each direction. Three new instructions let a program wait for an event, compare a received byte, and send or accept a frame. The unit moves bits; the program decides what a frame means. Two programs use it:

- **Low-speed USB 1.1 device**, endpoint 0, 1.5 Mbit/s: tokens, address, data toggles, retries, NAK, STALL and bus reset.
- **10 Mbit/s Ethernet frames**, both directions at once: preamble, Manchester code, 32-bit frame check, gaps and link pulses.

The clock is 60 MHz: 40 clocks per USB bit and 6 per Ethernet bit.

Reset is synchronous and active-low. It has priority over `ena`, releases the bidirectional pins and makes the loaded program invalid.

## How to test

**Reset the chip yourself after selecting it.** Reset needs a clock edge. The demo board's MicroPython software pulses reset while the clock is stopped, and its Commander app gives no reset on selection. Without a clocked reset the chip can drive the shared pins (`uio[7:0]`) in an unknown state.

- Keep external hardware off `uio[7:0]` until the chip has been reset.
- Set `ui_in=0xE7` before selecting the chip, so it releases `uio[7:0]` in any state. Hold `rst_n=0` for at least one rising clock edge.
- In the Commander app, press **Reset (R)** on the Interact tab after selecting the project.

The identity in step 1 is a constant, so reading it does not show that the chip was reset.

1. Hold `ui_in=0x67`. `uo_out` reads `0x23`.
2. In load mode, write the program and the 18 configuration bytes, read them back, then commit the length.
3. Leave load mode. The program starts.
4. While it runs, `ui_in` carries live commands from a host controller: put a byte in the transmit queue, mark the end of a frame, read a received byte, set a flag.

The register map, instruction encodings and event list are in `docs/specs/frame-unit.md`. The programs and their simulated USB host and Ethernet partner are in `experiments/frame_unit`; run `python test/test_frame_unit.py`.

## External hardware

- **USB**: `uio[0]` is D+ and `uio[1]` is D−. Add series resistors and a 1.5 kΩ pull-up on D− to 3.3 V. These pins are ordinary digital pins, not certified USB drivers.
- **Ethernet**: `uio[0]` and `uio[1]` send, `uio[2]` receives. Add a line driver, a line receiver and an isolation transformer.
- **Host controller**: it holds the USB descriptors or the network software. For Ethernet it must move one byte every 800 ns in each direction.

## Limits

The design is simulated, partly formally proved and measured on the layout. It has run on two FPGA boards at 12 MHz: USB at its real rate, Ethernet framing at one fifth of its rate. It has not run on silicon. USB endpoints other than 0, suspend, host mode and full speed are not supported. Ethernet has no collision detection, back-off, address filter or auto-negotiation. The test partners were written for this project and are not a certified compliance suite.
