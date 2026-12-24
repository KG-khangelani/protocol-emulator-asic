# G27. Does one tick of input uncertainty change the minimum?

Prospective extension to [G26](subset-frontier.md), 20 December 2026.
A preliminary search suggests a conflict between two late requests.
Try to disprove it by allowing the program every receive pin, either
bit order and both transmit slots.

Keep the public output and timing requirements, exact status, selected
stalls, legal interruptions, fresh selection and result contract of
[G24](four-operations.md). Count a bit from tick zero at the start of
the low half. For a parameter K, permit *arbitrary* MOSI on raw ticks
0 through K−1 of **each** bit. Require the correct bit from tick K
through the end of its high half. K=0 recovers the original workload.
For K beyond the earliest rising edge this is a digital stress test.
There is no analog SPI interoperability claim.

Use the same binary across all replies and requests. Load TX0 with
the reply before the request is known. Even allow TX1 to be any fixed
function of that reply. Hold both registers during the enabled run.
The public requester drives the three specified inputs and supplies
zeros on the unused input bits as in the public simulation. There is
no additional wire, pad loopback or host intervention. The result
must be the received byte on successful HALT. Impose no special
instant for committing it. A program is free to change the method
of acquisition or to exploit the clock and select pins.

1. Test both minimal constructions for all arbitrary prefixes through
   their predicted limits with the real v1 engine. Include every
   independent 15/16-clock choice, both bytes, legal repeated aborts
   and cover witnesses. Show input corruption one tick beyond each
   construction's limit.
2. Test a lower bound at K=3. The G26 held-data conditions remain
   necessary. Use paired executions, mandatory response transitions
   and a complete search over possible eight-sample receive histories.
   Permit a superset of the real schedules. Explicitly handle auxiliary
   writes, bursts, aborted partial shifts, arbitrary payload choices,
   bit order, non-data receive pins and the final status interval.
3. Test the search with an independent implementation and controls.
   Exercise the actual witnesses through the public pins on RTL and
   submitted functional gates. Tabulate the subsets by K. Leave the
   region beyond the demonstrated range open.

The optimization criterion is the number of v1 operation classes.
Program size, response bandwidth, realized logic area and physical
clock margins are separate measurements.

## Additional stress test after the first 331-case sweep

One K=29 candidate met every parked-abort case and missed a release
when SCK fell one tick after deselection. Preserve that candidate.
Qualify the survivors with a stronger rule that four consecutive high
CS samples alone force release, independently of SCK. Count the two
synchronizer ticks separately.

Distinguish two protections against malformed selected clocks. Retain
the public requirement for released HALT in under 100 ticks and the
arbitrary-input 93-sample bound. Also test the stricter original
requirement of release after twenty selected, stationary synchronized
SCK samples even on malformed traffic. Quantify any change to the
largest tolerable K if that extra release deadline is required.
