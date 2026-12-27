# Frame unit prototype: USB and Ethernet help in hardware

[Specification](../../docs/specs/frame-unit.md). Interface ID 0x23. The chip in `src/` is the
[two-channel version](../two_channel/README.md), 0x24. It is made from the sources here, so a change here changes it
too. Commit `54b424a` holds 0x23 as a complete entry with its own passing build.

```sh
python test/test_frame_unit.py                     # needs Verilator, about 90 s
python -m experiments.frame_unit.usb               # USB reset, descriptor and address
python -m experiments.frame_unit.ethernet          # frames in both directions
# A local layout needs Docker, the pinned PDK and the copy made by tools/use_0x22.py
python -m experiments.frame_unit.route --out build/routed_pareto/frame-new
```

## Measured in simulation, 25 December 2026

- **USB**: the first version, 77 program words, answered the first part of enumeration: reset, device descriptor in
  8-byte packets, NAKs, a lost ACK, SET_ADDRESS and the new address. Replies start 2.35…2.43
  bit times after a packet; USB allows 2…6.5. Passes at ±1.5% rate with
  ±3 clocks of edge jitter. A flipped cell at each tested position of a
  token or data packet never caused a reply or a delivery.
- **Ethernet**: the first version, 12 program words, sent and received 60- and 1,514-byte
  frames at once, at ±100 ppm. Corrupted frames show a bad CRC.
- **Existing programs**: 22 v1 programs match the v1 Python model on
  every clock, for 3 seeds of 15,000 clocks each.

Ethernet runs that passed, each a 60- and a 1,514-byte frame at +100 or −100 ppm
with uniform random jitter on every edge. A 10BASE-T receiver must accept
±13.5 ns, according to the
[UNH-IOL test suite](https://www.iol.unh.edu/sites/default/files/testsuites/ethernet/CL14_MAU/10BASE-Te_MAU_Test_Suite_v1.1.pdf)
(test 14.2.2, citing 802.3 clause 14.3.1.3.1).

| Jitter | ±8 ns | ±10 ns | ±12 ns | ±13.5 ns | ±15 ns |
|---|---|---|---|---|---|
| Sampling once per clock (first version) | 24/24 | 24/24 | 142/144 | 139/144 | 4/24 |
| Sampling on both clock edges (now) | 24/24 | 24/24 | 24/24 | 24/24 | 24/24 |

## First trial layout (old) at 16.666 ns, 25 December 2026

This layout has the first receiver. One run of `route.py` with the pinned flow, on the official 8×4 outline.

| Check | Result |
|---|---|
| Worst setup slack, slow corner | +0.096 ns |
| Worst hold slack, fast corner | +0.120 ns |
| Routing, KLayout DRC, LVS, antenna | 0 violations each |
| Slew limit, slow corner | **9 violations**, up to 23 ps, all at SRAM inputs |
| Capacitance limit | **4 violations**, up to 21 fF, all at SRAM outputs |
| Fanout guideline | 10 over |
| Area | 159,518 µm² cells + 49,489 µm² SRAM, 17.3% of the core (the 0x22 chip uses 9.17%) |

This is a trial, not signoff: the electrical violations are open and the
setup margin is thin. The slowest path runs from the SRAM output through
instruction decode and back to the SRAM. GDS SHA-256 starts `85e03d16`.

## After the review, 25 December 2026

Two independent reviews found about 30 weaknesses in the first version: packets
refused after a stretched last bit, frames joined after a queue overflow,
an endpoint that stopped answering after some retries, stale replies after a
new set-up, and gaps in the checks. The hardware, both programs and the
checks were changed, and each finding has its own test.

- 37 tests pass in Verilator. The last one, added on 26 December, reads a configuration
  descriptor and selects the configuration. The USB program is now 123 words, the Ethernet program 22.
- Four recorded cases (223,243 clocks) give the same pins in Icarus with the vendor SRAM model.
- Five proofs pass: v1 engine equivalence, store, data registers, frame
  unit rules and new instructions. They cover control and queue accounting.
- 57 deliberate faults were put into the hardware, one at a time. The first
  run found 51. Six needed new tests, which now find them. A fault counts as
  found only if a test fails or a proof gives a counterexample.
- Only simulation covers clock recovery, line timing and what the two programs do.

## Layout of the final design, 25 December 2026

Official build [51836779007](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51836779007)
of commit `315b16b`, with the pinned Tiny Tapeout flow. Placement and routing aim at
15 ns; the numbers are for the real 60 MHz clock (16.666 ns).

| Check | Result |
|---|---|
| Worst setup slack, slow corner | +2.424 ns |
| Worst hold slack, fast corner | +0.071 ns |
| Slew, capacitance, fanout | 0 violations in all three corners |
| Routing, KLayout DRC, LVS, antenna, power grid | 0 violations each |
| Area | 18.4% of the core |
| Gate-level replay, zero delay | 4 cases, 223,243 clocks, 0 mismatches |
| Tiny Tapeout precheck, pinned and current versions | Passed |

It took six layouts. The step in `relief.tcl` adds 675 buffers on the
SRAM pins and long wires. GDS SHA-256 starts `41ba5dd1`. A local run of the same
commit gave the same numbers; its GDS (`d59c3eb7`) differs only in timestamps.

The [build of the 0x23 fallback commit](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51965859795) `54b424a` on 26 December gave the same numbers and the same layout
apart from timestamps. Its GDS SHA-256 starts `4f79bd71`.

## Not done

The candidate has not run on silicon. On 26 December it [ran on two FPGA
boards](../../evidence/E0133-frame-board/README.md) at 12 MHz: USB at its real rate,
Ethernet framing at one fifth of its rate. The USB and Ethernet
peers were written for this experiment and are not a certified test suite.
