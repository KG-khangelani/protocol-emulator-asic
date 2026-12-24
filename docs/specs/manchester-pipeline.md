# G21–G22. Can a different schedule reach 10 Mbit/s?

Prospective test, 20 December 2026. [E0076](../../evidence/E0076-z3-temporal-compiler/README.md)
constrains a single-pin self-sensing transmit kernel. Its minimum half-bit
time is five core clocks. The [G7 inventory](../research/v1-capability-inventory.md)
extends that bound to W15. Test a change in the number of driven pins
before drawing an ISA-wide conclusion.

## G21. Pipeline an unmodified TX0 byte

- Keep the 128-word store, production inputs and one dynamic, unencoded
  TX0 byte. No host service during emission, no dependence on TX1, no
  external encoder. Charge one extra output whose digital value returns
  through the ordinary input synchronizer. Keep the corresponding RX pin
  released. Check whether the design also fits the seven-opcode subset.
- Pipeline the next bit while driving the current Manchester symbol. Use
  exactly three clocks per half. Match E0071's G.E. Thomas convention,
  leading idle, first two bits, MSB-first order and trailer. Also test
  the Ethernet convention with a seven-octet preamble, SFD and a first
  arbitrary octet, LSB first. All 256 bytes must have the same launch
  edge, every midpoint must invert and the output must release.
- Probe missing, delayed and incorrect pad feedback. A three-tick half
  gives 8⅓ Mbit/s at the 50 MHz target. Reaching 10 Mbit/s takes a
  **hypothetical 60 MHz** clock. Recheck the production extracted netlist
  at that period under the existing port constraints and separate any
  block estimate from the missing pad path. Do not edit the constraints.

## G22. Test a complete digital frame

Independently of arbitrary-byte throughput, try to encode a 64-octet
Ethernet test frame including FCS plus the eight-octet synchronization
prefix. Use a locally administered unicast source, a broadcast destination,
an experimental EtherType and 46 data bytes. Allow known payload structure,
literal loops and the two TX slots. Charge program size, direction, loader
work and any precomputation. Recover every octet from the wire and verify
FCS with a second algorithm. Reject non-fitting images. Report exactly
which inputs can change without replacing instructions.

These are digital waveforms. No differential PHY, magnetics, link pulses,
MAC service, collision detection, interoperability or wire-rate frame
stream is assumed. No traffic leaves the simulators.

[Microchip AN1120](https://www.microchip.com/content/dam/mchp/documents/OTH/ApplicationNotes/ApplicationNotes/01120a.pdf#page=14)
describes the Manchester convention and fields. [RFC 9542 §3](https://www.rfc-editor.org/rfc/rfc9542.html#section-3)
identifies the local experimental EtherTypes.
