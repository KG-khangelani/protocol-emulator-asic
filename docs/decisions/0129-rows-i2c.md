# D129. Use a 501-clock nominal I²C cycle on B1

20 December 2026 · [G55 contract](../specs/rows-i2c.md) ·
[E0127](../../evidence/E0127-rows-i2c/README.md)

Use [B1](../specs/timed-rows.md) images of 146, 146 and 221 rows for
the single-byte write, read and combined workloads. The combined image
shares two visits to the address clocks. Its counter is dead before the
first receive bit. Commit only the eighth bit and overwrite scratch
before selecting the post-STOP result. Keep one common timeout cleanup.

Use 260 low clocks and 241 high clocks on an unstretched bit. This is
99.8004 kHz at the 20 ns core target. A 500-clock nominal cycle meets
10 µs with no stretch. A target can delay one resolved SCL rise by
5, 10 or 15 ns without changing any core input sample. With an
unstretched next rise, the 500-clock version violates the consecutive
sampling-edge limit in all three cases. The extra clock covers the
whole four-phase grid.

Keep the 50,000-clock deadline, including a winning observation on
the last edge. Split it into 49,920 and 80 consecutive observations.
Both hits branch to the same successor. A timeout marks and releases
one clock after expiry and halts two clocks after expiry.

This choice applies to the [G2 digital contract](../specs/p-i2c-controller-100k.md)
with independently variable stretch, clocked outputs and sampled bus
feedback as the only timing input. Leave the production profile and
[seven-operation comparison](0117-seven-i2c.md) untouched. The experiment
establishes neither an absolute row minimum nor electrical conformance.
