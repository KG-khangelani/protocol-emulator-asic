# G20. One-engine digital response to IN

Prospective test, 20 December 2026. G19 uses three configured engines to
check *arbitrary* fields. A given endpoint expects one device address and
endpoint number. Specialize those constants at assembly time. Can one
frozen chip recognize the resulting digital IN token and turn the bus
around in time to transmit a NAK, including after unrelated traffic?

## Acceptance

- Retain the 128-word limit and 20 locked files. Use one store, one
  engine, two shared logical pins (bit 0 K, bit 1 J, both low SE0), and
  no extra framing or decoded input. Model a 50 MHz clock with a
  two-stage input synchronizer. Host and target each own the pair
  exclusively during transmission. A released pair reads J. Apply idle
  for at least 260 ticks between transactions, including after an
  unrelated packet. Require the peer to stay released for a reply.
- Generate an image for each of the 2,048 encoded address and endpoint
  pairs. This range is an encoding test. It does not make all pairs legal
  configurations for a low-speed function. Inspect both line bits in every
  token cell. Include stuffed bits, error controls, all five CRC bits and
  a two-cell SE0 with return to J. Omit hub dribble and analog jitter.
  Quantize a clean ideal waveform to integer ticks. Test periods from
  197/6 to 203/6 clocks inclusive with arbitrary initial fractional phase.
- For an addressed token, require the first driven K between 2 and 6.5
  nominal bit times after the peer's SE0-to-J transition. Check the full
  handshake at the shared pins, its phase error, two SE0 cells, driven J,
  release and rearm. For any clean unrelated IN token or incorrect CRC
  require no drive. Exercise mixed streams without host restarts.
- Distinguish exhaustive tests on a fixed image, the complete space of
  generated programs, static timing arguments, gate traces and failure
  controls. Probe outside the contract. State what a mismatched line sample,
  a shorter gap or a collision can do. Make no claim of physical USB
  attachment, bus compliance, a transceiver, address assignment, enumeration,
  live data service or fabricated-silicon behavior.

[USB 2.0](https://www.usb.org/document-library/usb-20-specification)
§§7.1.7–7.1.9, 7.1.18.1, 8.3–8.5 give the digital conventions, response
window and handshake semantics. Use the [USB-IF CRC examples](https://www.usb.org/sites/default/files/crcdes.pdf)
as a cross-check. Keep single-address recognition separate from G19's
online CRC computation.
