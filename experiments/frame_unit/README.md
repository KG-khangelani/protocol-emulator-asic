# Frame unit prototype: USB and Ethernet help in hardware

[Specification](../../docs/specs/frame-unit.md). The submitted chip is not
changed. This is a candidate with interface ID 0x23.

```sh
python test/test_frame_unit.py                     # needs Verilator, about 40 s
python -m experiments.frame_unit.usb               # one full USB set-up
python -m experiments.frame_unit.ethernet          # frames in both directions
python -m experiments.frame_unit.route --out build/routed_pareto/frame-new   # Docker and the pinned PDK
```

## Measured in simulation, 25 December 2026

- **USB**: 77 program words answer a full set-up: reset, descriptor in
  8-byte packets, NAKs, a lost ACK, SET_ADDRESS and the new address. Replies start 2.35…2.43
  bit times after a packet; USB allows 2…6.5. Passes at ±1.5% rate with
  ±3 clocks of edge jitter. A flipped cell at each tested position of a
  token or data packet never caused a reply or a delivery.
- **Ethernet**: 12 program words send and receive 60- and 1,514-byte
  frames at once, at ±100 ppm. Corrupted frames show a bad CRC.
- **Existing programs**: 20 v1 programs match the v1 Python model on
  every clock, for 3 seeds of 15,000 clocks each.

Ethernet runs that passed, each a 60- and a 1,514-byte frame at +100 or −100 ppm
with uniform random jitter on every edge:

| Jitter | ±8 ns | ±10 ns | ±12 ns | ±13.5 ns | ±15 ns |
|---|---|---|---|---|---|
| Passed | 24/24 | 24/24 | 142/144 | 139/144 | 4/24 |

**Limit**: a 10BASE-T receiver must accept ±13.5 ns, according to the
[UNH-IOL test suite](https://www.iol.unh.edu/sites/default/files/testsuites/ethernet/CL14_MAU/10BASE-Te_MAU_Test_Suite_v1.1.pdf)
(test 14.2.2, citing 802.3 clause 14.3.1.3.1). This receiver does not
always meet that. A small model of the tracker suggests that sampling on both clock edges is enough: 0 of 300 random frames failed at ±13.5 ns, against 7 of 300 now. It is not built yet.

## Not done

The SRAM here is a functional stand-in, not the vendor model. There is no
formal proof, gate-level run, mutation test, second simulator or hardware
test of this candidate. The USB and Ethernet peers were written for this
experiment and are not a certified test suite.
