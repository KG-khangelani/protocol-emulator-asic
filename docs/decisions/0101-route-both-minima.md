# D101. Route both minimal SPI instruction sets

20 December 2026 · [G25](../specs/four-operations.md) · [G28](../specs/split-five-cost.md) · [E0098](../../evidence/E0098-four-opcode-route/README.md)

Use two separate cost measures. Count instruction classes for expression
of the contract. Count cells, SRAM and routed wire for the implementation.
Under the same electrical constraints the four-class route used 54,007.4 µm²
of cells and the split five-class route 53,974.8 µm². A 32.6 µm² gap
from one layout per candidate is weak evidence for choosing between them.
The five-class GPIO design costs less but cannot transmit an arbitrary
runtime payload.

Both initial equivalence attempts left unproven points. Require reset and
induction on the original routed logic before substituting a constant.
Also compare every live state bit, public output and SRAM input with a
second reset-based proof that leaves the actual gates intact. Both proofs
must detect the altered gate. Treat the SRAM read data identically on both
sides and state the resulting abstraction.

Price removal of proven redundant storage in a
[separate experiment](0110-remove-proven-constant-state.md). A smaller
decoder by itself can leave the original storage cells in place.
