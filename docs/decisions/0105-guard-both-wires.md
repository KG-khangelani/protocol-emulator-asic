# D105. Use alternating checks for the fixed digital IN reply

20 December 2026 · [G30](../specs/checked-reply.md) · [E0102](../../evidence/E0102-checked-reply/README.md)

Use the 119–125 word revision for the clean two-pin IN-to-NAK example.
Alternating tests of the two inputs during SE0 and the J guard remove
three words. They preserve clean reply timing for every compiled
encoding. They also suppress the two specified false replies from
[G20](0097-specialize-token-checks.md).

Keep both the rejection and subsequent behavior in the regression.
Sustained SE1 during the guard allowed the next request to succeed.
A pair of isolated pulses ended in a safe halt requiring service.
An error between checks can still be missed. Even the intervals between
the two loops matter.

Do not use these programs as general packet validators. Reproduction
requires the stated sample histories, input timing and pin handoff.
A general receiver needs stronger evidence about continuous line validity,
recovery and the physical interface.
