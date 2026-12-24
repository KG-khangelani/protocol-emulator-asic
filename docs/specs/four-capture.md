# G39. Close the engine-count and feedback tradeoff

20 December 2026. The [three-engine result](eight-pins.md) and
[five-engine alternative](arrival.md) leave one cardinality undecided.
The former costs eight feedback pins and the latter costs none. The
G37 information bound puts a four-engine solution at two or more
feedback pins. Can four copies actually attain two?

Keep the G38 inputs, one isolated STOP of any positive integer sample
length, true absence, 50,000,000 possible onset ticks, fixed binary
output pins, the four allowed word forms and the terminal interface.
Each copy has a separate 128-word image and two event inputs. No
communicating copies, timed status transition, live PC or host service.
Read all statuses after edge 50,000,006 or later. Allow one active
marker per copy. Check full PC only after HALT.

1. Combine three one-clock phase cycles of lengths 63, 62 and 61 with
   a two-bit cyclic counter. Try 53 slots with widths 1,086 and
   52 × 1,130. Hypothesis: the drift per combined phase period fits
   strictly between the slot ambiguity and the first repeat.
2. Prove uniqueness for all onsets and all pulse lengths up through
   saturation. Distinguish the general lower bound from a slot lower
   bound for this particular family. Charge every store and pin.
   Include altered periods, a missed carry, a second event and skew.
3. Independently check the period of each complete RTL model using
   exact saved state on quiet inputs. Branch every representative
   onset and require each miss to rejoin the quiet trajectory.
   Compare the count of reachable terminal tuples to the certificate.
   Exercise the complete read deadline in a multi-copy simulation and
   run directed cases on submitted functional gates.
4. Check the five-copy zero-feedback alternative under the same absence
   and deadline rules. Show all nondominated engine and feedback pairs
   or record which part of the frontier remains open.

This is a digital experiment on the existing top and public loader.
The host may wait for a deadline. It may not use a transition time to
decode. Uncontrolled input skew and physical feedback are outside the
contract.
