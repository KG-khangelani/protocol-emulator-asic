# D123. Treat a timed two-way choice as a separate architecture

20 December 2026 · [Specification](../specs/timed-choice.md) ·
[Bounds](../../experiments/timed_choice/BOUNDS.md) · [Results](../../evidence/E0121-timed-choice/README.md)

Use A3 to compare explicit-time input decisions with A2's wait for
a level. The new instruction gives up an active loop and any partial
shift in return for two retained destinations. A3 repurposes an illegal
encoding, advertises ID 0xa3 and has a separate assembler. It leaves
the protected inputs and earlier programming targets unchanged.

The eight-bit service removes every off-center error in the matched
finite sweep. The nine-bit construction leaves 18 words in the
ordered store in the worst case. The architecture is also useful
without serial framing. A repeating four-pin decision uses the same
instruction at nine different points in a 630-clock period.

The projection and instruction proofs concern the default synchronous
design. Program proofs separately establish specific applications.
Keep physical price, including any added standard cells for unchanged
register count, as a separate question. Never infer analog timing,
universal clock recovery or production qualification from this decision.
