# D72 · Compile bounded event programs for the frozen target

Expose input-dependent timing and timeout recovery through a small firmware compiler. Keep pin assignments, input polarity, deadlines, pulse widths and fallback behavior in the user's profile. Preserve the existing assembler, byte loader, hardware and physical lock.

[E0070](../../evidence/E0070-event-program/README.md) reproduced two different synthetic fixtures on both RTL simulators and the submitted netlist. Both fixtures reached the reported accepted-edge bound on a measured path. Retain the versioned raw assembly interface for behavior outside this profile language.

The next useful trial is a real instrument interface with a documented polarity, clock, handshake deadline and measured trace. Use those requirements to assess continuous rearming and timestamp capture before changing the chip.
