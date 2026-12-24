# G40. What does changing the clock inside a byte cost?

20 December 2026. Close the comparison prompted by
[E0091](../../evidence/E0091-resident-io/README.md). Compare the
unmodified production engine with the existing E0072 experimental
shift-preserving branch. Keep both the v1 lock and the old experiments
unchanged. A reserved encoding on the experimental core is never a v1
firmware option.

## Two distinct interfaces

Use one preloaded MSB-first Mode 0 byte in each direction. TX0 holds
an arbitrary reply. Select follows five idle ticks. A bit starts at
selection or the previous falling edge, then has an independently chosen
low and high duration. MOSI is valid for that entire bit. The last
fall is followed by 16 selected low clocks and deselection. Use G16
pins and two synchronizer ticks, continuous enable and no host service.

1. **Exact transitions.** Use [G27](spi-aperture.md) with K = 0.
   Change MISO exactly four public clocks after selection and each
   falling edge, including final release. Vary each low between 15 and
   16. Find the maximum number of consecutive choices for each high
   starting at 15. Test whether the preserving branch changes that
   integer. Also try a third low width in the experimental image.
   Permit all v1 operations for any lower bound. Preserve the
   single-pin observation rule and charge aborted partial shifts.
2. **Requester sampling.** Use the original E0091 comparison rule on
   both cores. Require the right driven bit on every public tick from
   three before through two after the rising edge. Release by tick
   seven after the last falling edge. Check the exact reply and the
   received byte, DONE and HALT. Try to widen production from two
   choices to at least seven independent choices on **both** halves
   with one binary. Keep the legacy 88-word control. Determine which
   promises survive a change in clock phase inside a byte.

## Common failure policy

- From five ticks after selection up to and including the sample
  that would have been the last fall, cut at any tick. Hold CS high
  with SCK parked at its preceding level for four ticks, then idle
  for four. Accept a fresh arbitrary byte. Repeat without a reload.
- For arbitrary inputs, even a simultaneous CS and SCK change, release
  MISO on or before the fourth consecutive synchronized high CS sample.
  A stationary selected clock at either level must release and halt
  within 93 synchronized samples. These are six and 95 public samples
  including synchronization. A discarded byte may have committed RX.
  Require DONE and HALT before using RX.
- Compare every program under that same policy. Record the tighter
  measured limits separately. Keep a failing image, an off-by-one
  input, a hidden fault that can pass an ordinary probe and a positive
  witness for each guarantee. Use a finite state exploration closed
  under all inputs, an RTL check of its abstraction, the historical
  public probes and functional gate replays.

These are digital bounds. There is no pad delay, electrical margin
or general interoperability claim. Leave the physical design and
the G29/G31 exact-timing selector unchanged.
