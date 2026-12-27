# Two channels: two protocols at once in one chip

[Specification](../../docs/specs/two-channel.md) · [datasheet page](info.md). This is the
chip in `src/`, interface ID 0x24. Edit the sources here, then write the chip files with
`python -m experiments.two_channel.flow.official`.

The [one-channel version, 0x23](../frame_unit/README.md), uses 18.4% of the core and runs one program
at a time. This one fills more of the same 8×4 tiles with a second complete channel. Each
channel has its own 255-word program memory, engine, serial unit and two 64-byte queues. A
host can load one channel while the other one runs.

```sh
python test/test_two_channel.py                    # CAN, and USB beside Ethernet; needs Verilator
python -m experiments.two_channel.both             # USB on one channel, Ethernet on the other
python -m experiments.two_channel.prove --out build/proofs          # 15 proofs, about 2 minutes; needs SymbiYosys and bitwuzla
python -m experiments.two_channel.mutate --out build/faults         # planted faults, over an hour
python -m experiments.two_channel.replay can --out build/replay-can # second simulator; needs Icarus
```

`prove` and `replay` want a new folder each time. The other replay cases are `usb_ethernet`,
`usb_damage`, `v1`, `words`, `live` and `flash`.

## Programs

One channel holds one of these, and each runs on either channel. Any two that need at most four
pins each run together. The quad flash (6 pins) and the HD44780 display (7) leave room only for a
program that uses the free pins, and the 8-bit bus writer uses all eight. Sizes are in words of 255. Rates are for the 60 MHz clock, all measured in simulation.

| Program | Words | What it does | Judged by |
|---|---|---|---|
| USB device | 123 | Low speed, endpoint 0 | Own host model from 0x23 |
| USB keyboard | 141 | Endpoints 0 and 1, full set-up by a computer | nand2mario's usb_hid_host with both of its engines, own computer model, sigrok |
| USB host port | 154 | Keep-alive, tokens, toggles, retries | Own mouse model, sigrok, and the keyboard on the other channel |
| Ethernet frames | 22 | 10 Mbit/s, both directions at once | Own peer from 0x23 |
| CAN node | 99 | CAN 2.0 A and B from 125 kbit/s to 1 Mbit/s, arbitration, error flags, bus-off | OpenCores CAN controller, sigrok, own nodes |
| CAN monitor | 66 + 24 | CAN on one channel, every frame as raw bytes on a serial line on the other, with a break after each frame. No host. Turns silent if its bit rate is wrong | Own nodes and serial receiver |
| SWD host | 223 to 250 | To 15 MHz, retries, parity, nRESET | Arm's CMSIS-DAP code, sigrok, own target |
| JTAG host | 175 | To 15 MHz, scans of any length | OpenCores TAP to 10 MHz, sigrok, own TAPs. Arm's CMSIS-DAP code checks the own debug port model |
| UART | 16 out, 27 in, 19 both; with parity up to 26 and 40 | Out to 15 Mbaud, or to 20 Mbaud without break and parity. In to 15 Mbaud. Both in one program to 1 Mbaud. Only rates that 60 MHz makes within 2%, so not 7, 8, 9, 11 or 13 Mbaud | Own peer, sigrok for the transmitter |
| SPI controller | 86, fast one 48 | Four modes, 15 MHz, fast one 20 MHz | Own target, sigrok for the fast one |
| SPI target | 92 | To 10 MHz. CS has to fall 133 ns before the first clock edge | Own controller |
| I²C controller, target | 102; 121, 151 and 211 | 100 kHz, 400 kHz, 1 MHz, clock stretching | Own bus with timing checks, sigrok |
| PS/2 computer side | 157 | Keyboard or mouse port at 10 to 16.7 kHz, commands, repeats, seven kinds of error | Own keyboard from the published timing, sigrok |
| PS/2 keyboard side | 97 | The device: bytes, commands, a byte that the computer cut off goes out again | Own computer from the published timing, sigrok |
| I²S transmitter | 78 to 228 | 16 or 24 bits, 8 to 96 kHz, tested at 32, 44.1, 48 and 96. 11.025, 22.05 and 44.1 kHz are 32 ppm high, 88.2 kHz is 335 ppm low, the other usual rates are exact | Own checker with the timing limits of the standard, sigrok |
| I²S receiver | 59, 71 | 16 or 24 bits, to 192 kHz with 16 | Own source |
| 1-Wire master | 177 | Standard and overdrive speed, ROM search | Own devices from the data sheets, sigrok |
| WS2812 LEDs | 29 | Any number of LEDs | Own decoder |
| Quad SPI flash | 66 | Writes 10 MB/s from the queue and about 6 MB/s for a whole page, long reads about 4 MB/s | Own flash model, sigrok |
| HD44780 display | 43 | 4-bit bus with busy check | Own display model |
| 8-bit bus writer | 21 | Command and data writes | Own panel model |
| Edge recorder | 24 | 8.5 million edges per second, shortest pulse 67 ns | Own edge source |
| Infrared transmitter | 47 | 38 kHz carrier, any pulse lengths | Own receiver, sigrok |

*Own* models are written from the standards and share no code with the programs, but the
same project wrote them. Arm's code, the OpenCores designs, usb_hid_host and sigrok's decoders are
third-party. They are downloaded by hash and not copied here. The OpenCores CAN controller runs
unchanged in the tests without damage. For the tests with a damaged bus one line of it is repaired
([`can_core.py`](can_core.py)): after a broken frame it mixes up the next data bytes, also without our chip.

All programs of the earlier 0x22 chip give the same pins on every clock as before. All
0x23 tests pass on both channels. Four of them needed a new expectation, because they name
a queue limit or a pin that no channel drives.

## Checks

- **Tests**: 514 tests in sixteen files. Some of them compare all pins on every clock with a
  model written from the specification, on random programs and random hosts. That model covers
  everything but the serial unit, which stays silent there. 148 of the tests are the 37 tests of 0x23, run
  on both channels with queues of 16 and of 64 bytes.
- **Proofs**: 15 proofs by induction, for inputs of any length. Among them: as long as
  the programs do not use the byte and flag links between the channels, no program and no live
  host action on one channel changes a register of the other one or a pin that it drives alone; a received frame is
  never split, joined or lost in silence; a reset pulse without a clock is enough. `prove.py`
  lists what each one assumes.
- **Planted faults**: 310 deliberate faults, one at a time, and [the last full run](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51958035317) finds
  all of them. The run before it missed eight. Seven now have a test, and the eighth could not change a pin,
  so it left the list. A fault counts as found
  only if a proof gives a counterexample from reset or a test fails.
- **Second simulator**: seven recorded cases, 1,061,144 clocks, give the same pins in Icarus with
  the vendor's SRAM model. Every register starts unknown there.

Proofs use queues of 4 to 16 places in place of 64. Clock recovery with a drifting peer,
line timing and what the programs do are covered by simulation only.

## Faults found on the way

Three rounds of attacks, a look at start-up and a check of the programs against their standards tried to break the design. Each fault of the hardware or of a program has its own test now.

| Round | Found |
|---|---|
| First draft, against the OpenCores CAN controller and a first attack | CAN followed clock edges that the standard forbids and treated a wrong sent bit too late. A full transmit queue could join two frames, and a byte from the program could split an arriving one. A cut-off USB packet hid the next one. One bad loader write needed a chip reset. The CAN program did not watch every bit of the end of a frame |
| Second attack | A *keep* during an arriving frame could split it. A short disturbance after a CAN frame could hide the next frame. A pulse inside a CAN start bit moved the sample point. A lost arbitration could count as a failed send. Frames lost to a full queue were not reported |
| Start-up check | With a synchronous reset, a pulse without a clock left the chip in an unknown state that could drive the pins. This is true of 0x22 and 0x23 too. This chip has a reset that needs no clock. In 300 random starts with the pin order of Tiny Tapeout's own [board software](../startup_order/README.md), it never drove a pin before a program ran |
| Third attack | 21, most of them small. In the hardware: a program's byte could make an unfinished or undecided frame visible, *forget* during a send could lose the frame, a frame that the chip's own send covered could read as good, a frame that found no place in a full queue left no trace, and four older faults of 0x23 in rare settings. In the CAN program: a pulse in the last bits could make a frame come twice, a node that started between two frames destroyed the next one, and frames for others could cost a wanted one. A CAN monitor with a wrong bit rate blocked the bus. The USB host program could give two results for two answers in a row, or take an empty answer for the one before. The rest were missing rules for the host, now in the [specification](../../docs/specs/two-channel.md) |
| Review of the pull request, then every program and its host class against its standard | None in the hardware. Our own partner models had been more patient than the standards allow. USB host: it gave devices too little time after plugging in, a reset, SET_ADDRESS and NAK, sent again while a damaged packet was still on its way, and took some cut or lengthened packets for good ones. A device that refused a request, or was unplugged, ended its host class. CAN: the host class did not count failed sends, so a bad node stayed on the bus, and it came back too early. SWD: a command of exactly 64 bytes never started. I²C target: a late host could send old bytes, and two edges were too early for slow buses. The rest are limits that nobody had written down, and sizes such as an empty frame that no class refused |

## Official build

[Run 52106984369](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/52106984369) of commit `f3eec70` on 27 December, with the pinned Tiny Tapeout flow. Its layout is the same
as that of the runs of 26 December from the same chip files, [51992275810](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51992275810) and [51955533834](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51955533834), apart from the time stamps in the file.
Placement and routing aim at 15 ns; the numbers are for the real 60 MHz clock (16.666 ns).

| Check | Result |
|---|---|
| Worst setup slack, slow corner | +0.837 ns |
| Worst hold slack, fast corner | +0.064 ns |
| Slew, capacitance, fanout | 0 violations in all three corners |
| Routing, Magic and KLayout DRC, LVS, antenna, power grid | 0 violations each |
| Area | 61.9% of the core, with two SRAM macros |
| Gate-level replay, zero delay | 7 cases, 1,061,144 clocks, 0 mismatches |
| Tiny Tapeout precheck, pinned and current versions | Passed |

The slowest paths are the read-back of the loaded program, from an SRAM to the output pins. An allowance of
3.33 ns for the outside world is part of that number. Two changes made the layout close: both memories
moved to the lower edge, and every weak gate that drives a long wire to an output pin got a buffer
beside it. The step in `relief.tcl` adds 2,239 buffers in all. GDS SHA-256 starts `5ae05782`.

## FPGA image

A build with one channel fits the iCE40 of the public Tiny Tapeout demo boards. The finished image passes 374
of 374 tests in simulation: USB, Ethernet framing, UART, live loading, the queues and the CAN node.
**It has not run on a board**, because no public board was idle. [E0134](../../evidence/E0134-two-channel-board/README.md)
has the record. The 0x23 chip, which shares the serial unit's older form, [ran on two boards](../../evidence/E0133-frame-board/README.md).

## Limits

- Not run on silicon.
- The pins are not USB or Ethernet drivers. In a [circuit simulation of the pads](../../evidence/E0135-pad-drive/README.md)
  82 Ω in series meets the low-speed USB limits from 350 to 600 pF, but not with a light cable. Ethernet needs
  an outside line driver, and a pull-down on each transmit pin, because the chip lets go of them between frames.
- Program size and one instruction per clock still bound what fits. CAN needs 118 kbit/s or
  more and a rate that divides 30 MHz, so 800 kbit/s does not work. CAN FD does not fit, USB is low speed only, and Ethernet has no collision detection.
- If both programs drive one pin, channel A wins.
- The I²C target sees a START inside a byte only in the first bit. After any other it can disturb transfers
  to other devices until the clock has rested for 1.1 ms. This matters on a bus with several controllers. Fast mode also
  asks for a filter against pulses up to 50 ns, which has to be outside the chip.
- JTAG rests with TCK high. The standard promises that a device keeps its state only while TCK is low.
- The I²S receiver needs data that changes at the falling clock edge, as nearly all sources do it.
- The 123-word USB device from 0x23 takes an acknowledgement with a whole extra byte for a good one. It also
  answers after 3 bits, which the standard allows (2 to 6.5), but the smaller engine of usb_hid_host listens too
  late for that. The keyboard program has neither limit: it answers after 5 bits.
- usb_hid_host judges less than its name promises. It takes DATA0 and DATA1 alike, and while it polls for keys it
  treats STALL like NAK. Its small engine also ignores the answer to a SETUP and most descriptor fields. Only our
  own computer model in `usb_keyboard.py` checks the data toggles.
- A host sends a byte in two changes of `ui_in` and reads one with one change and one read of
  `uo_out`. Ethernet at full rate in both directions needs 3.75 million changes a second.
