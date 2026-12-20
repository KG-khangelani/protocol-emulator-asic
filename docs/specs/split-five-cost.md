# G28. The price of separating the transmit and receive ticks

Prospective addition to [G25](four-operations.md), 20 December 2026.
[G26](subset-frontier.md) identifies two minimal instruction sets.
[G27](spi-aperture.md) tests the timing requirements that distinguish them.
How much does that extra timing freedom cost, including routing?

Use a disposable copy of E0072's seven-operation decoder with immediate
WAIT and LOOP removed. Keep all original SET, WAIT_PIN, DRIVE, SAMPLE and
HALT semantics, including auxiliary masks, skip, jump, open drain and
sample delay. Apply the [phase rules](spi-phase-formal.md), unchanged
[public integration](spi-phase-integration.md) and [SRAM
profile](g2-sram-production-integration.md). Power, clock, interface,
reset, loader and input synchronization are unchanged.

Prove equivalence of the reduced engine to v1 presented with the same
raw words except that unsupported encodings become an illegal word.
Allow arbitrary instructions, valid, sampled pins, both payloads, stalls,
enable and reset after the first reset edge. Test with a deliberately
retained extra operation. Run the G25 physical comparison on both
minimal sets. Reproduce the split-phase program on isolated RTL and
functional gates, including the late-MOSI witnesses. Report all failed
routes and every buffer change. Keep the same die, macro, core clock
and electrical rules. No change to production inputs or release identity.

Compare the full physical cost with G18's GPIO design at the same
operation count, G25's four-operation controller and the production
reference. Separate digital expressiveness from total cell area. The
comparison prices named implementations and does not optimize the
physical layout over all possible circuits.
