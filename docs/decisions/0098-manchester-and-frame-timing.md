# D98. State the pin and payload assumptions behind Manchester rate bounds

Adopted 20 December 2026 for [G21 and G22](../specs/manchester-pipeline.md).
[Evidence E0095](../../evidence/E0095-manchester-pipeline/README.md) ·
[Reproduction](../../experiments/line_rate/README.md)

## Decision

Restrict the five-clock half-bit lower bound from
[E0076](../../evidence/E0076-z3-temporal-compiler/README.md) to its
single-pin instruction sequence. Retain that result as a valid
calculation for its search space. Use the following distinctions
when citing [W15](../research/v1-capability-inventory.md).

| Requirement | Demonstrated construction | Cost or limitation |
|---|---|---|
| One arbitrary unencoded TX0 byte | Three clocks per half using the seven existing operations | Second driven pin with next-edge readback, 123 or 127 words, host restart per byte |
| Repeated digital test frame | Two clocks per half, two triggers per load at 40 MHz | Fixed frame, compiler-generated FCS, structure-dependent fit |
| 10BASE-T operation | Open | No electrical interface, link tests, collision handling or general frame service evaluated |

## Why

The [new byte program](../../experiments/line_rate/pipeline.py) prepares
the next bit while a selected control path emits the current one. Both
polarities delivered all 256 bytes. Adding a single clock to feedback
corrupted 255 of 256 Thomas runs. At six clocks per bit the 50 MHz
target gives 8⅓ Mbit/s. The 60 MHz timing experiment leaves a modeled
14.225394 ns allowance outside the block at the tightest setup corner.
A valid physical feedback path remains to be established.

The [frame compiler](../../experiments/line_rate/frame.py) trades
runtime flexibility for shorter symbols. All 256 uniform fills fit
with a separately selected pair of encoded slots. The 46-byte ramp
overflowed. The loop search is heuristic. Neither case supports a
claim about all possible firmware.

## Consequences

Keep the 20 ns production constraint, locked hardware and submission
identity unchanged. Compare future transmitters at equal payload
freedom, pad count, feedback delay and service cost. Measure or model
the actual pad loop over load and operating corners before using
60 MHz for a hardware demonstration. A physical Ethernet claim would
also require the missing PHY and link evidence.
