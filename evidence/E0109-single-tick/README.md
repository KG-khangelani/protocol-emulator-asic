# E0109. A missed sample can identify the onset

20 December 2026 · [G37](../../docs/specs/single-tick.md) · [D111](../../docs/decisions/0111-count-missed-observations.md) · [Record](result.json) · [Replay](../../experiments/single_tick/README.md)

**Three synchronized copies recover the exact onset of one isolated
pulse even when it lasts only a single raw sample.** The earliest
qualified status read is after edge 50,000,003. A missed medium
observation gives a healthy running marker. A slow miss ends in a
distinct overflow HALT. No event gives both of these and a running
phase copy. A missing read or a fault is never a running marker.

## What determines the time

Load the three fixed images, apply one shared START and let tick zero
be the following sample. The phase image always sees the first high
sample. It reports the residue modulo 63. The other two counters check
STOP between carry instructions and retain their count on output
pins. Each blind interval lasts at most one tick. An isolated pulse
of two or more high samples always reaches both counters.

| Observation on a one-tick pulse | Onsets | Resolution |
|---|---:|---|
| Both counters hit | 49,938,113 | Intersect their intervals and select the phase |
| Medium misses | 61,699 | Identify a unique medium gap inside the slow interval by phase |
| Slow misses | 188 | Identify a unique slow gap by medium code and phase |
| Both miss | 0 | Reject the impossible tuple |

The [certificate](../../experiments/single_tick/certificate.py)
checks the 855,484 joint intervals and both detection outcomes for
the gaps. It finds 50,061,887 distinct nonempty tuples across all
durations. The phase, medium and slow images use 127, 97 and 128 words
and zero, three and six count pins respectively. Their public loaders
cost 2,936 clocks in total. The 11,264 single-bit firmware mutations
were rejected after rebuilding the binary digest.

## Lower bound and its limit

Let H be the reachable HALT addresses, I the other reachable words.
The [local successor proof](../../experiments/single_tick/successors.sv)
limits distinct non-self successors to two for the allowed instruction
forms. Reaching all nodes from one start requires H + I − 1 ≤ 2I.
With H + I ≤ 128 this gives at most 64 HALT addresses. At most six
fixed binary count pins remain after START and STOP. One undifferentiated
running marker gives at most 4,097 outcomes per copy. Two copies have
at most 16,785,409 joint outcomes. Three are necessary for the required
50,000,001, which include absence.

The nine-pin result is tight for the [G35
layouts](../../experiments/interleaved/README.md), whose eight-pin
upper bound is 44,915,200. [E0110](../E0110-eight-pins/README.md)
uses a different layout. Altering the readout or allowing a different
word grammar changes the counting argument.

## What actually ran

Both local induction checks passed. The timeout-priority and
successor controls failed at steps 4 and 2. Nine short public trials
ran for 72,450 bank clocks per backend on Icarus RTL, Verilator RTL
and submitted functional gates. Verilator also ran four complete
deadline trials totalling 200,004,340 bank clocks at three copies
per clock. These distinguish the last tick, a medium miss, a slow
miss and a genuinely quiet bank. The shared G37/G38 replay runner
reproduced the initial G37 stimulus hashes and every backend result.

An earlier development test assumed one high sample even for a
multi-sample control. It predicted the wrong HALT edge and stopped.
The retained check uses the supplied duration. Short running prefixes
alone give no qualified result. The pulse pair at 2,223 and 2,286
aliases 2,286 alone. Sampling only the phase copy one tick late
at 17 reports 18. Reject any application that depends on detecting
such violations from the terminal codes alone.

The claims assume one shared clock, identical digital events, enabled
execution, sufficient pin feedback and a known read deadline. They
leave inter-chip skew, signal integrity and clock accuracy open.
