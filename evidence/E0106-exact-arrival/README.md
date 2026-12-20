# E0106. Decode one relative tick from synchronized halted programs

20 December 2026 · [G34 contract](../../docs/specs/arrival.md) · [Record](result.json) ·
[Decoder](../../experiments/arrival/exact.py) ·
[Reproduce](../../experiments/arrival/README.md#reproduce-the-checks)

**Two banks recover the relative arrival tick using only terminal
readings.** The arithmetic covers ticks 0–49,999,999. The RTL tests
include the final tick. Tick 0 is the first raw sample after START. Each copy requires
the same clock, a separate program store, continuous enable and
identical sampled START and STOP histories. The host reads the full
PC on selector `0x66` after HALT and decodes the result.

| Bank | Loaded words | Load edges | Full PC reads | Feedback pins | Minimum STOP samples |
|---|---:|---:|---:|---:|---:|
| Three copies | 294 | 2,458 | 3 | 10 | 8 |
| Five copies | 505 | 4,220 | 5 | 0 | 1 |

The costs sum individual loads even when the bench loads in parallel.
Every copy also uses two event inputs. The host needs no edge timer
or access between START and STOP.

## Three copies

The [binary checker](../../experiments/arrival/certificate.py) maps
each terminal code to an interval of possible onsets, including
arrivals during a count update. The phase copy reports one residue
modulo 63. The other two use five count pins each, returned to their
inputs as registered digital levels.

| Copy | Words | Load edges | Interval width | Span in ticks |
|---|---:|---:|---:|---:|
| Phase | 127 | 1,058 | 1 | 63, repeating |
| Medium | 84 | 704 | 55–62 | 56,446, repeating |
| Slow | 83 | 696 | 56,376–56,383 | 57,729,143, finite |

A slow interval can meet at most one copy of the reported medium
interval. The number of possible integer offsets is at most
`56,383 + 62 − 1 = 56,444`, less than the 56,446-tick repeat period.
The overlap spans at most 62 ticks, so at most one has the measured
phase modulo 63. The [interval walk](../../experiments/arrival/exact.py)
checks the entire horizon in 907,930 overlaps and all 3,969 combinations
of starting phase and offset. Omitting the phase, medium or slow read
makes tick zero indistinguishable from 1, 63 or 56,448 respectively.

## Five copies

Each cyclic ladder observes STOP every tick. The periods 63, 62, 61,
59 and 5 are pairwise coprime. The decoder starts with the first
residue and adds multiples of the accumulated period to satisfy each
successive residue while preserving all earlier ones. The joint period
is 70,288,470 ticks. The 250 digit checks verify that every residue
has a unique next digit at each stage. Dropping any one copy makes
the remaining period shorter than 50 million ticks. The full joint
period aliases tick zero outside the declared horizon.

## Checks and failure cases

The [local engine and synchronizer rules](../../experiments/arrival/rules.sv)
passed induction at depth 5 under the four issued instruction forms
used by these programs. Five covers reached steps 3, 4, 4, 4 and 5.
A deliberately incorrect final-sample priority failed at step 4.
The arithmetic argument supplies uniqueness. The solver checks local
transitions, with public loading and readback tested separately.

The [bench](../../experiments/arrival/arrival.sv) runs the two banks
together, including separate copies of the same 63-phase image.
Six short trials used 175,992 common clocks across eight instances
on each of Icarus RTL, Verilator RTL and submitted functional gates,
for 1,407,936 device edges per backend. A seven-sample pulse beginning at 56,439
left the medium copy waiting until after the pulse ended. Eight samples
included its next observation at 56,446. Delaying only the 63-phase
copy from 17 to 18 silently returned 18 on three copies and 12,272,607
on five. Both are internally consistent codes.

The long Verilator RTL trial used 50,001,098 common clocks, including
loading and inspection. Both banks returned 49,999,999. The three-copy
PC and count readings were `(100, 0), (63, 25), (64, 27)`. The five
PCs were `100, 76, 16, 74, 10`.

These designs capture one event after a known start. Cyclic copies
can wait indefinitely for an absent pulse. The horizon must be imposed
externally. The experiment leaves clock accuracy, cross-device sampling,
pad feedback and physical implementation unverified.
