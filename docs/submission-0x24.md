# Form answers for the two-channel version (0x24)

**Not in use.** This version becomes the entry only if the owner chooses it. The other two have
their own answers: [0x22](submission.md) and [0x23](submission-0x23.md).
The build below is a staged copy: the run puts the candidate over `src/` and `info.yaml`
first. A switch needs a commit that holds the candidate there, with its own passing build.
This page holds the answers that describe the chip. Three more in the packet must change with a
switch: the commit to judge; the AI-tools answer, because 0x24 has not run on an FPGA board and its netlist is
compared by replayed pin traffic, not by an equivalence proof; and the reading links, which must
name `docs/specs/two-channel.md` and `docs/specs/frame-unit.md`. Answers with a 100-word limit fit it.

## What does your chip do, and what makes it unique?

> Two protocols at the same time. Two equal channels each hold a 255-instruction program in one SRAM macro, a timing engine that runs one instruction per clock, a serial unit and two 64-byte queues. The serial unit does what software is too slow for: NRZI, Manchester or CAN bit rules, clock recovery, stuffing, CRC and arbitration. The program decides what a frame means. So one chip can be a USB device and an Ethernet port, or watch a CAN bus and repeat its frames over a UART. A host can load one channel while the other one keeps running.

## Which protocols have you demonstrated?

> In simulation: low-speed USB as device, keyboard and host port; 10 Mbit/s Ethernet frames both ways at once; CAN 2.0 A and B at 1 Mbit/s; SWD, JTAG, PS/2 from both sides, UART, SPI and I2C as controller and target, 1-Wire, I2S out and in, WS2812, quad SPI flash, two display buses, infrared, and an edge recorder. Any two run together unless they need the same pins. To see USB beside Ethernet: `python -m experiments.two_channel.both` (needs Verilator). One channel also passes as a finished iCE40 image, in simulation. Register map and instructions: docs/specs/two-channel.md with docs/specs/frame-unit.md and docs/isa.md. Programs: experiments/two_channel/README.md.

## Which 2-3 capabilities are you most proud of?

> 1. USB on one channel and full-duplex Ethernet on the other, in one chip, with no effect on each other: a proof covers every live host action and every program that does not use the links between the channels (experiments/two_channel/prove.py).
> 2. The CAN node passes every arbitration case against the OpenCores controller. With one bug of that controller repaired, error flags match too, and noise lets no wrong frame through (test/test_two_channel_can_core.py).
> 3. All programs of our first chip still give the same pins on every clock, on both channels.
>
> Untested: silicon, and real USB or Ethernet equipment.

## How did you verify your design?

> 505 tests judge only the public pins. Partners are written from the standards; CAN, SWD, JTAG and the serial protocols are also judged by outside code: OpenCores designs, Arm's CMSIS-DAP and sigrok's decoders. 15 induction proofs cover the old instructions, the queues, the CAN bit rules and the separation of the channels. The checks were checked: 310 planted hardware faults are all found. A second simulator and the gate-level netlist give the same pins. Three rounds of AI attacks found real faults, 21 in the last one, all fixed or documented. The check-two and gds-two workflows repeat everything.

## Any timing constraints we should know about?

> The chip needs a 60 MHz clock for USB, Ethernet and CAN at 1 Mbit/s. Worst slack at 60 MHz is +0.837 ns setup at the slow corner and +0.064 ns hold at the fast corner. The slowest paths are the read-back of a loaded program to the output pins. Placement and routing aim at 15 ns.

## Did you change anything in the flow that we or Tiny Tapeout should know about?

> Yes. The programs sit in two IHP SRAM macros (RM_IHPSG13_1P_256x32_c2_bm_bist), so the flow changes:
> - librelane_plugin_two_channel adds seven steps to LibreLane's Classic flow. All original steps stay. The additions connect and check the SRAM power pins, put buffers on SRAM pins, weak gates and long wires, and export only the full-height power stripes.
> - pdn.tcl replaces the default power-grid script.
> - src/signoff.sdc sets the final timing check to 60 MHz. Placement and routing aim at 15 ns.
> - The first antenna repair uses metal jumpers only. The router keeps 15% of the tracks in reserve, and the placement density is 55%.
> - sram_magicrc.tcl aligns two Magic contact rules with the KLayout rules that precheck uses.
> - The build uses fixed versions, listed in .github/workflows/gds-two.yaml.

## Link to the passing GitHub Actions run

> https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51955533834
