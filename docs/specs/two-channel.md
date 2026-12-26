# Two channels: two programs at once, with queues, CAN and moves

26 December 2026. Prototype, not production. The submitted chip stays the
[0x22 profile](g2-production-profile.md), and the finished
[0x23 frame unit](frame-unit.md) stays as it is. Hypothesis under test: the
free area holds a second complete channel, 64-byte queues that every program
can use, and CAN bit rules, at the same clock and with every older program
unchanged. Sources are generated in `build/` by
[`rtl.py`](../../experiments/two_channel/rtl.py). Results are in the
[experiment README](../../experiments/two_channel/README.md).

A **channel** is one 255-word program store, one v1 timing engine, the data
registers TX0, TX1 and RX, and one frame unit with a transmit and a receive
queue of 64 bytes. The chip has two equal channels, A and B. Channel A sees
UIO0…7 as pins 0…7. Channel B sees them turned by four: its pin 0 is UIO4 and
its pin 4 is UIO0. So one program image runs on either channel. A channel
without a program drives nothing. If both drive a pin, A wins.

This page lists what differs from [0x23](frame-unit.md). Everything else on
that page holds for each channel.

## Host interface, ID 0x24

The host talks to one channel at a time. Load mode stops both channels, and
both start together when it ends.

| Selector | Read | Write in load mode |
|---|---|---|
| 7 | 0x24 | Ignored |
| 8 | Top configuration byte | Shift one byte in. **19** writes fill the chain |
| 10 | {RX count, RX front is last, RX front ends a bad frame, TX underrun}. A count of 31 means 31 or more | Ignored |
| 11 | {TX count, host flag 3, stall flag, host flag}. A count of 31 means 31 or more | Ignored |
| 12, 13 | Events 7…0, events 15…8 | Ignored |
| 14 | {B chosen, B has a program, B stopped, B has room, B has data, A stopped, A has room, A has data} | Bit 0 picks the channel: 0 is A |
| 15 | Exact TX count | Ignored |

*Room* means at most 32 bytes wait to be sent. All other selectors act on the
chosen channel. New live commands, `010t cccc`: 9 and 10 pick channel A and B
and forget half a byte and both marks; 11 and 12 set and clear host flag 3 of
the chosen channel. The choice survives load mode, and a reset picks A.

Configuration byte 18, written last: bit 0 selects CAN, bit 1 turns the serial
receiver off, so that the receive queue belongs to the program alone.

## Instructions

The three 0x23 families keep their encoding. WAIT_EVENT bits 21 and 20, which
were `00` and `01` (jump), now also select:

| Bits 21:20 | Meaning |
|---|---|
| `11` | WAIT_EVENT on events 16…31, with event number 16 + bits 26:23 |
| `10` | MOVE, one clock |

| MOVE bits | Meaning |
|---|---|
| 26, 25 | Take a byte into TX1, into TX0 |
| 9, 8 | Take from: `00` the transmit queue, `01` the receive queue, `1x` the last byte that was shifted in |
| 24 | Give a byte, if 26:25 are zero |
| 23:22 | Give: 0 the last byte shifted in, 1 bits 7:0, 2 the eight sampled pins, 3 TX0 |
| 11, 10 | Mark it as the last of a frame. Give it to the other channel's transmit queue, not to this receive queue |
| 19:12 | Jump here if the queue is empty or full. Then nothing moves |
| 7:4, 3:0, 8 | If 26:24 are zero: set f7…f4, clear f7…f4, clear the parity |

Two takes, or a take and a give, in one word fault. Unused bits must be zero.
A take from the transmit queue also fails while the unit is sending. A byte
that is given becomes visible at once, together with received bytes before it.
If the host uses the same end of a queue in the same clock, the host goes
first and the move jumps. A give to a channel without a program jumps.

BRANCH_AT is the [timed choice](timed-choice.md): WAIT_PIN with bits 25:24 both
set. After exactly 2(d+1) clocks it tests one pin and jumps to one of two words.

| Event | True when | Event | True when |
|---|---|---|---|
| 16 | CAN: seven one-level bits in a row | 21 | f7 of the other channel |
| 17 | The unit drives its pins now | 22 | The other channel's transmit queue can take a byte |
| 18 | A byte waits in the transmit queue | 23 | Host flag 3 |
| 19 | The last byte taken ended a frame | 24…27 | f4…f7 |
| 20 | The receive queue is half full | 28 | Odd parity of all bytes taken and given since it was cleared |

## CAN bit rules

Pins: UIO0 drives a transceiver's TXD, UIO2 (`split`) hears its RXD. Only UIO0
is driven, and only from the start bit to the last CRC bit. The program keeps
UIO0 high with a SET, and drives the acknowledge bit and error flags itself.

A bit has 2 × *half* clocks and is sampled at three quarters. A falling edge on
an idle bus restarts the bit clock. Inside a frame it corrects the clock by up
to a quarter bit. A sender ignores its own late edges. Bits go out high bit
first, with an inverse bit after five equal ones. CRC A must be 15 wide with
reflected polynomial `0x4CD1`; both CRCs start at zero.

A send waits until the bus was idle for eleven bits, or joins a start bit that
comes after ten. If the sent level is not on the bus at the sample point, the
unit lets go at once and reports an underrun; the receiver goes on, so a node
that loses arbitration receives the winner's frame.

Host and receiver see the same bytes, in both queues:

| Byte | Base frame | Extended frame |
|---|---|---|
| 0 | {00000, 0, ID10, ID9} | {00000, 0, ID28, ID27} |
| 1 | ID8…1 | ID26…19 |
| 2 | {ID0, RTR, 0, r0, DLC} | {ID18, SRR, 1, 0000, ID17} |
| 3, 4 | Data | ID16…9, ID8…1 |
| 5 | Data | {ID0, RTR, r1, r0, DLC} |

The receiver finds the end of a frame from its length field. A frame has ended
(event 0) just after the last CRC bit, or at a stuffing error (event 4).

## What must hold

1. All v1 programs give the same pins on every clock as the v1 model, on both
   channels, whatever the other channel does.
2. Every 0x23 USB and Ethernet test passes on both channels.
3. USB and Ethernet run at the same time in one chip.
4. A damaged CAN frame is never accepted. Every CAN frame arrives in the end.
5. No program and no host action can overflow a queue or join two frames.
