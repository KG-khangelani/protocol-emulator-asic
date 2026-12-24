# Resident I/O on the frozen 0x22

Prospective contract, 20 December 2026. Base revision `1f17356`.
The [v0.2 inventory](../research/v1-capability-inventory.md) groups recurring
events with continuous storage in W17 and treats T3 as excluding W20.
Test those inferences separately from the instructions they describe.
Keep all historical evidence and the v2 hardware deferral intact.

## Common experiment

Use the [G3 assembler and public load protocol](g3-program-toolchain.md),
128 words, no new opcodes, helpers or RTL edits. Read every byte back,
commit the length, initialize TX slots and flush idle inputs on two disabled
clocks. Isolate external drivers during the load. Run continuously enabled
with the loader off. The exception is the explicitly marked host restart
control. Reset releases outputs and invalidates the program. Use the
[two-stage sampling convention](m1-input-wait.md) and count rising edges.
All times in ns assume a 20 ns tick. No analog, metastability, physical
frequency, field deployment or additional storage claim follows.

Use independent wire expectations. Compare public traces on Icarus RTL,
Verilator RTL and the retained functional gate netlist with checked SRAM
models. Separate large single-backend sweeps from the shared replay set.
Report counterexamples, instruction counts and resource assumptions.
Verify all 20 production inputs before and after testing.

## G15. Does sticky HALT imply single-event operation?

Preserve the detector's seven-clock exposure, two-clock latch and
three-clock timeout alarm. Exercise a second workload with a different
response. Run well beyond 255 events with no service. Require a sampled
return to inactive after the response before admitting another event.
Specify a stuck-input policy. Deliberately send pulses during service,
move the next event across the acceptance boundary, hold the input
asserted, leave it quiet past a wait timeout and reset during an output.
Score exact position, width and direction of every output. Compare against
the original single-shot program and one resident host write, charging
the service edge and its side effects.

## G16. Does T3 imply the W20 impossibility?

Use the [E0072 comparison](../../test/test_pareto_spi_ext_public.py)
workload. Pins 0–2 carry SCK, MOSI and active-low CS. Pin 3 carries MISO
and pins 5:4 carry status. Serve one MSB-first Mode-0 byte at a nominal
16 core ticks per half period, with arbitrary TX0 and MOSI, no additional
pin, no host rescue and no dependence on pad feedback. Exercise all
65,536 byte pairs. Test variable intervals, every abort bit with SCK
parked both ways, a fresh complete byte after deselection, and a missing
edge at every phase. Aim for at most six ticks to release on abort and
under 100 ticks to halt released on a selected stall. Check setup and
hold at the requester. Report which clock schedules are admitted and
which fail. The E0056 two-command, wide-clock contract is a different test.
Never accept a raw RX commit alone as successful completion.

## G17. Can the PC replace some data processing and buffering?

Compute a configurable predicate over serial data as it arrives. Start
with parity and a different decision function. Compare against direct
byte arithmetic on all input values. Require equal sample times on both
branches, stop-bit validation, consecutive frames beyond 255 and
repeatable output markers. Bound memory, reject excess code, measure
timing limits and distinguish online decisions from retaining the bytes.
Report any minimality result only for its declared instruction grammar.

## G18. What is the physical cost of the data path?

Added after the first RTL and symbolic probes, during the route. Regenerate
the archived E0072 five-opcode experiment, verify its source digest and keep
it isolated under `build/`. Use E0075's exact flow, footprint and memory.
Report the actual physical check outcomes and omissions. Compare routed cell
area, wire length, sequential cells, hold and setup at all three corners.
Require exact public trace agreement on G15 and G17 before claiming gate
function. Check whether changing payloads alone can change observable
outputs, including a control on production. These are bounds for named
implementations. Leave six-opcode designs and the global minimum open.
