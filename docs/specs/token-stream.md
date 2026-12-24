# G19. Streaming token checks on a control-only machine

20 December 2026. This follow-up targets the *individual operations* in
[W16](../research/v1-capability-inventory.md). A bit-stuffing rule and a
polynomial recurrence are finite-state computations. Can either fit in the
existing 128-word machine with only timed GPIO instructions? Can they be
composed? Explicitly charge every copy of the core and every sideband.

## Tests to run before drawing conclusions

- Accept a stream of strobed bits without a prior truth table of allowed
  messages. Preserve state across arbitrary prefixes. Start from all ones
  and check the USB token CRC-5 residue. Compare all 65,536 possible
  16-bit fields with a separate polynomial division oracle. Check the
  published address, endpoint and SOF examples. Try a short message with
  the same residue to expose any missing length check.
- On a separate program, sample a digital low-speed OUT packet. Use
  independent J and K inputs, include SYNC and PID, handle a run of six
  ones across the PID boundary and a stuffed bit at the end. Forward
  the recovered field on two digital outputs. Test missing transitions,
  invalid states, framing and clock drift. Measure the actual clock grid.
- Check any composition at the public pins of real production modules.
  Use distinct program stores, loader readback, two-stage synchronization,
  no host service during a packet and a common ideal 50 MHz target clock.
  Include the actual verdict on errors and the prerequisites to interpret
  it. Keep isolated state-machine proofs separate from waveform evidence.
- Keep all twenty production inputs frozen. No claims for a USB PHY, bus
  compliance, enumeration, replies, CRC-16, a CAN implementation, measured
  jitter tolerance or fabricated silicon. The line fixture is synthetic.

## References

[USB-IF's CRC note, pp. 2–5](https://www.usb.org/sites/default/files/crcdes.pdf)
gives the polynomial, bit order and test vectors. Refer to the original
[USB 2.0 specification](https://www.usb.org/document-library/usb-20-specification),
§§7.1.7–7.1.9 and §§8.2–8.4, for line states, NRZI coding, stuffing and
packet fields. Restrict the fixture to a two-cell SE0 followed by J and
exclude end dribble and hubs.
