# Host restart: rearm timing control

Run `python -B -m experiments.event_program.host_restart_gap` from the
repository root. This is an isolated follow-up, with no edits to production RTL.
It compares Python and Node on 192 traces (96 runtime edges each): two fixtures,
three host write placements, a single-event control, a restart with no second
event, and a sweep of 1-, 2- and 5-edge input pulses starting 1–10 edges after
the write. The detector's second readout pulse keeps the original relative timing.
An exact match requires the original first event and a second set of pulses with
the same latency and width, measured relative to each input event.

| Fixture | Write edge | Exact input offsets after write | Negative control |
|---|---|---|---|
| Detector | 19, 20 or 21 | 1–7; 8–10 missed | No second exposure/latch without a second event |
| Primary feed | 7 | None | An extra one-edge primary marker starts at 9 even without a second event |
| Primary feed | 8 or 9 | 1–3; 4–10 missed | No extra primary marker without a second event |

The edge-7 feed result is consistent with sampling residual input state. It also
shows why counting two markers does not prove both events were observed. The
original edge-30 restart and its two post-write quiet edges are unaffected.
For an autonomous candidate, run a no-event negative control and deliberately
move the second event across the full acceptance boundary. Compare exact phase,
not just output count, and distinguish the feed's primary output from its
programmed timeout fallback. A longer gap is not automatically better: these
resident programs have finite WAIT_PIN timeouts after the host starts them.
Before using the new windows as hardware limits, independently replay them
against RTL, including input synchronization. No electrical, production-speed,
continuous-streaming or silicon conclusions are claimed.
