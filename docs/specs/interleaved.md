# G35. Recover short arrivals between count changes

20 December 2026. Follow-up to [G33 and G34](arrival.md). The first
counted ladder misses STOP during its carry. A short model of a
different layout suggests sampling between consecutive instructions
that cannot observe STOP. Test whether that trade works at full length.

Use the same interface, clock, START, overflow rule on the single
engine, counter readback, no active host intervention and 50,000,000
tick horizon. Keep at most six driven pins and 128 words per copy.
Charge additional observation points and distinguish a capture
before a count change from one after the change. The raw binary
must admit an unambiguous decoder.

- On one engine report a finite interval for every in-range STOP
  held for **two** consecutive samples. Price resolution, worst
  case width, required feedback and missing pulses against G33.
- On three copies under a common sampled START and STOP, seek an
  exact raw tick for the same two-sample pulse. Include the fine
  phase engine and count every additional pin and word. Supply an
  executable decoder, a full-horizon uniqueness check and controls
  for insufficient duration and a one-tick phase offset.
- Test every onset on a short representative, early and late
  captures, wrap and carry paths, and at least one full-duration
  trace through the unmodified public RTL. Check shorter cases at
  submitted functional gates too. Retain unsuccessful layouts or
  assumptions that change the conclusion.

Coverage of digital samples does not establish physical pulse
width, synchronization across dies or a free-running time source.
One-shot capture still requires a new start for a new result.
