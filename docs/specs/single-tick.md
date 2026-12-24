# G37. Can three copies resolve even a one-tick event?

20 December 2026. Extend [G35](interleaved.md) to STOP asserted
for just one sampled clock. Hypothesis from a preliminary search:
a gap can supply useful information if it is identified as a miss.

Keep START, the 50,000,000 raw ticks, common enabled clock, two input
pins per chip, dedicated feedback and a single isolated pulse. Accept
a coarse deadline for reading running status. Specify exactly when
that deadline is safe. No host action or external time measurement
during the capture. No subsequent STOP before all results are read.
Include the cost of engines that can continue running indefinitely.

- Find an exact decoder. Count every possible detection, including
  slow overflow, a still-running medium and no event. Check distinct
  decoded results including loss of any one counter observation and
  whether both can miss together. Test longer pulses with the same
  decoder. Quantify pin, load and memory costs.
- Use the actual public interface to test the last tick, gaps in
  each engine, true absence and skew. Demonstrate how violating a
  timing or isolation premise can yield a plausible incorrect answer.
  Distinguish status readout from timing the transition to HALT.
- Bound the number of engines needed under a clearly stated instruction
  set and readout contract. Delimit the argument against systems using
  live PCs, RX payload history, external logic or additional sensing.

Preserve the one-shot scope. This experiment supplies neither an
absolute time reference nor the means to recover multiple arrivals.
