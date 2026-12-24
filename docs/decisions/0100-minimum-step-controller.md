# D100. Count operation classes under an explicit SPI contract

20 December 2026 · [G24](../specs/four-operations.md) · [E0097](../../evidence/E0097-four-opcode-controller/README.md)

Accept four of the nine v1 operation classes as the exact minimum for
the held-data exchange. One fixed 114-word program uses SET, WAIT_PIN,
SHIFT_STEP and HALT. The contract includes enabling two status pins
together, a new RX byte, interruptible output, and successful HALT.
It uses a known select schedule, independent 15–16 tick half-periods
and no output feedback.

Four disjoint necessary groups follow from the engine checks. Some
operation must enable two pins, some must read the external history
for control, some must write a received byte, and HALT must be possible.
The lower bound excludes all 130 masks smaller than four. The working
implementation meets it.

Do not infer an area or program-length optimum. The same program can
report success with the wrong byte on late MOSI. Compare the other
minimal set and a less cooperative peer before removing a class.
