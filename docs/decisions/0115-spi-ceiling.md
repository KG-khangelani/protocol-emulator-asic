# D115. Keep the preserving branch for held-output comparisons

20 December 2026 · [G41 contract](../specs/spi-ceiling.md) ·
[E0113 proof and measurements](../../evidence/E0113-spi-ceiling/README.md)

Use the 121-word image on the E0072 engine as the reference when
MISO must remain driven and correct from synchronized low age 2
through the entire high phase. This choice also keeps three public
setup clocks at the earliest rise. Retain the 105-word image as a
failure case. Its broader valid-traffic range misses both stationary
halt deadlines on short adversarial prefixes.

Under these conditions 81 independent choices per half are attainable
and optimal for the preserving machine. On the 7–87 interval, five
operation families are necessary and sufficient when the extra
timeout mode counts within WAIT_PIN. This supports a physical
experiment with SET, LOOP, WAIT_PIN, SHIFT_STEP and HALT. Compare it
at the same memory capacity and die size. A five-family design for
a late input has a different purpose.

Keep this encoding out of v1. The original jump discards the shift.
Even with all nine operation families, two interior timing windows
require at least 137 instruction addresses on that engine. The bound
depends on one image for arbitrary replies, no pad feedback, continuous
enable, full retry and release rules and the held MISO interval.
It does not price a requester that ignores the pin between samples.
The production qualification, selector and hardware remain unchanged.
