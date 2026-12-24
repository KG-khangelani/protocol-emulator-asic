# D97. Distinguish streaming verification from a fixed reply

20 December 2026 · [G19](../specs/token-stream.md) · [G20](../specs/token-reply.md) · [E0093](../../evidence/E0093-token-stream/README.md) · [E0094](../../evidence/E0094-token-reply/README.md)

Use control flow to update a five-bit residue for a strobed field.
The 77-word state machine runs online. The demonstrated digital OUT
monitor also needs a 128-word line receiver and a 13-word length and
framing check. Require all three stores and the four intermediate signals
in comparisons. A good residue by itself allowed an incorrect field length.

For one known IN address and endpoint, compile the expected CRC and
stuffed symbols ahead of time. This removes the separate verifier and
allows a single engine to release, answer and rearm on the same two pins.
The 2,048 address and endpoint encodings are separate programs. The
smallest clean result does not decide which malformed signals receive
a reply. Use the [G30 retest](0105-guard-both-wires.md) for those claims.

Neither construction includes device enumeration, a physical transceiver
or link qualification. Retain the competition candidate unchanged.
