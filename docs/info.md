<!-- Edit experiments/two_channel/info.md, then run python -m experiments.two_channel.flow.official, which writes docs/info.md. -->
## How it works

The chip runs **two protocols at the same time**. It has two equal channels, A and B. Each channel is a small programmable machine with its own program memory (255 instructions in one IHP SRAM macro, `RM_IHPSG13_1P_256x32_c2_bm_bist`), one instruction per clock, a serial unit in hardware, and a queue of 64 bytes in each direction. Channel A sees `uio[0]` to `uio[7]` as its pins 0 to 7. Channel B sees them turned by four, so its pin 0 is `uio[4]`. One program image runs on either channel.

The serial unit does line coding (NRZI, Manchester or CAN), clock recovery, bit stuffing, two CRCs and CAN arbitration. The program decides what a frame means. Programs can also use the queues without the serial unit, move bytes between the channels, put a whole byte on the pins in one clock, choose a branch at an exact clock, and read a shared 24-bit clock counter for time stamps.

A host controller can load a new program into one channel while the other one keeps running. All programs of the earlier 0x22 chip run unchanged.

These protocols have programs and tests in `experiments/two_channel`:

- **USB 1.1 low speed**: device, keyboard, and host port.
- **10 Mbit/s Ethernet frames**, both directions at once.
- **CAN 2.0 A and B** from 125 kbit/s to 1 Mbit/s, with arbitration, acknowledgement and error flags.
- **SWD and JTAG** debug probes, up to 15 MHz.
- **UART** to 15 Mbaud, **SPI** controller and target, **I2C** controller and target to 1 MHz, all as streams.
- **PS/2** from the computer's and the keyboard's side, **I2S** audio out and in, and a **1-Wire** master.
- **Quad SPI flash**, HD44780 and 8-bit display buses, WS2812 LEDs, infrared remote control, and an edge recorder.

The clock is 60 MHz. Reset is active-low and has priority over `ena`. It releases the bidirectional pins at once, also while the clock stands still, and makes both programs invalid. The chip leaves reset at the second rising clock edge after `rst_n` went high.

## How to test

1. Select the project, pulse `rst_n` low and give the chip two clocks. A pulse without a clock is enough. Then set `ui_in=0x67`: `uo_out` reads `0x24`. Leave the board's input switches off: with `ui_in[7]` high and `ui_in[6]` low the chip drives `uio`, because a host reads the memory that way.
2. Stop the clock and step it yourself, once for each access. `enable()` leaves it running at 60 MHz, and in load mode a configuration write shifts on every clock. In load mode the bytes travel over `uio`. The chip drives these pins while you read, so let go of them before each read. Choose a channel with selector 14, write the program and the 19 configuration bytes and read them back, write TX0 and TX1, then commit the length. Do the same for the other channel.
3. Let go of `uio`, hold `ui_in=0xE7` for three clocks, set `ui_in=0x67` and start the clock. Both programs start in the same clock.
4. While they run, `ui_in` carries live commands from a host controller: choose a channel, put a byte in its transmit queue, mark the end of a frame, read a received byte, set a flag, or load a new program. That needs no control of the clock and no `uio` pins.

This listing does steps 1 to 3 on the demo board, with a small program for each channel. At the board's MicroPython prompt press Ctrl+E, paste it, then press Ctrl+D. Afterwards `uio[0]` carries 500 Hz from channel A and `uio[4]` carries 1 kHz from channel B.

```python
from ttboard.mode import RPMode
tt.shuttle.tt_um_khangelani_protocol_emulator.enable()
tt.mode = RPMode.ASIC_RP_CONTROL          # the board drives ui_in. After enable(), which can load saved settings
tt.clock_project_stop()                   # from here on, one clock for each access
tt.reset_project(True); tt.reset_project(False)
for _ in range(2): tt.clock_project_once()  # the chip leaves reset

def access(ui, byte=None):                # with a byte: write. Without: read
    tt.uio_oe_pico.value = 0
    tt.ui_in.value = ui
    if byte is not None:
        tt.uio_in.value = byte
        tt.uio_oe_pico.value = 255
    tt.clock_project_once()
    return int(tt.uio_out.value)

def load(channel, words, config, tx0=0, tx1=0):
    data = b"".join(w.to_bytes(4, "little") for w in words)
    access(0xEE, channel)
    for i, byte in enumerate(data):       # write the program in banks of 32 bytes
        if i % 32 == 0: access(0xE5, i // 32)
        access(0xC0 | i % 32, byte)
    for i, byte in enumerate(data):       # and read it back, two clocks for each byte
        if i % 32 == 0: access(0xE5, i // 32)
        access(0x80 | i % 32)
        assert access(0x80 | i % 32) == byte
    for byte in config: access(0xE8, byte)
    for byte in config:                   # reading it back needs a second turn
        assert access(0xA8) == byte
        access(0xE8, byte)
    access(0xE1, tx0); access(0xE4, tx1); access(0xE0, len(words))

plain = bytes.fromhex("14005500f00f00000000000000000000000002")
load(0, [0x00010101, 0x4000EA5E, 0x00010100, 0x4000EA5D, 0x88100000], plain)
load(1, [0x00010101, 0x4000752E, 0x00010100, 0x4000752D, 0x88100000], plain)
for _ in range(3): access(0xE7)
tt.ui_in.value = 0x67
print(hex(int(tt.uo_out.value)))          # 0x24
tt.clock_project_PWM(60_000_000)
```

The words and the configuration of a real program come from its module. For example, on a computer with this repository, `words, config, tx = experiments.two_channel.streams_uart.transmit(521)` gives them for a UART at 115,200 baud. Copy the printed values into the listing and load them with `load(0, words, config, **tx)`.

The register map, instruction encodings and event list are in `docs/specs/two-channel.md`. It lists what is new. The live commands 1 to 8, configuration bytes 0 to 17 and events 0 to 15 are in `docs/specs/frame-unit.md`, and the older instructions in `docs/isa.md`. A test with USB on one channel and Ethernet on the other is `python -m experiments.two_channel.both` (needs Verilator).

## External hardware

Channel A's pins are given. For channel B, add four.

- **USB**: `uio[0]` is D+ and `uio[1]` is D−. Put about 82 Ω in series with each line. In a circuit simulation of the pads this meets the low-speed edge times from 350 to 600 pF. A light cable gives less, down to 250 pF for a device and 200 pF for a host, and then the edges can be too fast. Nothing of this has been measured (`evidence/E0135-pad-drive`). A device needs a 1.5 kΩ pull-up on D− to 3.3 V, a host two 15 kΩ pull-downs. These pins are ordinary digital pins, not certified USB drivers.
- **Ethernet**: `uio[0]` and `uio[1]` send, `uio[2]` receives. Add a line driver, a line receiver and an isolation transformer. The chip lets go of both transmit pins between frames and link pulses, so give each one a pull-down of about 1 kΩ. The pins alone are too weak for a cable: in the same simulation one pin per wire reaches about 1.8 V (1.3 to 2.4 V over process, voltage and temperature), and 10BASE-T asks for at least 2.2 V.
- **CAN**: `uio[0]` is TXD and `uio[2]` is RXD of a 3.3 V transceiver.
- **Host controller**: it holds the USB descriptors or the network software. It needs eight pins to `ui_in` and eight from `uo_out`, and its clock need not match the chip's.

## Limits

Everything about 0x24 is simulated, formally checked or measured on the layout. It has not run on silicon. If both channels drive one pin, channel A wins. As a USB device, only endpoints 0 and 1 are supported. Full-speed USB is not supported. Ethernet has no collision detection, address filter or auto-negotiation. CAN rates below 118 kbit/s, 800 kbit/s and CAN FD are out of reach. Most test partners were written for this project; CAN, the USB keyboard, SWD, JTAG and the serial protocols were also checked against outside designs and decoders.
