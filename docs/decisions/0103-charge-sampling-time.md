# D103. Include the first reliable data tick in a target specification

20 December 2026 · [G27](../specs/spi-aperture.md) · [E0100](../../evidence/E0100-spi-aperture/README.md)

Specify K, the first reliable raw MOSI tick in each bit, starting at
zero at the beginning of its low half. Earlier values are arbitrary.
A Mode-0 label alone does not specify this guarantee. Preserve the
15–16 clock halves, public status obligations and abort policy of the
[contract](../specs/spi-aperture.md).

Through K = 2 the 40 held-data subsets suffice. At K = 3 the first three
samples can be identical on two distinct requests. After allowing all
eight receive pins, both orders and either slot, and excluding bursts
that miss an output deadline, no STEP-only receive sequence can satisfy
the paired histories. DRIVE and SAMPLE must be present. Exactly 16 subsets
suffice through K = 29 when the stationary release bound may be 33 samples.
At K = 30 even the entire shortest bit can present identical inputs on
different requests.

Keep clock-stall release as a separate dimension. [G31](0106-price-the-last-sample.md)
determines its tight bound for K = 29. These are digital statements
about synchronized observations and a specified peer.
