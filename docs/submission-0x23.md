# Form answers for the USB and Ethernet version (0x23)

**Not in use.** The entry stays the 0x22 chip in [the submission packet](submission.md)
until the owner decides to switch. The build below is a staged copy: the run
puts the candidate over `src/` and `info.yaml` first. A switch needs a commit that
holds the candidate there, with its own passing build. This page holds only the answers that would
change. The others stay as they are. Each answer fits its 100-word limit.

## What does your chip do, and what makes it unique?

> A small programmable timing engine with one configurable serial unit beside it. Programs set pins, count clock edges, wait for inputs, repeat blocks and shift bits. The serial unit does what software is too slow for: NRZI or Manchester coding, clock recovery, bit stuffing and CRC. It knows no protocol. A 123-word program makes it a low-speed USB device; a 22-word program sends and receives 10 Mbit/s Ethernet frames at the same time. Existing programs, such as UART, SPI and I2C, keep their exact timing. Up to 255 32-bit instructions sit in one SRAM macro and load through public pins.

## Which protocols have you demonstrated?

> In simulation: low-speed USB device (endpoint 0, full set-up with retries), 10 Mbit/s Ethernet frames in both directions, UART, SPI host and target, I2C controller, 1-Wire, WS2812B, JTAG, PS/2 receive, Manchester, I2S and DMX512. The earlier version of the engine also ran UART, SPI target, I2C and 1-Wire on iCE40 boards at 12.5 MHz; this version has not run on a board. A host controller loads programs and supplies USB descriptors or Ethernet data. To see USB or Ethernet run, use `python test/test_frame_unit.py`. Register map and instructions: docs/specs/frame-unit.md.

## Which 2-3 capabilities are you most proud of?

> 1. One generic serial unit serves both USB and Ethernet; only the program and 18 configuration bytes differ (docs/specs/frame-unit.md).
> 2. The Ethernet receiver works with ±15 ns of jitter on every edge; 10BASE-T asks for ±13.5 ns. It samples on both clock edges, so 60 MHz is enough (experiments/frame_unit/README.md).
> 3. Old programs still run unchanged. The v1 instructions are proved equivalent to the earlier engine, and 20 programs match its model on every clock.
>
> Simulation and proof only. Untested: silicon, and real USB or Ethernet equipment.

## How did you verify your design?

> Simulated USB hosts and Ethernet partners judge only the public pins, with damaged packets, lost replies, clock error and jitter. Two simulators must agree on every recorded clock, and the built gate-level netlist must give the same pins. Five formal proofs cover the old instructions, the program store and the queue rules. The tests were tested too: 57 hardware faults were injected; the first run found 51, and new tests catch the other six. Two independent AI reviews found about 30 weaknesses, now fixed or documented. To rerun: `python test/test_frame_unit.py`; the gds-frame workflow repeats everything.

## Any timing constraints we should know about?

> The chip needs a 60 MHz clock for USB and Ethernet. Worst slack at 60 MHz is +2.424 ns setup at the slow corner and +0.071 ns hold at the fast corner. Placement and routing aim at 15 ns.

## Did you change anything in the flow that we or Tiny Tapeout should know about?

The answer for 0x22 stays, with two changes: there is now a custom SDC file, and one more step.

> - relief.tcl, loaded by librelane_plugin_zz_relief.py, is a sixth added step. It puts buffers on the SRAM pins and on long wires, then routes again.
> - src/signoff.sdc sets the final timing check to 60 MHz (16.666 ns), while placement and routing aim at 15 ns.
> - The first antenna repair uses metal jumpers only.

## Link to the passing GitHub Actions run

> https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51836779007
