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
| 8 | Top configuration byte | Shift one byte in on every clock of the write. **19** writes fill the chain |
| 9 | {loader error, has a program, open for live loading, odd parity, f7…f4} | Ignored |
| 10 | {RX count, RX front is last, RX front is bad, TX underrun}. A count of 31 means 31 or more. *Bad* on a last byte: this frame is damaged. *Bad* on another byte, only when bytes are visible at once: at least one whole frame before this one found no place | Ignored |
| 11 | {TX count, host flag 3, stall flag, host flag}. A count of 31 means 31 or more | Ignored |
| 12, 13 | Events 7…0, events 15…8 | Ignored |
| 14 | {B chosen, B has a program, B stopped, B has room, B has data, A stopped, A has room, A has data} | Bit 0 picks the channel: 0 is A |
| 15 | {a pushed byte was lost, exact TX count} | Ignored |

*Room* means that the transmit queue holds at most 32 bytes. *Room* and the TX
counts include sent bytes that are kept until the program forgets them. *Stopped*
means halted, faulted or open for live loading. All other selectors act on the chosen channel. The
choice survives load mode, and a reset picks A.

**Reset** works without a clock. A low `rst_n` releases all pins at once, and the
chip stays in reset until the second rising clock edge after `rst_n` went high.
So a host may pulse `rst_n` while the clock stands still, and a design that Tiny
Tapeout has just selected starts in reset, because the multiplexer holds the
inputs of every other design low. Give two clocks before the first access.
After a reset all three toggles count as 0. So have `ui_in` at 0 or at a read
(0x60 to 0x77) before `rst_n` goes high, and keep it there for those two clocks.
(0x22 and 0x23 need a clock edge while `rst_n` is low. Without one they start in
an unknown state and may drive the pins.)

New live commands, `010t cccc`. Commands 9, 10 and 13 to 15 also work while no
channel has a program. The flag commands (4, 5, 7, 8, 11, 12) do nothing on a channel
that has no program or is open for loading, so set a flag after command 14 or 15.

| Command | Effect |
|---|---|
| 9, 10 | Pick channel A, B. Forget half a byte and both marks |
| 11, 12 | Set, clear host flag 3 of the chosen channel |
| 13 | Stop the chosen channel and open it for live loading. Forget half a byte and both marks |
| 14 | Start the chosen channel from its first word, if it is open. Otherwise nothing |
| 15 | Start every open channel, in the same clock |

**Load mode** needs a host that owns the clock: every clock is one access. Leave
it through three clocks of `0xE7`, a write to a read-only selector, so that the
chip lets go of the pins and the first samples are the outside levels. Both
channels then start together. TX0 and TX1 keep what a program left in them, so
write both at every load. Load mode drives all eight pins with loader bytes, so
load live, or reset a device on the pins afterwards, if the device could take
those bytes for commands. A rejected write sets the loader error, which blocks
the store of that channel until the next valid bank write. (In 0x23 only a
reset cleared it.)

**Live loading** needs no control of the clock and no data pins, and the other
channel keeps running. After command 13 the queues of the chosen channel are
empty, its pins are released, and pushed bytes go to the loader:

- A byte pushed with mark 2 says where the next bytes go. Its bits 5…0 are what
  `ui_in[5:0]` would be in load mode: 0x25 the bank, 0x00…0x1F a byte of that
  bank, 0x28 the configuration, 0x21 and 0x24 TX0 and TX1, 0x20 the length.
- After each program byte the place moves on by one, inside the 32-byte bank.
- The chip has one place, not one for each channel. Give it again after picking
  the other channel.
- Selector 0 reads the stored byte at the place, for a check.
- Selector 9 reads `0110 0000` after a length that the chip accepts. This proves
  only the last bank, because each valid bank write forgets an earlier error. So
  read selector 9 before each bank write, or read the program back.

Command 13 and then 14 restart the program that is already there. Command 13 also
clears f0 to f7, the parity, both queues and the three host flags. TX0, TX1 and the
last byte shifted in keep what the program left. If the program needs their first
values, write TX0 and TX1 again before command 14. The USB device, for one, keeps its
address in TX1. A channel without a program drops pushed bytes and does not report
them.

**Rules for the host.**

- All pins of one value must change within one clock (16.7 ns), and every value
  must stay for four clocks. Read the effect of a push, a pop or a command five
  clocks after the last pin of the value has changed.
- A read of any selector from 16 to 31 is a pop if its bit 3 differs from that of the
  last pop. So look at the front byte with bit 3 as it was: selectors 16 to 23 after a
  reset, a load or a pop at 16 to 23, and 24 to 31 after a pop at 24 to 31.
- Queue a frame only while the exact count leaves room for it. A byte without a
  place is lost, and the frame goes out without it and with a good CRC. Selector
  15 says so until command 6.
- Do not push into a queue that the other channel's program also feeds, for
  bytes of the two would mix.
- **Command 6** empties the transmit queue, clears the lost bit of selector 15, and
  forgets half a byte and both marks. It cuts a running send, unless the last byte of
  that frame was already taken. Then the frame goes out whole. The underrun bit of
  selector 10 says which of the two happened. The program does not notice the command: in the
  middle of a job it takes later bytes for the rest of that job. To start over, use
  commands 13 and 14.
- If the program only sends frames, then after command 6 wait 20 clocks, and then until
  event 5 is false, before pushing again. The program may just have decided to send, and a
  send that starts on an empty queue takes bytes that arrive before its header is out.
- **A channel that is fed by the other one**: stop the writer before you empty or
  restart either of them, or a sent frame could lack its start or join the next
  one, with a good CRC. To restart the writer or empty the queue: 13 on the
  writer, 6 on the reader, wait 20 clocks and then until event 5 of the reader is false,
  14 on the writer. To restart the reader, or if it can take longer than 20 clocks from
  its look at the queue to its send: 13 on both, then 15.
- **A host that lost track** of the toggles sends 0x49, 0x59, 0x20, 0x49, 0x30,
  0x59, 0x70, each for four clocks. Then channel A is chosen, no half byte and no
  mark is pending, the command and nibble toggles are 1 and the pop toggle is 0.
  The last value may have removed one received byte, so throw away the frame it
  may belong to.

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
| 9, 8 | Take from: `00` the transmit queue, `01` the receive queue, `10` the last byte that was shifted in |
| 11 | Take: wait on this word until there is a byte, and never jump |
| 24 | Give a byte |
| 9, 23:22 | Give: 0 the last byte shifted in, 1 bits 7:0, 2 the eight sampled pins, 3 TX0, 4 to 6 the low, middle and high byte of the clock counter, 7 TX1 |
| 11, 10 | Give: mark it as the last of a frame. Give it to the other channel's transmit queue, not to this receive queue |
| 8 | Give: wait on this word until there is room, and never jump |
| 19:12 | Jump here if the byte cannot move now. Then nothing moves |
| 7:4, 3:0, 8 | If 26:24 are zero: set f7…f4, clear f7…f4, clear the parity |

Two takes, a take and a give, or an unused bit that is set, fault. In a word
that waits, bits 19:12 are ignored. A wait has no time limit and shows state 0
(running). A jump clears the loop and an open shift, but a wait does not. A flag
word that sets and clears the same flag sets it.

A move can fail for more reasons than an empty or full queue, so a program that
must not lose a byte tries again. The host goes first: a take from the receive
queue fails if the host pops in the same clock, and a give to the other channel
if the host pushes there in the same clock. A take from the transmit queue fails
while the unit is sending. A give to the own receive queue fails in the clock in
which the unit stores a byte, while the first part of an arriving frame is
stored, and while a received frame waits for the program's *keep* or *drop*. So
in a program that keeps or drops frames, do not use the waiting form for a give
to the own queue: only this program can end the wait. A give to the other channel
fails while that channel has no program or is open for loading. The last place of
a transmit queue takes only a byte of the host that ends a frame, so a program
that waits for a whole frame must not be given one of more than 63 bytes by the
other channel.

A given byte becomes visible at once. It never shows, splits or joins a frame.
A program that takes received bytes itself sees where a frame ends (event 19) but
not the bad mark. It must look at event 4 and at the CRC events after the last byte.
If the configuration keeps sent frames, a taken byte also stays in the transmit
queue until the program forgets it, and a resend brings it back.

The **clock counter** has 24 bits, counts every clock since reset, and both
channels read the same one. Bytes given by words in a row are read one clock
apart if none of them had to wait, so a reader can take the carry between them
back exactly. A program that writes time stamps should test event 20 first.

Two v1 words have new forms, in bits that fault on 0x23:

- **SET** bits 25:24 take the pin values from TX0: `01` its low half for pins
  3…0, `10` its high half for pins 3…0, `11` the whole byte. With a half, bits
  7:4 of the word still give the values of pins 7…4. Mask and enables stay in
  the word.
- **SHIFT_BURST** bit 1 sends the register that bit 0 names. Without it a burst
  still sends TX0 and TX1 in turn. A named burst also moves that turn on, and a
  jump does not reset it.

BRANCH_AT is the [timed choice](timed-choice.md): WAIT_PIN with bits 25:24 both
set. After exactly 2(d+1) clocks it tests one pin and jumps to one of two words.

| Event | True when | Event | True when |
|---|---|---|---|
| 16 | Seven quiet bits in a row: high (CAN), without a change (NRZI) | 21 | f7 of the other channel |
| 17 | The unit drives its pins now | 22 | The other channel's transmit queue can take a byte |
| 18 | A byte waits in the transmit queue | 23 | Host flag 3 |
| 19 | The last byte taken ended a frame | 24…27 | f4…f7 |
| 20 | The receive queue is half full | 28 | Odd parity of all bytes taken and given since it was cleared |

Events 29 to 31 fault.

## Changes in the frame unit

- An NRZI frame with bit stuffing also ends, as a bad frame, after sixteen bits
  without a change. In 0x23 a packet that lost its end also swallowed the next.
- *Keep* takes only frames that have ended. In 0x23 a keep inside an arriving
  frame showed its first part, and the next frame could join that part.
- *Drop* inside an arriving frame makes the rest of that frame bad, once its first byte
  is complete. Before that the frame can still arrive whole and good. To refuse a
  frame, drop it after event 0.
- *Forget* and *resend* do nothing while a send is armed or running.
- Event 7 counts only bytes that still wait, not sent ones that are kept.
- A frame that the unit's own send covers in part, on the same pins, is bad. In
  0x23 it could read as good.
- MATCH reads 0 for a byte that the frame did not have. In 0x23 it saw the byte of
  an older, longer frame.
- *CRC skip* leaves out the first byte after the sync, wherever that byte comes
  from. In 0x23 it knew only the header of the FRAME word.
- A last stuffed bit of a Manchester frame is a whole Manchester cell.
- CAN and Manchester cannot be combined.

Limits that the 0x23 page does not name, each measured:

- NRZI needs *half* of 2 or more to receive. With split pins it listens to UIO2
  and UIO3, and a cell with both low is the end.
- Preamble and sync are stuffed too, so with stuffing a sync byte must not hold six
  one-bits in a row.
- Manchester from a sender with another clock needs at least one preamble byte. It
  holds with 0.5% clock error and no jitter, or with 0.15 bit of jitter at an equal clock,
  but not with both. It fails at 1%. Ethernet is tested with 100 ppm and ±15 ns together.
- If bytes are visible at once, *bad* also means that CRC A was not good. If the
  program keeps or drops frames, a wrong CRC is its own business.
- The sync byte of the next frame clears event 0 and the CRC events, so a program
  has about ten bit times to look at them.
- Event 0 comes about 2.5 bit times before an NRZI sender has let go of the line: 1.5 bits
  with both pins low, then one bit of idle level. Wait that long before a reply.
- An NRZI frame without stuffing that loses its end stays open until the next end.

## CAN bit rules

Pins: UIO0 drives a transceiver's TXD, UIO2 (`split`) hears its RXD. Only UIO0
is driven, and only from the start bit to the last CRC bit. The program keeps
UIO0 high with a SET, and drives the acknowledge bit and error flags itself.

A bit has 2 × *half* clocks and is sampled at three quarters. A falling edge on
an idle bus restarts the bit clock. Inside a frame it corrects the clock by up
to a quarter bit, if the last sample was high. Only one edge counts between two
samples. A sender ignores its own late edges. *Half* is a whole number of clocks up to 255,
so at 60 MHz a rate must divide 30 MHz and be 118 kbit/s or more. 800 kbit/s does not fit. Bits go out high bit
first, with an inverse bit after five equal ones. CRC A must be 15 wide with
reflected polynomial `0x4CD1`; both CRCs start at zero.

A send waits until the bus was idle for eleven bits, or joins a start bit that
comes after ten. If the sent level is not on the bus at the sample point, the
unit lets go at once and reports an underrun. A high bit lost in the header is
arbitration: the receiver goes on, so the node receives the winner's frame. Any
other wrong bit ends the frame with an error at once.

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

A start bit counts only after ten high bits. So a disturbance in the gap between
two frames would hide the next frame. After an *acknowledge* outside a frame the
unit therefore watches the gap: a low bit after the first high one and before the
tenth raises events 0 and 4, once. The program answers with an error flag, and
the standard's overload condition is handled the same way. A program gives its
first *acknowledge* after ten quiet bits: it waits for event 16, seven quiet bits,
which come only at the end of a frame, then for 3.5 bits more, and tests event 16
again. After seven bits alone, a program that starts between two frames would take
the start bit of the next one for a disturbance and destroy that frame.

### What the host of a CAN node must do

The chip owns the bits, the program the frame rules, and the host the counters:

- Every accepted frame arrives at least once, as on any CAN bus. It can arrive
  twice, if another node objects in its last bit. One disturbance never loses a
  frame. Two in the same frame can.
- The program gives one record for each error. HEARD_BAD also stands for another
  node's overload frame, which is not an error. Records are lost while the receive
  queue is full, and a LOST record says that frames were.
- **Count the failed sends** as the standard does: 8 more for SENT_BAD, 8 more for NO_ACK
  while the count is below 128, 1 less for each frame that left the queue. The exact
  transmit count shows which frames did.
- **Set the stall flag** from 128 on, and after 16 HEARD_BAD in a row without a good frame.
  Clear it when neither holds any more. The node is then passive: it sends no error flags. A
  node with a wrong bit rate would block the bus otherwise.
- **Above 255 take the node off the bus** with command 13. That also empties both queues,
  so keep a copy of the frames that still wait. The chip itself goes off after 16 failed sends in
  a row, reports BUS_OFF, and keeps its queues.
- A node may come back after 128 gaps of 11 high bits. On a busy bus that takes far longer than
  128 times 11 bit times, and the program hands over no frames meanwhile. So wait 23,000 bit times,
  enough for 128 of the longest frames. Then queue the frames again and give command 14, or, after
  BUS_OFF, set the host flag. A host that polls event 1 can count the frames instead.
- `Controller` in [`can.py`](../../experiments/two_channel/can.py) does all this.
- A passive node does not wait 8 bits longer than the others after its own frame, as the
  standard asks. No frame is damaged by that, but it can hold back frames with a lower priority.
- Push no data bytes for a remote frame, and eight for a length above 8.
- The program is tested from 125 kbit/s to 1 Mbit/s (*half* 240 to 30). It can be built
  down to *half* 18, which saw only a short trial, and not below.

### What the host of an Ethernet program must do

The host does the work of a MAC. It pads every frame to 60 bytes before the FCS, because
Ethernet has no shorter ones. The chip sends what it gets, and starts once 8 bytes wait.

## What must hold

1. All v1 programs give the same pins on every clock as the v1 model, on both
   channels, whatever the other channel does.
2. Every 0x23 USB and Ethernet test passes on both channels.
3. USB and Ethernet run at the same time in one chip.
4. A damaged CAN frame is never accepted. Every CAN frame arrives at least once
   after one disturbance, also if one node alone hears it.
5. No program and no host action can overflow a queue, split a received frame or
   join two of them. The same holds for sent frames if one writer feeds the queue
   in time, and the host restarts a writer only as the rules above say. After an underrun
   (event 10) the rest of that frame is still in the queue or on its way, and a new send
   would put it on the line as a frame with a good CRC. So the program must not send again
   before the host has emptied the queue, as in the Ethernet program.
6. Loading one channel changes nothing on the other one, on any clock.
7. A reset pulse without a clock is enough, whatever state the chip powered up in,
   and no pin is driven before that if `rst_n` is low at power-up, as it is on Tiny
   Tapeout.
