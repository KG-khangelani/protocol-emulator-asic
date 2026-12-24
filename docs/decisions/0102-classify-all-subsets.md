# D102. Retain both inclusion-minimal SPI programs

20 December 2026 · [G26](../specs/subset-frontier.md) · [E0099](../../evidence/E0099-subset-frontier/README.md)

For the held-data contract, the feasible subsets of the nine operation
classes are exactly the supersets of these two sets.

| Shared operations | Additional operations | Witness length |
|---|---|---:|
| SET, WAIT_PIN, HALT | SHIFT_STEP | 114 words |
| SET, WAIT_PIN, HALT | DRIVE, SAMPLE | 122 words |

There are 32 supersets of the first and 16 of the second. Eight coincide.
The [stream proof in E0100](../../evidence/E0100-spi-aperture/README.md)
also includes the idle interval between boot and the first selection.
The [mask census](../../experiments/subset_frontier/census.py) supplies a
reason for each of the other 472 exclusions. In particular, SHIFT_BURST
can write RX in isolation, yet occupying the engine for that many clocks
conflicts with a necessary output or interruption deadline.

Use the two programs as distinct design points. Separating transmission
from sampling matters when data can become reliable later in the bit.
