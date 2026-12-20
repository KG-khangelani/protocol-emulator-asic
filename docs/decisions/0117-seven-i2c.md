# D117. Retain the E0072 receive sequence for I²C comparisons

20 December 2026 · [G43 contract](../specs/seven-i2c.md) ·
[Public tests and proofs](../../evidence/E0115-seven-i2c/README.md)

Use 54, 54 and 97 words for the seven-operation write, read and
combined I²C workloads. The [E0072 test](../../test/test_pareto_min7_public.py)
established the size of the combined program. Cite E0115 for bus
behavior. Keep the original substitution exactly, including the
239-clock WAIT operand and zero delay on SAMPLE.

When the corresponding TX0 bit is zero, DRIVE pulls SCL low one
clock earlier than the old STEP. SAMPLE still sees the preceding
high-phase SDA through the two input registers. The earliest allowed
target response becomes visible two clocks after this SAMPLE. Adding
two clocks of sample delay corrupts a legal read. The first response
tick that avoids the corruption in that control is four ticks, or
20 ns after the fall.

Use this result for the [G2](../specs/p-i2c-controller-100k.md)
single-byte workloads with isolated public loading and the specified
digital transport. Each transaction kind has its own image. Keep the
production profile intact. The evidence establishes sufficiency for
these workloads and leaves operation minimality, analog behavior
and any production change open.
