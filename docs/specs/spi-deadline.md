# G31. Can one additional sample recover the last tick?

Prospective follow-up, 20 December 2026. Use the [G27](spi-aperture.md)
contract with K=29. Its local obstruction excludes release after twenty
stationary selected samples. The first successful program took up to 33.
Test the smallest surviving deadline of **21**. Require all of the
following at the same time, on the same binary.

- The exact public success waveform, DONE and HALT of G27 with all
  independent 15/16-clock intervals and unknown data on the first 29
  raw ticks of every bit. Account for two synchronizer clocks.
- At most four synchronized high CS observations to release, and at
  most 93 stationary selected samples to halt, for arbitrary inputs.
  Include short pulses, stalls and unparked deselection. Check release
  on both stationary levels, including a too-early rising edge.
- All legal prefixes with four parked and four idle clocks before retry.
  Do not require a specific microstate during cleanup. Require the same
  visible behavior, rearm before the next selection, and repeatability.
- Five classes, at most 128 words. Require induction, cover witnesses,
  the same 331 pin probes, sensitivity to data boundaries, functional
  gates, an explicit counterexample at the excluded deadline and
  at least one failing program variant.

Test two changes. Place release instructions on the normally skipped
path after polling CS. Use that release to fit a second polarity check
inside each dwell. The first and final bits may have cheaper schedules
because one begins from idle and the other ends in a release. If the
search fails, retain the open integer interval. The earlier catalogue
is a dated measurement and remains reproducible.
