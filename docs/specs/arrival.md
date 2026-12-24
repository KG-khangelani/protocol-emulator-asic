# G33 and G34. What event timing information survives on frozen v1?

Prospective follow-up, 20 December 2026. The
[v2 RFC](../research/v2-evolution-rfc.md) identified the absence of a
readable monotonic cycle counter. Test a narrower question. After a
single load, can an external observer recover the time of an arrival
**without timing any transition** and without reading the device until
the measurement is over?

Use rising START and STOP, a common core clock, digital events satisfying
setup at the input samples, continuously enabled engines, two-stage
input synchronization and fixed loaded programs. Let tick 0 be the
first sample after the START sample. Cover 0 through 49,999,999
inclusive. This is one nominal second at a 50 MHz target. Pin periods,
absolute clock accuracy, simultaneous capture at several chips, analog
feedback, routing between devices, a time standard and UTC are all
outside this test.

## G33. One engine

- Use the public PC after HALT as a stable code. Test consecutive
  WAIT_PIN windows against a one-wait baseline. Include an early and
  late sample, a missing pulse and a one-tick pulse straddling a boundary.
- Consider driving up to six outputs and reading them back on their own
  inputs. Price the pins, required latency, and loss of coverage during
  counter updates. No additional memory, code change after the start,
  hardware counter, host clock or uncharged sensor. Require an explicit
  overflow result and an unambiguous interval for every in-range tick
  if STOP remains high long enough.
- Derive the partition from the actual instructions. Verify against an
  independent oracle, RTL and submitted functional gates, including
  carry, boundary, readback and sensitivity controls. Distinguish a
  long executed run from enumerating short representatives.

## G34. Exact relative tick

- Test whether three independently loaded copies can recover one of
  50 million ticks. Use a fast cyclic phase, a repeating medium interval
  code, and a slower interval code. All observe the same two input
  histories. Charge every engine, output readback and host calculation.
  Also price a solution without any driven feedback pins.
- Require an independently checkable uniqueness argument over the full
  integer horizon, counterexamples for lost assumptions and an executable
  decoder. Include an end-to-end one-second RTL run and shorter gate
  checks. Show the minimum asserted duration the construction relies on.
  Deliberately offset the sampled clock or STOP by one tick and check
  whether the decoder can silently return an incorrect result.
- A result is one capture after a known start. A halted engine cannot
  capture an event stream without restarting. Retain the original
  negative conclusion for a free-running on-chip UTC clock, general
  timestamps, and buffered logging. No die area or silicon feasibility
  is claimed for combinations of engines.
