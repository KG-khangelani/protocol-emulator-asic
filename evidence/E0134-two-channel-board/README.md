# E0134. The single-channel 0x24 build is ready for the FPGA boards, but has not run on one

26 December 2026 · [Bench](../../experiments/two_board/) · [Candidate](../../experiments/two_channel/README.md) · [Image](image.json) · [Simulation](simulation.json) · [Board checks](boards.json)

**No board run took place, because no public board was idle. This record holds simulation only.**
The FPGA image of the candidate with interface ID 0x24, built with one channel, passed 374 of 374
tests in simulation. No fault in the candidate's RTL or in its contract was found.

The bench is the one of [E0133](../E0133-frame-board/README.md) with new steps for the 0x24 chip.
A simulated RP2350 plays the hosts and records the pins, and gives no verdict. The checker decodes
the recorded samples afterwards.

| Run | What ran | Result |
|---|---|---|
| Verilog sources | full suite | Passed, 374 of 374 |
| Finished image file, turned back into logic by IceStorm | full suite | Passed, 374 of 374, the same log byte for byte |
| 8 faults put into the simulated chip | the suite for each fault | 8 of 8 caught |
| 28 changes to the passing log | checker | 28 of 28 caught |
| sigrok's UART and CAN decoders on the same samples | 15 recordings | 15 of 15 agree |
| fpga-1 to fpga-4 | nothing | Not run. See below |

The image uses 3,781 of 5,280 logic cells and 6 of 30 RAM blocks. Its slowest path allows 15.95 MHz
and the boards would run it at 12 MHz. A second build gave the same file.

## Why no board ran

The bench uses a board only if nobody is connected and its idle display is on. The status page was
read 39 times between 12:01 and 13:12 UTC, and 61 times between 13:42 and 15:33 UTC, after the
final image was built. No check found an idle board. Some had visitors connected. The others still held
designs that visitors had left running. The site keeps such a design until somebody replaces it. The
bench does not replace other people's designs, so nothing was sent to any board.

## What the suite covers

- **All 263 tests of the 0x23 suite.** USB, Ethernet framing and the older UART programs. One
  expectation changed. After a USB packet that stops without its end mark, the 0x24 chip answers the
  next packet, and the 0x23 chip missed it. The
  [specification](../../docs/specs/two-channel.md) asks for the new behaviour.
- **Start-up (10 tests).** A program drives the three pins and the clock stops, once low and once high.
  A reset pulse then releases the pins without a clock edge. The chip leaves reset at the second rising
  edge, not earlier, and the first access after that works. A UART program loaded by live commands runs
  next.
- **Live loading (28).** Command 13 stops a program and releases its pins. The marked bytes load the
  next one, everything is read back, and command 14 starts it. One damaged byte showed up as exactly
  that byte. The USB device loaded this way then answered a host at 1.5 Mbit/s.
- **Queues without the serial unit (16).** 300 bytes with end marks went through both queues. UART ran
  at 1 Mbaud with 200 characters in a row and a sender 2% off, and at 115 kbaud with parity. Wrong
  parity, a wrong stop bit, a break and a short spike were reported or ignored as they should be.
- **CAN node (57).** 250 kbit/s, and 125 kbit/s after live loading, against software nodes up to
  0.4% off in rate. The chip received and sent both frame formats and acknowledged in the right bit.
  It won one arbitration and lost three, then sent the frame again. It repeated a frame that nobody
  acknowledged and one that was damaged on the bus. One 1-byte frame came 42 times, each time with
  another bit wrong, from the first after the start bit to the last of the check sequence. The chip
  refused each one with an error flag at the right time, and then took the repeat.

| Measured in simulation | |
|---|---|
| USB reply gap, all host rates and after live loading (2 to 6.5 bit times allowed) | 2.875 to 3.875 |
| Chip's CAN edges against a software node in its place (a quarter bit allowed) | 0.18 bit early to 0.02 late |
| Queue test, one byte in and one byte out. The simulated controller's polling loop sets this, not the chip | 29 chip clocks per byte |

## What failed on the way

All of these were faults of the bench, found in simulation.

- The simulated USB host drove the line again after a packet whose last word was filled with three
  zero bytes. The 0x23 suite sent one such packet, a SETUP whose data was cut off. It changed no
  result there, because nobody had to answer.
- Four expectations were wrong: two register values, the length of a break and the bit chosen for a
  damaged frame.
- sigrok does not read error flags, and it misreads remote frames that name a length. So it checked 8
  of the 54 CAN recordings. The 44 with a bus error, which include all 42 damaged-bit tests, and two with
  such remote frames are judged only by the project's own decoder.

## Limits

- **Nothing here ran on hardware.** The new controller code compiles for the RP2350. Its step
  runner also ran once in MicroPython with every pin function replaced by a stub, which shows only that
  the code runs. Neither check is kept in the repository. Its PIO program for the CAN bus and its pull
  resistor checks have never touched a real pin.
- The simulation of the image has no delays. Timing rests on the report of the place and route tool.
- Only the build with one channel fits this bench. Two channels at once are not covered.
- The chip runs at 12 MHz here, so USB has 8 clocks per bit instead of 40, as in E0133.
- CAN bus-off, overload frames and errors after the check sequence are not covered.
- The CAN nodes, the USB host and the Ethernet peer were written in this project.
- It is not a compliance test.

## Reproduce

Yosys, nextpnr, IceStorm and Verilator must be on the path. `run` needs `websockets` 15, and
`outside` needs sigrok's decoders.

    python3 -m experiments.two_board build
    python3 -m experiments.two_board sim --suite full --out build/two_board/sim-full
    python3 -m experiments.two_board routed --suite full --out build/two_board/routed-full
    python3 -m experiments.two_board tamper build/two_board/sim-full/terminal.log.gz
    python3 -m experiments.two_board faults
    python3 -m experiments.two_board outside build/two_board/sim-full/terminal.log.gz
    python3 -m experiments.two_board check --suite full evidence/E0134-two-channel-board/simulation.log.gz

The step still to do, when a board is idle. `run` refuses any other board.

    python3 -m experiments.two_board run --board fpga-4 --suite new --out build/two_board/new-1
    python3 -m experiments.two_board run --board fpga-4 --suite full --out build/two_board/full-1
