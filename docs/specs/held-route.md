# G42. What does a five-class controller with a preserving branch cost?

20 December 2026. Price a disposable implementation of the E0072
shift-preserving branch with SET, LOOP, HALT, WAIT_PIN and SHIFT_STEP.
Use the [E0108 comparison](constant-state.md) and the full E0072 engine
from [E0096](route-repairs.md). Keep the production profile, public
interface, loader, synchronizers and memory unchanged. The additional
WAIT_PIN encoding is reserved on the production chip.

## Functional boundary

After synchronous reset, compare arbitrary instruction words, fetch
validity, reset, enable, pin samples and both transmit payloads. Retain
E0072 behavior on every allowed encoding, including timed input waits,
ordinary timeout jumps and loop exits that preserve a partial shift.
Require fault on every other valid RUN issue. In particular bit 21 of
a serial word cannot alias a burst to a manual step. Exercise both
timeout paths, a completed transfer, and the fault behavior. Delete
the period register only if the reduced decoder proves it stays zero.
Challenge the proof with a changed decoder and a destructive jump.

Retain SET with zero reserved bits, canonical HALT and LOOP with a
nonempty body and its reserved bits clear. Retain manual SHIFT_STEP
with distinct TX and RX indices, bits 21 through 2 clear, either bit
order and the existing payload and drive options. For WAIT_PIN, keep
the original destination restriction when bit 24 is clear. With bit 24
set, timeout jumps to the encoded byte address and unwinds the loop.
Bit 25 then chooses whether a partial shift survives. Keep all dynamic
fetch, loop, step-configuration and fault checks. Reset and stalls
follow the full E0072 machine.

Use the same SPI contracts as [G40](spi-window.md) and
[G41](spi-ceiling.md) on their respective traces. In particular the
two synchronizer stages, request data validity, continuous enable and
external selection assumptions still apply. Replay the failing controls
with the recorded outcomes. A replay pass on a control confirms the
observed failure.

## Matched physical comparison

Use the same 8×4 die, SRAM placement, 20 ns period, Metal4 ceiling,
flow versions, electrical limits and post-route checks as E0108.
Retain every completed route, including violations. Distinguish an
incomplete staging or tool run from a measured layout. Run separate
lint on the generated RTL. Require the nine native SRAM buffers and
bind any later buffering to its audited input and actual connections.

Check the passing netlist against the exact staged engine and system.
Require an inverter substitution to be detected. Use common SRAM
read data and compare the memory inputs and public pins. Replay
the preserving-branch programs and earlier compatible four-class
fixtures from the public loader at the RTL and gate boundaries.
Retain hashes for the programs, traces, design and solver inputs.
Reconstruct the reported measures from compact evidence offline.

Report cell area, fixed memory and die, state, wire length, three-corner
slacks, violations and omitted checks. Compare with both reduced E0108
implementations and the closed E0096 extension. These changes combine
decoder, state and routing effects. Leave the marginal cost of a single
instruction, optimal layouts, actual clock limits and silicon behavior open.
