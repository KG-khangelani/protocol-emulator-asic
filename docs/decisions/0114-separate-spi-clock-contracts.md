# D114. Price SPI clock variation against the requester's actual timing

20 December 2026 · [G40](../specs/spi-window.md) · [E0112](../../evidence/E0112-spi-window/README.md)

Keep the qualified 0x22. First establish whether the peer observes MISO
only at its rising clock or needs a prescribed waveform. Keep the release,
stopped-clock and retry requirements common to both comparisons.

- Use [the existing selector](../../tools/spi_target.py) for exact
  four-clock updates with 15/16-tick halves and a specified first valid
  input tick. Its deadline options remain independent of G40.
- When MOSI is valid throughout each bit and the peer needs the reply
  from three ticks before to two after each rise, use the
  [variable-clock lab](../../experiments/spi_window/LAB.md). The
  127-word four-class image accepts every combination of 15–22 ticks
  on both halves. It also ran on the smaller E0108 implementation.
  Allowing LOOP reaches 15–23, or leaves 13 words free at 15–21.
- Charge the E0072 preserving jump only for benefits that survive the
  same failure policy. It raises the exact consecutive high choices
  from two to three. Under requester sampling a repaired 120-word
  program covers 7–81 on each half. The 88-word control can report
  completion on an interrupted request and leave a stale byte visible
  through a retry. Retain it for regression only.

The consecutive high-width result has a lower bound and constructions.
The wider requester intervals are achieved ranges. Optimal widths and
word counts remain open. All comparisons require continuous enable,
a fixed preloaded reply and the stated idle and retry discipline.
The experimental branch stays outside firmware exports and production.
No silicon rate, electrical turnoff time or qualification change follows.
