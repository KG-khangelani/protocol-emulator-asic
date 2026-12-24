# G49 and G50. Can one timed choice remove the full-cell requirement?

20 December 2026. [G48](byte-reply.md) can fit an arbitrary command
map with aligned stable data. A one-tick disturbance outside the center
can change the reply at the correct READY time. Test an explicitly
different instruction and measure its cost. Keep v1 and the dense
A1/A2 sources and evidence unchanged.

## Experimental A3

Use the [A2 store and pin interface](dense-store.md) and the same
seven retained instruction families. Return 0xa3 from register 7
in load and run modes. Change only the formerly illegal WAIT_PIN
subencoding with bits 25 and 24 both high. Call it **BRANCH_AT**.
This mode is distinct from the preserving branch experiment. An
A2 host must refuse this device. Never ship A3 words as A2 or 0x22.

| Bits | Interpretation |
|---|---|
| 31…30 | 11, pin operation |
| 29…27 | Synchronized input pin 0…7 |
| 26 | Matching level |
| 25…24 | 11, timed choice |
| 23…16 | Destination on mismatch |
| 15…8 | Destination on match |
| 7…0 | Unsigned d. Total active clocks C = 2(d+1) |

On an enabled valid issue at PC q enter Waiting at q, leave all pins
and the data registers unchanged and consume this issue as clock
one of C. Abandon the active loop, pending drive and partial shift,
as on a cleanup jump. No result write. Keep both destinations,
the input index and the matching level. On clocks 2 through C−1
ignore the inputs. On **clock C only**, take the matching destination
iff the named synchronized pin equals the level. Apply ordinary
jump cleanup. The destination executes on the next enabled edge,
including a normal invalid-fetch fault for a raw target outside
the committed length. The assembler requires both targets inside.
An instruction with both targets equal is legal. A timeout field
of zero still costs two active clocks.

Disabled clocks do not count. Input synchronizers keep advancing.
Synchronous reset and loader precedence follow A2, including a reset
or loader access at the decision edge. No pin direction change,
clock gating, new external input, unbounded internal wait or added
state bit is part of the hypothesis. Reuse the existing inactive
loop-start latch for the match address and the failure latch for the
other. Complete the choice from latched information alone, including
if the instruction input changes while waiting.

## Tests

1. Prove projection to A2 for every other encoding from reset.
   Check arbitrary timing, arbitrary two targets and arbitrary input
   on all pins before and at expiry. Include disabled operation,
   reset, an open shift, a live loop, minimum and maximum delays and
   target 255. Require an independent countdown monitor, actual
   counterexamples to incorrect sampling and a checked top-level
   prefetch and fetch relationship.
2. Keep [the two-arm service](serial-spi.md), fixed stop and READY
   offsets, timing margins, host rule and parked retry. Try to fit
   every binary function of **nine** serial bits, with the value
   required on just one synchronized sample per data cell. The
   eight-bit case must handle all 30,720 individual off-center
   disturbances used in G48, without an altered READY or reply.
   Include exact-ratio periods 16 and 434 and arbitrary live TX
   and RX bytes. Challenge the center rule by disturbing that sample.
3. Determine storage bounds for this specific fixed-depth compiler.
   Test a function that reaches the bound. Exercise a second use of
   the instruction that has no dependence on serial framing.
   Never infer general ISA minima from the size of one encoding.
4. Use the matched flow on the complete 8×4 design for G50. Compare
   A3 with the repaired A2 implementation, including registers,
   macro and standard-cell area, electrical checks and positive
   margins. Require the same engine and top in simulation and in the
   flow. Retain initial failures and test the functional gate netlist.
   Distinguish any new cost from a demonstrated physical clock limit.
