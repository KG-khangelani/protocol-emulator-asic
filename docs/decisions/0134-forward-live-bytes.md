# D134. Use B2 when a program must forward live bytes

24 December 2026 · [Contract](../specs/payload-exchange.md) ·
[E0132](../../evidence/E0132-payload-exchange/README.md)

[D132](0132-count-both-live-bytes.md) excluded the two-way exchange from B1.
[D133](0133-stage-an-old-byte.md) added one write path under a new device ID.
The complete exchange now runs on B2 in 102 rows with arbitrary bytes in both
directions, unlimited retries and recovery from every specified error.

Keep B1 as the smallest engine for programs whose replies are loaded by the
host or decided from inputs. Use B2 when a received byte must be sent again.
The engine state is the same 50 bits in both. The copy is safe only after the
peer has committed: copying the received byte before the decision makes the
retry send the wrong data.

G59 still has to price the connection after routing. The locked production
files and the `v1.0.0` release do not change.
