# D122. Reserve the aligned byte compiler for whole-cell sources

20 December 2026 · [Contract](../specs/byte-reply.md) ·
[Bound](../../experiments/byte_reply/BOUNDS.md) ·
[Measurements](../../evidence/E0120-byte-reply/README.md)

Adopt the compact layout for experimental A1 and A2 demonstrations
where the serial source and receiver agree on all samples of each
data cell. Charge the static chip-select level as an input assumption.
This buys an arbitrary binary map on eight bits, two independent
retriable SPI responses and the full rejection code in at most 250
words. Retain the 255-word version as an address-space control.

Reject a midpoint-only interpretation of these programs. On one table,
532 single off-center changes produced the wrong reply with READY on
time. No deadline check could identify those events. A different
layout that reads only at data centers costs at least 265 words on
that table under its explicit code-sharing restrictions. Keep the
general centered A2 question open. Test an isolated timed instruction
and compare the same table and raw disturbances.

No production target, submission input, host compatibility promise
or general statement about UART noise tolerance follows from this choice.
