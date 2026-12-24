# E0111. Exact relative time on four engines with two count pins

20 December 2026 · [G39](../../docs/specs/four-capture.md) · [D113](../../docs/decisions/0113-count-engines-and-pins.md) · [Build and replay](../../experiments/four_capture/README.md) · [Campaign](result.json) · [Period check](period.json)

**Four synchronized v1 copies can distinguish every isolated pulse
onset in 50 million clocks, plus absence, with two count outputs in
total.** The fourth copy can miss the pulse. Its missed positions occur
at different triples of phase readings. A single running indication at
the deadline resolves these positions.

## Resource frontier

Use the [G38 interface](../E0110-eight-pins/README.md). Each copy starts
at a fixed word, executes SET, WAIT_PIN with explicit timeout target,
zero-count LOOP and HALT, and gives either a stopped PC and fixed
binary outputs or one healthy running marker. No timed transition,
live PC, output direction, error status, RX register, additional input
or host activity carries information. No copies communicate. The two
event inputs per copy leave at most six count pins each.

The [static successor bound](../../experiments/single_tick/successors.sv)
permits at most two non-self successors from any nonterminal word and
none from HALT. With I reachable nonterminals and H reachable HALTs,
reachability from one entry implies `H + I − 1 ≤ 2I`. Capacity adds
`H + I ≤ 128`. Therefore `H ≤ 64`, and b binary count pins give at most
`64 × 2^b + 1` terminal observations per device.

| Engines | Excluded pin budget | Largest possible product bound | Achieved count pins | Words used |
|---:|---:|---:|---:|---:|
| 2 | 12 | 16,785,409 | Impossible | — |
| 3 | 7 | 34,353,345 | [8](../E0110-eight-pins/README.md) | 383 |
| 4 | 1 | 35,426,625 | 2 | 492 |
| 5 | — | — | [0](../E0106-exact-arrival/README.md) | 505 |

These are all nondominated pairs in **copies versus fixed count
outputs**. The [certificate](../../experiments/four_capture/certificate.py)
enumerates every allocation below each achieved pin budget. All upper
bounds are below 50,000,001. Five engines already reach zero pins.
Read at or after edge 50,000,008 for all three designs. The four- and
five-engine readers permit 50,000,006, a conservative contractual limit.

This comparison omits other objectives. Each copy costs a separate
128-word store, two event inputs and the v1 control and observation
interface. Summing event inputs and count pins gives 14, 10 and 10.
By that metric the fifth copy saves no pins over four.

## Construction and falsification

The first three copies identify a residue modulo 238,266. Exactly
202,406 residues occur 210 times, the remaining 35,860 occur 209 times.
The two-bit counter wraps after 239,398 ticks. Successive candidates
differ by −1,132 ticks on that circle. The closest possible pair is
1,132 ticks apart. The widest decoded interval spans 1,130. All
2,926 translations of a possible gap by 1 through 209 phase periods
land outside the gap set. The [derivation](../../experiments/four_capture/README.md#how-four-copies-resolve-the-tick)
also explains the 53-slot minimum for this counter family.

| STOP high samples | Medium misses | Possible decoded onsets |
|---:|---:|---:|
| 1 | 2,922 | 50,000,000 |
| 2 | 2,087 | 50,000,000 |
| 3 | 1,252 | 50,000,000 |
| 4 | 417 | 50,000,000 |
| 5 or longer | 0 | 50,000,000 |

Every duration-sensitive onset was checked through saturation, for
14,610 decodes. The firmware checker rejected all 19,904 rehashed
one-bit deviations across the six unique binaries. The
[alternate image](../../experiments/four_capture/firmware.py) shortens
the first slot from 1,086 to 1,085, taking four clocks from the period.
Actual RTL then produces PC 14, count 0 at ticks 2,213 and 240,479,
with identical phase values. The original medium codes differ there.

## Independent full-model period check

The [driver](../../experiments/four_capture/period.cpp) loads each
actual top through its public loader. It visits the first eight quiet
states and then a complete proposed period for each of the six images.
The Verilator state after eight quiet ticks must equal the state one
period later **byte for byte**, including SRAM and synchronization
history. The first eight responses are also checked against their
repeats. This establishes periodic reuse on that quiet trajectory of
the deterministic model.

From each of 239,696 representatives the driver branches with a one-tick
pulse. For all 14 actual medium misses per period it also tries widths
two through five. Each miss must rejoin the quiet serialized state
at the same edge. Hits read the halted PC and output count. The
[local engine rule](../../experiments/arrival/rules.sv) keeps HALT sticky
and the first successful observation insensitive to the rest of the
pulse. The no-event trajectory stays active in all six instances.

Two separate bitmaps index only observed terminal codes. Enumerating
50 million onsets on those verified cycles yields 50,002,922 distinct
nonempty tuples for four copies and 50,000,000 for five. A separate
all-running tuple covers absence. No distinct onsets collided. Including
the shortened control cost 239,754 device branches, 32 exact quiet
rejoins and 1,686,721 simulated rising edges. This reuses equivalent
quiet states. [E0110](../E0110-eight-pins/README.md) branches at every
tick directly for the separate finite-counter design.

## Synchronous public bench

The [six-top bench](../../experiments/four_capture/run.py) shares only
the three identical phase programs between the two independent
readouts. Each copy receives its own reset-padded public load. The
first three phases and medium make four. Replacing medium with phases
59 and 5 makes five. The latter period is 70,288,470 ticks.

| Replay | Cases | Common clocks | Device edges per backend |
|---|---:|---:|---:|
| Icarus RTL, Verilator RTL and submitted functional gates | 8 | 192,770 | 1,156,620 |
| Verilator RTL through the complete deadline | 5 | 250,005,400 | 1,500,032,400 |

A one-tick pulse at 59,846 leaves medium active. Four high samples
reach PC 12, count 1. The long cases test late medium miss 49,974,331,
four versus five samples at 119,695, the last possible event and
complete silence. The final raw tick 49,999,999 halts all copies by
50,000,002. The raw values, enables and HALT checks remain separate
from information available to the decoder.

Two negative controls also ran through the gate bench. With only phase63
one clock late at 17, four copies report 25,377,237 and five report
12,272,607. For pulses at 59,846 and 62,065, four report 49,857,440,
while five retain the first pulse. Changing a count bit at tick zero
can also report 37,646,028 in the decoder. These are plausible silent
errors. Clocks must remain enabled, samples aligned and STOP isolated
until readout. The experiment tests digital relative time. Pad loading,
clock accuracy, metastability, physical synchronization and UTC remain
outside its scope.
