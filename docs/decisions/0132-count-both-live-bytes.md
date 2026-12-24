# D132. Count both live bytes at the SPI turnaround

20 December 2026 · [Contract](../specs/payload-exchange.md) ·
[E0130](../../evidence/E0130-payload-bound/README.md)

Use the two-way exchange as a test of autonomous payload handling.
After the eighth SPI data clock, releasing MISO leaves the device
committed to two alternatives. A retry must replay the UART input.
Acceptance must transmit the SPI input over UART. The requester
makes the decision later.

For the same fixed program, 65,536 histories need distinct future
responses. At this exact release the [B1](../specs/timed-rows.md)
timer and pin state cannot help. Its program counter and scratch
represent at most 65,280 combinations. Accounting for two rows
needed to begin driving high and low reduces that to 64,768.
B1's separate RX register can tell a host which byte arrived. It
has no path to the engine's decisions or outputs. Keep B1 for the
workloads demonstrated on it. Exclude this transport from its claims.

Test one change separately under a new ID. On a TAKE edge allow
the old scratch byte to become TX0 while sampling the new bit.
This would give the engine a way to transmit what it received.
Require the same transport including delayed acceptance, repeated
retry, all live byte pairs and exact release. Verify the old and
new byte lifetimes independently. Measure the complete hardware
cost even if no storage is added.

G57 establishes a limitation of one interface and one architecture.
The proposed change still needs positive evidence. No change to
the production design or B1 loader follows from this decision.
