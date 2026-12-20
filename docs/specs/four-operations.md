# G24 and G25. How many operations does the target actually need?

Prospective contract, 20 December 2026. [G18](resident-io.md) removed
all data movement from its five-opcode design. Operation count and
retained capabilities can vary independently. Test a different subset.

## G24. A finite minimization problem

Count the nine [v1 operation classes](od128-isa-reference-v1.json) used
by E0072. A subset keeps the original behavior of every included class.
Count SET, WAIT, WAIT_PIN, LOOP, HALT, SHIFT_STEP, SHIFT_BURST, DRIVE
and SAMPLE individually. Count each operation once regardless of operand
choices. Timeout skip and timeout jump are both forms of WAIT_PIN.
Do not add instructions, repurpose reserved bits or give the peer access
to a private signal.

Use the [G16 Mode-0 target](resident-io.md) with these fixed observations.

- Start from an external reset, normal public load and readback, and
  two disabled idle flushes. An enabled run has no host intervention.
  The program is identical for every TX0 and incoming byte. The receive
  register is initially invalid. No hidden wiring or additional input.
- Establish the two previously released status outputs together on
  the first execution tick. Stay ready with CS high for the five idle
  ticks in the matched fixture. Require a response dependent on CS.
  Use the same exact MISO value and enable trace, DONE, STALL, HALT,
  valid, received data and warm restart as E0091.
- Allow every one of the 16 half-periods to be 15 or 16 clocks, selected
  independently. The requester holds MOSI for the entire bit. Receive at
  any valid instant inside that interval. Check a response time of four
  ticks to the first bit, at most six to release after an abort, and
  under 100 to stop on a selected stall. Probe timing, early data motion,
  raw receive validity and the possibility of a failed transaction.
- Exercise the E0091 331-case comparison, an all-byte sweep, every
  half-period schedule and an engine-level symbolic product. Include
  the most revealing counterexample. Demand a construction on frozen
  production RTL and functional gates. Enumerate all 512 subsets. Supply
  machine checks for the necessary properties used to exclude smaller
  subsets, including controls on their premises.
- Test reuse on autonomous events and an independent serial application.
  Account for any extra wire or held-level assumption. No claim of
  equivalence to every original family or to a different instruction set.

Candidate construction. Keep SET, WAIT_PIN, SHIFT_STEP and HALT. Replace
a long fixed delay in the middle of a byte by waiting for CS to rise
and using timeout skip for the normal path. A second CS observation
takes the exceptional timeout jump, clearing the shift as intended.
Unroll the eight bits. Test whether simultaneous transmit and receive
is sufficient under the stated data-hold contract.

## G25. Physical price of the subset

Use only disposable copies under `build/` to disable the five unused
decoders. Mask out every excluded operation, including timed bursts
with bit 21 set. Excluded operations at a valid RUN fetch must fault.
Keep the existing [reset, enable and terminal rules](m1-execution-contract.md),
[pin sampling](m1-input-wait.md), [shift action](k-shift-8.md) and
[SRAM integration](g2-sram-production-integration.md). Do not modify
the locked sources, loader, SRAM, timing constraints, interface or
production identity. This is a subtractive comparison on v1. No v2
feature, release or submission change.

Prove the projection onto allowed instructions. Exercise actual public
loading, results and an excluded instruction. Use the [G18](resident-io.md)
die and local flow, report all completed routes including failures,
recheck per-pin electrical rules and compare the routed netlist to the
isolated RTL with a negative control. Price standard cells, sequential
cells, macro and wiring separately. This tests the cost of one implementation.
Only operation count under the stated contract can be minimal here.
