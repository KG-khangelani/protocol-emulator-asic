# D125. Price centered A2 programs by their child functions

20 December 2026 · [G51](../specs/center-layout.md) ·
[Exact cost](../../experiments/center_layout/PROOF.md) ·
[E0123](../../evidence/E0123-center-layout/README.md)

Use the endpoint matching compiler for A2 byte replies that require
only center samples. With the existing two retry handlers and framing
code, accept a table in this layout when its exact decision price is
at most 164 words. Recheck that cost after changing the table. The
255-word example crosses the limit if only command `0x0b` switches
reply. Every emitted image must pass the real A2 capacity check.

The worst case in this grammar is 190 decision words plus 91 fixed.
The [aligned A2 program](../specs/byte-reply.md) remains a universal
option for stable whole cells. The [A3 experiment](../specs/timed-choice.md)
fits all byte functions under center sampling with its own timed
choice instruction and distinct ID. Compare these as different
contracts. A proof covering all A2 programs, including overlapping
handlers or live loop state, remains open. Keep all three experimental
paths separate from the production interface.
