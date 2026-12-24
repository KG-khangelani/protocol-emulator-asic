# Resolve an isolated STOP lasting one sampled clock

[G37](../../docs/specs/single-tick.md) uses three copies of the frozen
engine. Each receives the same START and STOP samples. At a known
deadline, a copy that is still running can narrow the possible arrival
times. Its program has only a small number of clocks when a pulse
could have escaped detection.

The result is one raw tick in 0 through 49,999,999, or no event.
An isolated pulse of any positive sampled length works. The decoder
does not need the pulse length or the time when any engine halted.

## Programs and signals

[Generate the images](decode.py) with `decode.programs()`. The
[G35 compiler](../interleaved/firmware.py) builds the three programs
below. Its counter logic tests STOP between bit comparisons and on
the clock immediately after a masked SET.

| Copy | Ordinary windows per count | Program period or finite horizon | Driven pins | Words | Load edges |
|---|---|---:|---|---:|---:|
| Phase | 63 × 1 | 63 | None | 127 | 1,058 |
| Medium | 35 × 63 plus 1 × 18 | 17,828 | UIO 2–4 | 97 | 812 |
| Slow | 24 × 17,756 plus 20 × 17,755 | 50,000,000 | UIO 2–7 | 128 | 1,066 |

The three stores allocate 384 words and use 352. The separate
[public load plans](../../docs/specs/g3-program-toolchain.md#public-loading-and-examples)
sum to 2,936 edges. In addition to nine driven readback pins, each
copy needs two input pins and a common enabled clock. Return each
driven value to its own input, with no second driver. The digital
fixture feeds back the previous registered outputs.

1. Follow the load and verification plans on interface `0x22`. Preserve
   reset and idle flush. Allow six enabled idle edges with both inputs
   low. Present START on UIO 0 for one sample, with STOP on UIO 1 low.
2. **Tick zero is the first raw sample after START.** Keep the engines
   enabled, without host intervention. Present at most one STOP pulse.
   Its first high sample must be in range. Keep STOP low after the
   pulse through all reads. On a no-event trial keep it low throughout.
3. **Read all statuses after edge 50,000,003 or later.** This is the
   earliest common deadline for the specified readout. With `ui_in=0`,
   `uo_out[7:5]` is `101` for HALT. Use one running marker for either
   `001` or `011`. Reject a fault, unexpected direction or unready state.
4. For each halted copy select `ui_in=0x66` to read the full program
   counter (PC). Record `[PC, count]` with count equal to the driven
   bits shifted right by two. The phase count is zero. For a running
   copy record `null` and ignore its PC and GPIO. Restart the bank to
   measure again. The phase and medium engines can run indefinitely.

A successful observation at raw tick `t` leads to HALT at `t+3`,
including the two synchronization stages. The last possible success
is after edge 50,000,002. On a miss the slow engine performs one more
count-bit test and reaches its overflow HALT after edge 50,000,003.
A running slow engine is invalid at the deadline. A caller can wait
longer without knowing when any status changed.

## Decode a capture

From the repository root, pass all three status-qualified readings
as JSON. These examples return 2,223, 49,999,998 and no event.

```sh
python -B -m experiments.single_tick.decode '{"phase63":[38,0],"medium":null,"slow":[29,0]}' --elapsed 50000003
python -B -m experiments.single_tick.decode '{"phase63":[98,0],"medium":[59,4],"slow":[127,63]}'
python -B -m experiments.single_tick.decode '{"phase63":null,"medium":null,"slow":[127,63]}'
```

`decode_three(codes, elapsed=...)` takes the earliest status read as
a zero-based raw tick and rejects an early value. Omitting `elapsed`
assumes the caller has already waited through the deadline. A static
code by itself cannot verify that assumption. `expected(tick, duration)`
and `halts(tick, duration)` are simulation helpers.

## Why the result is unique

For any pulse lasting at least two samples, both counters see it.
When the first sample lands on an unobserved tick, that onset belongs
to the interval of the following observation. The longest slow interval
spans 17,756 ticks. The longest medium interval spans 63 and repeats
every 17,828. At most one copy of that medium interval can overlap the
slow interval. The phase modulo 63 selects at most one tick inside the
overlap. The [certificate](certificate.py) checks 855,484 joint intervals
and all 63 × 63 fine-phase offsets.

For pulses lasting a single sample, the certificate reconstructs
unobserved ticks from the instruction schedules. The decoder uses
the identity of the engine that missed.

| Outcome | Onsets | Recovery |
|---|---:|---|
| Both counters observe STOP | 49,938,113 | Use the interval intersection and phase |
| Medium still runs | 61,699 | Match one medium gap in the slow interval to the phase |
| Slow reports overflow `[127,63]` | 188 | Match the recorded phase and medium code to one slow gap |
| Both counters miss | 0 | The two gap sets are disjoint |

A slow interval intersects at most two medium periods. The [independent
carry calculation](../../test/test_single_tick.py) finds 22 gaps per
medium period and 44 distinct phases among the gaps of two successive
periods. At the 188 slow gaps, all pairs of phase and medium codes
differ. The certificate decodes every exceptional onset at durations
one and two. Extending the pulse beyond two high samples cannot change
the first detection. Across all positive durations the bank has
50,061,887 distinct nonempty readouts for 50,000,000 distinct onsets.

Only absence leaves the phase copy running. It also leaves the medium
copy running and the slow copy at overflow. Discarding an observation
entirely would lose information. For example, ticks 0 and 63 agree
on phase and slow codes but disagree on the medium code.

## Costs and lower bounds

With the same phase and slow images, two other medium programs also
pass the interval and gap checks. The three-bit choice saves pins.

| Medium counter | Ordinary windows | Feedback pins total | Loaded words total | Summed load edges |
|---|---|---:|---:|---:|
| 3 bits | 35 × 63 plus 1 × 18 | 9 | 352 | 2,936 |
| 4 bits | 18 × 63 | 10 | 322 | 2,688 |
| 5 bits | 14 × 63 | 11 | 320 | 2,672 |

**Engines.** Restrict each program to valid SET, branching WAIT_PIN,
HALT and zero-count LOOP words. Start at PC zero. For `H` reachable
HALTs and `I` other reachable instructions, the graph needs at least
`H+I−1` edges between different vertices. Each nonterminal has at
most two such successors. The [RTL property](successors.sv) checks
this local premise. Thus `H+I−1 ≤ 2I` and `H+I ≤ 128` give `H ≤ 64`.
With at most six fixed binary outputs and a single undifferentiated
running symbol, one engine gives at most `64 × 64 + 1 = 4,097`
outcomes. Two give at most 16,785,409, below the 50,000,001 required.

**Feedback pins.** For exactly three images in the narrower G35
compiler family, a counted ladder with `b` bits spends `6b+4` words
outside the ordinary windows if finite and `6b+7` if cyclic. Each
window takes two words. There are at most two extra STOP codes per
count for probes before and after SET. The all-ones finite tail lacks
a post-SET code and, for one bit, also lacks an old-count probe.

Allow one no-detection code per image at the common deadline. All misses
follow the same path. A finite image either overflows by then or is
still running, so these states cannot supply two separate miss codes.
A cyclic image remains running on a miss. With zero count bits, at most
63 windows and one miss are available. The certificate checks all
14 maximum-size finite and cyclic layouts and enumerates the bit splits.
With at most eight total feedback pins the largest product is
`232 × 440 × 440 = 44,915,200` at split `2,3,3`. Nine are necessary
and sufficient within this family.

Neither bound covers readout of live PCs, transition timing, RX history,
variable output directions, faults used as symbols, external state or
other sensing. The pin bound also depends on this specific compiler.

## Sensitivity and reproduction

If the phase engine alone sees 18 while the others see 17, the decoded
tick can be 18. A one-sample pulse at 2,223 leaves medium running. A
second pulse at 2,286 can therefore make the result identical to 2,286
alone. Conversely, observing medium prematurely at 2,288 for an onset
of 2,286 and combining it with later phase and slow reads can give
2,223. A common deadline and pulse isolation are essential.

Run from the repository root with Python 3.11+ and a fresh output path.

```sh
python -B test/test_single_tick.py -v
python -B -m experiments.single_tick.certificate
python -B -m experiments.single_tick.run --out build/pulse --compare
```

The [runner](run.py) emits the selected images, checks rehashed binary
mutations and prepares [three-copy public trials](bank.sv). The short
prefix tests exercise carry, wrap, skew and repeated pulses. Active
status on a short prefix cannot establish a deadline miss. Use the
[locked workbench and checked models](../resident_io/README.md#reproduce)
for the local proofs, short RTL and functional gate checks, and full
deadline trials in Verilator RTL.

```sh
python -B -m experiments.single_tick.run --out build/pulse-digital --pdk-root build/local-gl/pdk --compare
```

These bounds concern synchronous digital samples. The nominal second
assumes 50 MHz. Physical pulse width, feedback delay, synchronization
between devices, clock accuracy and a wall-clock reference remain
outside the experiment.
