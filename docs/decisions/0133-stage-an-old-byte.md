# D133. Stage the old scratch byte into TX0

20 December 2026 · [Spec](../specs/staged-rows.md) ·
[Measured implementation](../../evidence/E0131-staged-rows/README.md)

Test one internal write path in B2. Reuse a previously reserved TAKE
bit to request a simultaneous write from scratch to TX0. Preserve
the bit sample and optional RX commit, both of which use the new
scratch value. The old and new values can differ. Software must
treat the updated lane as overwritten. The next SEND can transmit
the pre-edge value even after a one-edge backward branch.

This choice keeps all the previous B1 encodings that were legal.
It changes behavior for 1,024 formerly reserved encodings. Assign a
new target, schema and device ID. A checked B1 load cannot silently
become a B2 load. Use the same program store and input synchronizer
as B1 and retain its host reset and ownership rules.

The isolated B2 engine has 50 register bits and 614 generic cells.
The TX0 data mux sits outside that measurement. Measure cost at
the full physical boundary and test the exchange with a live peer
separately. Keep the existing production inputs immutable.
