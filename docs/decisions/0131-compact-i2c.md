# D131. Reuse comparison rows to prepare the next I²C clock

20 December 2026 · [G56 contract](../specs/compact-i2c.md) ·
[Evidence](../../evidence/E0129-compact-i2c/README.md)

Keep the [128-row combined transfer](../../experiments/compact_i2c/combined.asm)
as a separate B1 workload. The first pass through a sequence of REPEAT
rows identifies the next action. A hit clears scratch. After that action,
jump into the same sequence at a chosen row. The remaining misses set
up the next scratch value while SCL is low. Check both traversals in
the assembled image. A single misplaced destination can turn an
intended miss into a premature jump.

Use synchronized SCL feedback to share low and high delays. Keep
250 low clocks and 251 high clocks on regular unstretched bits.
Successful transfers preserve [G55](0129-rows-i2c.md) START, repeated
START, STOP, receive commit and HALT times. Sampling rises move ten
clocks earlier. Negative ACKs take 40 more clocks to stop and halt.
Every SCL release still has the same 50,000-clock observation deadline.

Retain G55 for the simpler schedule and standalone write and read
images. The 128 rows save 93 words of program storage for the combined
transfer. They still run on the 255-row design. Draw no inference about
the area of a smaller memory, electrical performance or a global minimum.
