# D112. Minimize fixed binary feedback under the terminal readout contract

20 December 2026 · [G38](../specs/eight-pins.md) · [E0110](../../evidence/E0110-eight-pins/README.md)

Use the 63-phase image, a two-bit cyclic counter and the original
six-bit finite counter for the eight-pin example. Share the medium
counter's clearing SET between startup and wrap. This saves one
instruction, buys a 59th observation slot and makes the medium copy
blind at tick zero. The other two copies identify that tick.

For three engines with two event inputs apiece, seven fixed binary
count pins allow at most 34,353,345 terminal tuples under the G37
grammar. The eight-pin program covers all 50,000,001 required results
including absence. This proves the pin minimum for three copies.
It consumes 383 of 384 words. It also moves the earliest common read
to edge 50,000,008. When five engines are affordable the earlier
[G34 design](0108-capture-relative-time.md) uses no count pins.

Use [the export and reader](../../tools/time_capture.py) for a
reproducible digital example. Require a known START, a common enabled
clock, timely pin feedback and at most one STOP through readout.
The reader trusts the acquisition time and the adapter's healthy running
indication. It cannot detect a skewed yet internally consistent code.
Changing the readout, allowed word forms, or number of engines changes
the optimization problem.
