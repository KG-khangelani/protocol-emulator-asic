# D130. Use the external clock level to reuse a row

20 December 2026 · [Contract](../specs/rows-bridge.md) ·
[Experiment](../../evidence/E0128-rows-bridge/README.md)

Use the same row at age one of the low and high halves of a bit.
When the clock is low, execute SEND on the next edge. When it is high,
execute TAKE. The rising-edge watch returns to that same row. The
falling-edge watch advances to the next bit. The two actions still
test deselection independently. Require data on high age two.

This reuses one address per bit and per reply. It brings the largest
nine-bit binary decision down from 265 to 249 rows. The implementation
needs the external clock to remain in its new phase long enough
for the choice and the action. The tested requester allows independent
7 through 16 clock halves. These numbers bound the stated service and
its setup time. They impose no general limit on other B1 programs.

Retain the equal-size schedule that samples at bit tick 29 as an
explicit alternative for a different source. Its stationary release
can take 36 synchronized samples. Keep the 67-word standalone program
for last-tick SPI under the tightest stationary deadline.

The decision service consumes one bit of information from a serial
command. Its two response bytes come from host-written TX registers.
Forwarding arbitrary received bytes has a different storage cost.
Keep investigating that distinction before adopting a new engine.
