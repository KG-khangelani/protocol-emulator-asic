# D109. Trade window count for shorter blind intervals

20 December 2026 · [G35](../specs/interleaved.md) · [E0107](../../evidence/E0107-interleaved-arrival/README.md)

Place extra STOP tests in the carry sequence and distinguish the count
before and after a SET. The worst blind interval falls to one sample.
One engine still uses all 128 words and six count pins. The price
is a reduction from 3,392 to 2,943 windows over 50 million clocks.

For exact recovery the three-engine program total rises from 294 to
326 words with ten feedback pins. Use this version for two-sample
events when every engine must halt on a hit. Isolated one-sample pulses
can disappear during an unobserved clock. Treat the identity of a copy
that missed the event as a potential additional observation in
[G37](0111-count-missed-observations.md).
