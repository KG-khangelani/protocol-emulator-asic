# G38. Reach the terminal-code bound with eight feedback pins

20 December 2026. A preliminary search suggests that the gap left by
[G37](single-tick.md) costs a single program word. Its nine-pin result
is specific to a class of layouts. Try a different one before proposing
more hardware.

Keep the G37 contract and the frozen 128-word v1. The available words
are SET, WAIT_PIN with explicit timeout target, LOOP count zero and
HALT. Each engine has the same two event inputs. At the read deadline
it supplies either its HALT address and the values of a fixed set of
binary outputs, or one undifferentiated running indication. No live
PC, output direction as payload, RX data, fault code, timed read, shared
state or cross-engine signalling. Each output used for counting is
charged as a feedback pin. Require one read deadline, true absence,
and any isolated STOP pulse observed for at least one raw clock.

1. Calculate a bound for three engines with no more than seven
   feedback pins in total. Use the static control-flow proof of G37.
   State why it would change with other forms of readout.
2. Keep one 63-phase image and the [G33](arrival.md) 6-bit slow
   program. Seek a cyclic two-bit medium code using all 128 words.
   Charge the blind tick introduced if initialization shares an
   instruction with a carry. Account for wrap and every pulse length
   up to the longest observation gap plus one.
3. Check every joint interval, separate all missed observations,
   demonstrate the cost of premature reads and a second event, test
   short cases at functional gates and the full deadline in RTL.
   Keep each inference tied to the input and readout restrictions.

This is an optimum sought for a particular observation interface and
word grammar. It says nothing about a design with an external counter,
different protocol, free-running time reference or a different ISA.
