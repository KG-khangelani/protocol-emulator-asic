# Frame unit: line coding, clock recovery and CRC in hardware

25 December 2026, interface `0x23`. The entry, interface `0x24`, holds two channels with this
unit, and [its own page](two-channel.md) lists what differs there. The earlier
chip is the [0x22 profile](g2-production-profile.md). Hypothesis under test: one
configurable serial unit beside the v1 engine gives a low-speed USB
device and full-duplex 10 Mbit/s Ethernet frames, while every v1
program keeps its exact timing. The Verilog is derived from the 0x22 chip by
[`rtl.py`](../../experiments/frame_unit/rtl.py). Results are in the
[experiment README](../../experiments/frame_unit/README.md).

The unit moves bits. Firmware decides what a frame means: packet types,
addresses, replies, retries and gaps are all program words. The clock is
60 MHz, which is 40 clocks per low-speed USB bit and 6 per Ethernet bit.

## Interface 0x23

The program store is the [dense A1 store](dense-store.md): 255 words in
the same single SRAM. All nine v1 instruction families keep their encoding
and timing. Selectors 0…7 keep their meaning, and selector 7 reads 0x23.
A host must compare the ID before writing.

| Selector | Read | Write in load mode |
|---|---|---|
| 8 | Top configuration byte | Shift one byte in. 18 writes fill the chain |
| 9 | Loader error in bit 7 | Ignored |
| 10 | {RX count[4:0], RX front is last, RX front ends a bad frame, TX underrun} | Ignored |
| 11 | {TX count[4:0], zero, stall flag, host flag} | Ignored |
| 12, 13 | Events 7…0, events 15…8 | Ignored |
| 16…31 | Front byte of the receive queue | Ignored |

Selectors 8…31 are status reads in run mode. Reading the chain back means
writing each byte that was read, 18 times.

### Configuration, first byte written first

| Byte | Meaning |
|---|---|
| 0 | Clocks per half bit. Manchester receive supports 3…20 |
| 1 | Bit 0 Manchester, else NRZI. 1 bit stuffing after six ones. 2 receive on UIO2, else UIO0/1. 3 idle level. 4 leave the first byte out of the CRC; when sending, only a header byte is left out, so with this bit send the first byte as the header. 5 keep a sent frame until the program commits it. 6 make received bytes visible at once |
| 2, 3 | Preamble byte, sync byte |
| 4 | {CRC B width − 1, preamble count[2:0]} |
| 5 | CRC A width − 1 |
| 6…9, 10…13 | CRC A reflected polynomial, good residue |
| 14…15, 16…17 | CRC B reflected polynomial, good residue |

Both CRCs start at all ones, run least significant bit first and are sent
inverted. The unit drives UIO0 and UIO1 only while it sends.

### Live host commands

`ui_in` was ignored in run mode outside register reads. Now three codes
act while the program runs. Each carries a toggle, and a value counts once
it is equal on two successive samples, so an unsynchronized host is safe
if it holds each value for four clocks. All toggles restart at 0 in load
mode, so the first action of each kind after a load uses `t` = 1. A host
without the chip's clock must read a count until two reads agree.

| `ui_in` | Action |
|---|---|
| `001t nnnn` | Next nibble, low first. Two make a byte for the transmit queue |
| `010t cccc` | 1 the next byte ends a frame. 2 the next byte goes to TX1. 4 and 5 set and clear the host flag. 6 empty the transmit queue, and forget half a byte and marks 1 and 2. A frame being sent then ends without a CRC, unless its last byte was already taken: then it is complete and goes out whole. 7 and 8 set and clear the stall flag |
| `0111 tsss` | Read selector 16 + `sss`; a change of `t` also removes the front receive byte |

## Instructions

They use the encodings of opcode 4 that fault in v1 (`29` clear, `28:27`
not zero). Each takes one normal instruction slot.

| Bits 31:27 | Name | Fields |
|---|---|---|
| `10001` | WAIT_EVENT | `26:23` event, `22` level, `21` zero, `20` jump at once, `19:12` target, `11:0` limit. Go on when the event has the level. Jump to the target at the limit, or at once when the limit is zero |
| `10010` | MATCH | `26:25` received byte 0…2, or 3 for TX0. `24` compare with TX1, else `7:0`. `15:8` mask. `23:16` target on mismatch |
| `10011` | FRAME | `26` send, `25` with header `7:0`, `24` with a queued payload, `23:22` CRC: 1 A, 2 B. `21` keep, `20` drop received bytes; both do nothing when bytes are visible at once. `19` forget, `18` resend the sent frame. `17` acknowledge, `16` clear the host flag. `15:12` set and `11:8` clear f3…f0, both toggle |

A send while the unit is sending is ignored.

| Event | True when | Event | True when |
|---|---|---|---|
| 0 | A frame has ended | 7 | 8 or more bytes wait to be sent |
| 1 | A frame is arriving | 8 | No received byte is visible |
| 2, 3 | CRC A, CRC B was good after the last whole byte. A is false if received bytes were lost | 9 | The host flag is set |
| 4 | Framing or stuffing error | 10 | The transmit queue ran dry or was emptied during the last send. Stays until the next send |
| 5 | The unit is sending | 11 | The stall flag is set |
| 6 | A complete frame is queued and not yet sent | 12…15 | f0…f3 |

## Receiver

NRZI samples each bit half a bit after the last edge. Manchester keeps a
phase estimate in 1/64 clocks and corrects it at every mid-bit edge: an
eighth of the error between frames and a 32nd inside one. That smooths
edge jitter. The two receive pins are also sampled on the falling clock
edge, so an edge is timed to half a clock.

Hubs may stretch the last USB bit, and repeaters may add bits after an
Ethernet frame. So CRC results are kept from the last whole byte, one extra
one-level NRZI bit is accepted, and Manchester accepts up to seven.

The receive queue keeps its sixteenth place for the end of a frame. After an
overflow the rest of that frame is dropped, but its last byte is stored
with both the end and the bad mark, so two frames never join.

## What must hold

1. All v1 programs give the same pins on every clock as the v1 model.
2. A damaged USB token gets no reply. Damaged data never reaches the host.
3. A lost acknowledgement repeats the same packet and duplicates nothing.
4. Replies start 2…6.5 bit times after a packet ends.
5. A 1,514-byte frame goes out while another comes in, at ±100 ppm.

## Outside this unit

- **Electrical**: Tiny Tapeout pins are not USB or Ethernet drivers. USB
  needs series resistors and the 1.5 kΩ pull-up on D−. Ethernet needs a
  line driver, a receiver and a transformer.
- **Controller**: descriptors, IP and other high-level data come from the
  host controller. The chip holds 16 bytes each way, so an Ethernet
  controller must move a byte every 800 ns in each direction.
  While a USB packet waits to be read, IN and OUT get NAK. A new SETUP is
  taken only if at most 5 bytes wait, so read each packet within about
  100 µs, the time of one host retry. On reading the last byte of a SETUP
  (event 14 true), empty the transmit queue and clear both flags first.
  After a USB bus reset (event 15 true), empty the queue, clear both flags,
  read what is left and set TX1 to 0. USB allows 10 ms for this. Until then
  the chip still answers to its old address.
  After an Ethernet underrun, empty the queue and set the host flag once.
- **Not checked**: USB line faults that leave every bit and the CRC right, such
  as both lines high in a data cell, or a missing stuffed zero just before the
  end of a packet. A hub may add such a sixth one-bit (USB 2.0, 7.1.9), so
  only a seventh one is an error.
- **Not covered** by the 0x23 programs: USB endpoints other than 0, USB suspend, USB host mode, hubs, full-speed USB, collision detection,
  back-off, address filtering and auto-negotiation. In 0x24, the keyboard program adds endpoint 1 and the host
  program adds a USB host port ([programs](../../experiments/two_channel/README.md#programs)).
