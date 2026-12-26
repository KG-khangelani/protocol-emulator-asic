<!-- Modified from the template test instructions, 2026-09-22. -->
# Tests

Tests of the chip in `src/`, 0x24, are the sixteen files `test_two_channel*.py`, 514 tests. They need
Verilator. Run one from the repository root, for example `python test/test_two_channel_usb.py`, or all with
`make test`. [What they cover](../experiments/two_channel/README.md#checks). `test_entry.py` checks that the
chip files are complete and match their sources, and `test_frame_unit.py` belongs to the version before, 0x23.

The rest of this page is about the earlier chips. Run its commands in the copy made by
`python tools/use_0x22.py --out build/0x22`.

## GPIO regression

Run `./tools/workbench.ps1 Test` from the repository root for Icarus, or
`./tools/workbench.ps1 TestVerilator` for the independent Verilator path. The
locked workbench supplies both simulators. Tests use pin observations, never
internal DUT state.

First-time waveform readers can run `./tools/workbench.ps1 LearnWaveform`. It
reruns the Icarus cases as readable VCD, validates all rising-edge transitions,
checks that an intentionally corrupted edge is rejected, and prints selected
events as a table. This is a teaching view of the same finite simulation, not a
third simulator or a physical result.

- `reset_wrap_hold_and_resume`: reset priority, two wraps, pause and resume.
- `seeded_control_and_input_noise`: 1,024 cycles, seed 20260922, sampled control
  variations and between-edge input/control perturbations.

The specification is `../docs/specs/m0-gpio.md`. The full Icarus regression
writes `results.xml` and `tb.fst`; the GL-shaped harness smoke writes
`results-gl-harness.xml` and `tb-gl-harness.fst`; Verilator writes
`results-verilator.xml`; the learning command
writes `../build/m0-learning.vcd` and `results-learning.xml`. Full waveforms can
be opened using GTKWave or Surfer. Verilator is explicitly given `--timing` so
it implements the testbench's delays instead of guessing. The official CMOS5L
`gl_test` action supplies the gate-level netlist and PDK environment and runs
the same harness using `make GATES=yes`.

`make test` checkpoints the full Icarus waveform and JUnit checksums before it
runs the 11 ns GL-shaped smoke, then fails if either full-regression artifact was
overwritten or if a retained label points to the wrong test module. The
resulting `../build/waveform-provenance.json` records both distinct paths and
checksums. This protects evidence identity; it does not turn the GL-shaped RTL
smoke into generated-netlist or physical evidence.

The gate-level source order is intentional: the I/O model is followed by
`sg13cmos5l_udp.v`, then `sg13cmos5l_stdcell.v`, and finally the generated
netlist. The UDP file defines low-level sequential truth tables such as
`ihp_dff_r` that are instantiated by the standard-cell model. Omitting it makes
Icarus stop during elaboration before any cocotb test can run.

If running gate-level tests locally, use the current unpowered IHP netlist
path documented by the official hardening guide and provide `PDK_ROOT`.
See `../docs/toolchain.md`. Zero-delay gate-level tests do not validate SDF timing.

The current M1 regression also exercises public program reload/readback,
bounded input wait, K-INPUT-WAIT, K-BOUNDED-LOOP and K-SHIFT-8. The shift test
loads the same three-word LOOP/SHIFT_STEP/HALT kernel for both bit orders,
accounts for the two-stage synchronized RX path, checks all eight TX bits and
directions, reads back the completed RX byte, and checks reserved/read-only/data
register behavior, including immediate RX visibility before a HALT edge.
Direct-engine traces match the semantic model in both orders and with SET/WAIT
interleaved between shift steps; adversarial cases cover HALT after seven bits,
disable freeze, equal pins, reserved bits, configuration changes and
active-transfer reset.
The UART-TX candidate loads an eight-word SET/WAIT/LOOP/SHIFT_BURST program,
reads back both payload slots and every program byte, and compares pin 0 against
a frame-only oracle. Both simulators cover every byte in each slot at legal
period two and retained pairs `00/ff`, `55/aa`, `aa/55`, and `ff/00` at the
exact 434-edge period. Malformed periods/reserved bits, disable mid-burst and
reset mid-burst are separate adversarial cases.
This is finite RTL simulation; the GL-shaped smoke is still not a generated
gate-netlist result.
