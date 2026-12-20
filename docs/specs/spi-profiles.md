# G29. Select a verified program for a declared tradeoff

Prospective contract, 20 December 2026. Extend the
[G27 digital requester](spi-aperture.md) on the frozen 128-word v1.

## Hypotheses

- A counter can replace most of the unrolled program, even without an
  immediate WAIT. Price it as one additional operation class. Check
  the entire wire schedule and failure behavior.
- A smaller memory footprint can be worth the extra classes when the
  production chip already includes them. Compare programs on measured
  resources and the same timing demands. Keep physical implementation
  costs in [G25](four-operations.md) and [G28](split-five-cost.md).
- A user should be able to generate and verify the selected firmware
  without rerunning place and route or a symbolic solver.

## Work and falsifiers

Build an eight-iteration loop. Exercise simultaneous STEP and separate
DRIVE and SAMPLE, with and without WAIT. Compare every case with a
loop-free implementation. Keep the same two flip-flop input delay,
CS watch, idle clock count, exact successful output and sticky terminal
policy. Test arbitrary 15/16 widths and data at all other ticks, interrupted
requests, malformed pin sequences, the original 331 probes, and the
two-byte late-data obstruction. Include both an early receive and the
latest sample that meets the twenty-stationary-clock protection.
Use actual assembly, RTL, proofs and submitted functional gates.

Implement a local command taking the first valid tick K, output memory
budget, allowed operation classes, TX0 reply, stationary-clock protection
and ordering preference. Require the protected six-tick CS release.
Default to the 20-sample stationary release bound. Emit instructions,
an exact public load plan and the chosen contract. Test every alphabet
and timing threshold, missing certificates, out-of-range values and an
unavailable budget. Reject mismatched firmware. Distinguish the proved
class and timing exclusions from the absence of a fitting image in
this finite collection. No global program-word minimality claim.

The artifact is a set of loadable digital examples for v1. Issuing a
physical load, changing the release candidate or validating real bus
electrical timing is outside this experiment.
