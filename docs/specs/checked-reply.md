# G30. Can a denser observation schedule prevent two false replies?

Prospective follow-up, 20 December 2026. An independent inspection of the
[G20 response](token-reply.md) found two malformed digital inputs that
still elicited a full reply. Keep its inputs and result intact.

At address 63 and endpoint 10, nominal period and zero phase, require
silence for each of the following once loaded.

- Replace the two SE0 cells by J apart from raw token ticks 1150 and
  1184 (first K is zero). Only those two ticks remain SE0.
- Hold both bits high for 100 ticks immediately after the entire token,
  including its final J. This is the invalid symbol SE1.

Use one frozen v1 engine, two logical pins, no added input and at most
128 words for every address. Test the hypothesis that two short loops
can alternate observation of the line bits in the SE0 and J windows.
Check the resulting maximum distance between tests of the same bit.
Require a clean transaction to keep **exactly** its original reply
timestamp, duration, drive values and release. Repeat the timing argument,
all address and field checks, unrelated traffic, sticky halt controls,
induction over arbitrary pin histories, pin-level simulations including
functional gates, and a mutation. Preserve every earlier result.

Count and localize escapes with single-tick and persistent disturbances
on each wire. Try to defeat the new mechanism with a deliberately aligned
line pattern and with late contention. Keep these controls separate from
the clean digital contract. This experiment confers no electrical, PHY,
collision protection or USB compliance claim.
