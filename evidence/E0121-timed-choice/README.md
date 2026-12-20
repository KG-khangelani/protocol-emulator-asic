# E0121. One exact sample replaces a whole stable cell

20 December 2026 · [Contract](../../docs/specs/timed-choice.md) ·
[Decision](../../docs/decisions/0123-test-a-timed-choice.md) ·
[Program results](result.json) · [Engine receipt](formal.json) ·
[Replay guide](../../experiments/timed_choice/README.md)

**The same 255-word store now fits every binary function of a
nine-bit command, two independent response bytes, framing checks,
SPI retry, completion and rearm.** The longest program in this
layout has 237 words. The eight-bit maximum is 173.

[BRANCH_AT](../../experiments/timed_choice/rtl.py) clears the loop
and partial shift. It borrows the disused loop-start latch for the
second destination. The instruction observes one synchronized pin on
the final enabled clock of an even 2…512-clock interval. All earlier
levels are ignored. Successive branches implement a clocked decision
graph. [The capacity argument](../../experiments/timed_choice/BOUNDS.md)
covers the full table space. The finite tests use specific programs.

## Matched intervention

The old and new programs encode the **same** irregular 256-entry
function and the same TX0 and TX1. The requester and Verilator test
bench are identical. Change exactly one raw data tick in one 16-clock
cell, visit every tick of every command and observe the returned MISO
byte and READY timing. There are 30,720 off-center and 2,048 center
trials on each design.

| Position and observation | [A2 aligned](../E0120-byte-reply/README.md) | A3 timed |
|---|---:|---:|
| Off center, reply changed | 7,701 | **0** |
| Of these, READY on time | 532 | 0 |
| Off center, any late READY | 13,695 | **0** |
| Center, reply changed | 491 | 1,064 |
| Center, any late READY | 913 | 0 |
| Maximum READY delay in clocks | 16 | 0 |

The 1,064 changes at the A3 center equal the actual number of table
entries for which that bit flip changes the answer, counting each
direction. The other 984 center changes keep the answer. Pin timing
is part of the program's meaning. A real line may be wrong at a
sample. The exercise does not estimate a hardware error probability.

[Raw A3 rows](flips.bin.gz) have the same [five-byte format](../../experiments/byte_reply/README.md)
as A2. Their decompressed SHA-256 is
`9e5ea3cae87e46ec6e6d9c24df57642b1c6e33462f25bb165fc7ecefe2e069bc`.
For command `0x20`, no change, a flip at tick 16 and a flip at tick
17 all yield `0x3c` at READY tick 156. Flipping tick 24 instead
selects `0xa5` at 156.

## Public simulation

Both Icarus and Verilator checked **1,485,002 rising edges** with
the full A3 top, checked loader, two input registers and SRAM model.
The separate Verilator sweep above is additional. No physical layout
or annotated delay claim is made here.

- The 237-word image handled 1,024 transactions from one load. Each
  nine-bit command was sent first with stable data and then with all
  135 off-center ticks inverted, a total of 69,120 inversions. The
  service used both decisions equally and received every request byte
  on each path. A second 1,024-service run covered the byte table.
- The eight-bit service kept its reply through 504 interrupted
  attempts. The latest observed MISO release took six raw clocks.
  Sixteen selected stalls raised ERROR on clock 21. Missing CS, early
  selection, bad stop, a false start and a 65,750-clock break retained
  the [E0120 behavior](../E0120-byte-reply/README.md).
- Six nine-bit commands at each of 8, 434 and 512 clocks per cell
  passed with all off-center data ticks inverted. The serial clock
  ratio is exact. No clock-recovery or tolerated oscillator drift
  is implied.

### A repeating decision without serial framing

Use four input pins and a 27-word program. Require two of three
detector samples in each of two windows and no veto. Every tick
outside the nine probes can vary freely. Relative to the first
enabled edge, beginning with zero, the program observes the following
raw input values.

| Tick | 1 | 3 | 13 | 25 | 73 | 585 | 617 | 621 | 623 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Pin | 0 | 3 | 1 | 2 | 0 | 1 | 2 | 3 | 0 |
| Meaning | A | Veto | B | C | D | E | F | Veto | Veto |

The 512 trials gave 16 accepts and 496 rejects. Pin 5 announces
acceptance and pin 4 rejection. The pulse occupies tick 626 only.
The next iteration begins at tick 630 without host activity.
[The separate induction](../../experiments/timed_choice/probes.sv)
checks this indefinitely from reset on the real synchronizer and
engine with ROM fetch, continuous enable and arbitrary raw inputs.

## Attempts to falsify the result

1. The [instruction and integration checks](../../experiments/choice_formal/README.md)
   include four inductions, two covers and seven altered implementations.
   A2 and A3 have the same 128 declared clocked engine bits. Every
   other encoding has the same transition from equal state outside
   a pending choice. A 512-clock choice inside a live loop survives
   pauses and clears a prepared eighth shift bit. A two-clock choice
   to PC 255 faults on fetch. Both engines and the observed and
   unmodified memory proofs are bound to their actual solver models.
2. [Continuous service](../../experiments/timed_choice/proof.py)
   passed induction at depth 12 on the two pressure images. At each
   data clock away from the center a fresh bit is unconstrained.
   The peer supplies valid framing, an arbitrary next command,
   independent stable TX bytes, independent request data, 15/16 half
   clocks and the G32 fixed gap and parked interruption protocol.
   A separate depth-25 proof on the nine-bit image checks the
   four-high and twenty-stationary MISO release rules with arbitrary
   inputs. Covers reached steps 444, 711 and 1,167 for service and
   200 and 223 for near-limit release.
3. Moving the first data observation two clocks early and restoring
   the delay on **both** second transitions leaves the READY time
   unchanged. On command one, a low at raw tick 22 and high at 24
   now return `0x3c` instead of `0xa5` at READY 172. The solver found
   the first wrong driven bit at step 193.
4. A depth-six induction checks the nonserial program. Changing only
   the first input pin turned observation 56 into 57 and reversed
   rejection into acceptance. [The VCD reader](../../experiments/timed_choice/witnesses.py)
   verified the raw bits. Public tick 626, pre-edge monitor tick
   627 and solver report step 629 count different points around the
   same pulse. An initial expectation of steps 628 and 1,258 failed
   the receipt check. Inspection of the VCD and converted events
   established 629 and 1,259 for the two successive reports. The
   wrong-pin assertion fails at 629. Both deliberately wrong programs
   were also executed on both public RTL simulators.

These are digital measurements and conditional proofs. Only one
decision can be pending. Sampling ignores early pulses by design,
and pulses at the center still count. A3 uses its own device ID
and reserved encoding. Production inputs and the original A2 record
are unchanged.
