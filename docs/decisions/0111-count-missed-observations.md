# D111. Count a known missed observation at a common deadline

20 December 2026 · [G37](../specs/single-tick.md) · [E0109](../../evidence/E0109-single-tick/README.md)

Accept one healthy running status as a result at a fixed deadline.
Require the finite counter to have reached a distinct overflow HALT
on silence. A miss then says something about the onset. An omitted or
faulted status supplies no such information.

For the interleaved layout family, 352 words and nine count pins on
three synchronized engines suffice to distinguish each one-sample
onset and absence. A single counter may miss it, but the miss sets are
disjoint. The same decoder works for longer isolated pulses. Read
after edge 50,000,003 or later. A second pulse can create a plausible
record of the later event.

The minimum of **three engines** follows for the specified four forms
of instruction and terminal interface. The minimum of nine pins also
requires the interleaved compiler's layout rules. Keep those lower
bounds distinct. [G38](0112-minimize-feedback.md) tests the latter
assumption directly.
