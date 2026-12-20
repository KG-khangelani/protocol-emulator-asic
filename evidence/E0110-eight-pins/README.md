# E0110. Eight feedback pins suffice for every isolated arrival tick

20 December 2026 · [G38](../../docs/specs/eight-pins.md) · [D112](../../docs/decisions/0112-minimize-feedback.md) · [Instructions and decoder](../../experiments/eight_pins/README.md) · [Campaign](result.json) · [Exhaustive RTL](forks.json)

**On the specified v1 grammar and terminal interface, the minimum is
three copies. With three copies the minimum is eight fixed binary
feedback pins in total.** A single isolated STOP may start on any
sample from 0 through 49,999,999, stay high for one or more samples,
or never occur. The experiment uses three separate v1 tops, six event
inputs, eight readback pins and a common continuously enabled clock.
Tick zero follows the raw START sample. Read after edge 50,000,008.

## Lower bound

Permit only SET, WAIT_PIN with explicit timeout target, a zero-count
LOOP and HALT. Each reachable nonterminal instruction has at most
two distinct non-self successors. With 128 words and a single start,
at most 64 distinct HALTs are reachable. The
[successor proof and counting argument](../E0109-single-tick/README.md)
then give at most `64 × 2^b + 1` possible results per chip with b
binary outputs. HALT supplies a PC and the fixed outputs. A healthy
running status contributes just one symbol. Faults, live PCs,
direction changes, transition times, the RX register and additional
sensors carry no information under this contract.

Two chips with six count pins each could encode at most 16,785,409
results. For three chips with seven count pins, maximizing the
product over every split gives `65 × 129 × 4097 = 34,353,345`
at 0, 1 and 6. Both ceilings are below 50,000,001. This is a lower
bound on engine count first, then pin count. With five engines,
[E0106](../E0106-exact-arrival/README.md) avoids feedback altogether.

## Construction

| Copy | Words | Feedback | What survives |
|---|---:|---:|---|
| Phase | 127 | 0 | Tick modulo 63, or running |
| Medium | 128 | 2 | One of 236 cyclic windows in 14,829 clocks, or running |
| Slow | 128 | 6 | One of 3,392 intervals in 50 million clocks, or overflow |

The [medium program](../../experiments/eight_pins/firmware.py)
shares one clearing instruction between initialization and wrap.
This buys one extra window per count and leaves tick zero unobserved
on the medium copy. The other two correctly identify tick zero.

The [certificate](../../experiments/eight_pins/certificate.py)
walks the actual words. It checks 799,079 joint intervals, each at most
63 ticks wide, and all durations 1–9 for each exceptional onset.
All 12,256 rehashed one-bit firmware mutations were rejected. This
is a check on the compiler and image description. Other programs
could also work.

| High samples | Medium misses | Slow misses | Both miss |
|---:|---:|---:|---:|
| 1 | 43,834 | 256 | 0 |
| 2 | 30,346 | 193 | 0 |
| 3 | 16,859 | 130 | 0 |
| 4 | 3,372 | 67 | 0 |
| 5 | 0 | 36 | 0 |
| 6 | 0 | 21 | 0 |
| 7 | 0 | 6 | 0 |
| 8 | 0 | 3 | 0 |
| 9 or longer | 0 | 0 | 0 |

## Independent check in complete RTL

The [C++ driver](../../experiments/eight_pins/forks.cpp) loads all
three unmodified tops through public pins. It saves the state before
each candidate tick in a quiet run, applies one high sample, then
restores that state to continue. Only actual observed misses trigger
additional trials at widths 2–9. The arithmetic table checks results
after observation. It never chooses the additional tests.

- On a hit, the branch reads the **halted** PC and count early.
  Persistence to the deadline relies on the sticky HALT rule and
  absence of host writes or reset. Later high samples cannot undo
  the first matching wait. A pulse of nine samples outlasts every gap.
- On a miss the driver's serialized model state must match the quiet
  model at the same edge byte for byte. Deterministic execution can
  then use the quiet suffix through the deadline. All 95,123 such
  comparisons matched, including the SRAM and synchronizers.
- An independently indexed bitmap of the observed terminal tuples
  rejects collisions between onsets. The sweep found 50,044,090
  distinct nonempty tuples for 50,000,000 different onsets. The extra
  44,090 reflect duration-dependent misses. All 396,810 trials at
  exceptional onsets are included. Silence is a separate tuple.

This took 151,058,160 individual device branches and 910,416,276
rising edges. These are shared-prefix and shared-suffix simulations.
They do not imply fifty million independent full-duration runs.
Changing the first medium window to 45 in a separate loaded image
made ticks 781,246 and 39,062,503 indistinguishable in RTL. Both gave
phase PC 94, medium PC 13 with count 3, and slow overflow.

## Public replay and limitations

The conventional [three-copy bench](../../experiments/single_tick/bank.sv)
performed 13 short cases, 99,744 common clocks per backend, on Icarus
RTL, Verilator RTL and the functional submitted gates. Verilator also
ran seven complete trials to the read deadline for 350,007,630
common clocks. They include the final tick, a missed first sample,
late medium and slow misses, eight- versus nine-sample pulses across
a long carry, and true silence. At absence, phase and medium run
while slow returns PC 7 and count 63.

Only one event is allowed through readout. A pulse at 3,705 followed
by one at 3,768 can look like 3,768 alone. A premature medium status
for 3,768 can conversely report 3,705. A one-clock change in just
the phase copy can turn 17 into 18. A separate
[pin-model control](../../test/test_eight_pins.py) delays feedback too
long and reports 22,261 instead of 18,544. The adapter trusts its
caller to wait and classify healthy active status correctly.

These results address digital relative time. One nominal second assumes
50 MHz. No silicon, pad delay, input skew tolerance, synchronization
between physical chips, absolute time reference or event queue is
qualified.
