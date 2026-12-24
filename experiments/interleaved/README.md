# Resolve an arrival held for two sampled clocks

[G35](../../docs/specs/interleaved.md) puts a STOP test between
successive counter operations. Only one raw tick at a time can be
unobserved. A pulse spanning two consecutive samples reaches at least
one test, even while a count changes.

| Measurement | Engines | Loaded words | Load edges summed across copies | Feedback pins | Minimum high samples | Output |
|---|---:|---:|---:|---:|---:|---|
| [G33](../arrival/README.md) | 1 | 128 | 1,066 | 6 | 9 | 3,392 intervals |
| G35 finite | 1 | 128 | 1,066 | 6 | 2 | 2,943 intervals |
| [G34](../arrival/README.md) | 3 | 294 | 2,458 | 10 | 8 | Exact tick |
| G35 parallel | 3 | 326 | 2,722 | 10 | 2 | Exact tick |

All four measurements cover raw ticks 0 through 49,999,999. Each engine
also needs two input pins and its own 128-word store. The test fixture can
run the finite engine alongside the three-copy bank for comparison.

## Load and read one result

1. Load the selected programs over [interface 0x22](../../docs/specs/g3-program-toolchain.md#public-loading-and-examples).
   Preserve the plan's reset, readback and idle flush. Run six enabled idle
   edges in this fixture, followed by one shared START sample at UIO 0.
   Keep STOP on UIO 1 low through START.
2. **Tick 0 is the next raw sample.** Keep the clock and enable common.
   Assert STOP once, beginning within the horizon, for at least two samples.
   Every engine must see the same START and STOP history. Leave the host
   inactive during capture.
3. Return each driven pad to its own input. The digital fixture presents
   the previous registered output on the next edge. UIO 2 is the low
   count bit. The finite engine drives UIO 2–7, the medium and slow
   copies each drive UIO 2–6, and the phase copy drives none. No peer
   drives a count pin.
4. With `ui_in=0`, check `uo_out[7:5] == 3'b101` for HALT. Select
   `ui_in=0x66` for the full program counter (PC). The low five status
   bits alone can alias distinct PCs. Check the output enables and read
   the driven bits. Restart the engines before measuring again.

After two synchronizer stages and the following HALT, an observed high
sample at tick `t` yields a stable result after edge `t+3`. A missed first
sample can add one clock. For the finite program, no STOP yields overflow
at edge 50,000,003 with PC 127 and count 63. The two cyclic programs can
run indefinitely. An incomplete three-copy read has no G35 timestamp.

## Compile and decode

Use Python 3.11+ from the repository root and choose fresh directories.
The [compiler](firmware.py) emits assembly, words, a load plan and costs.
The finite [decoder](decode.py) takes the raw GPIO and direction bytes.

```sh
python -B -m experiments.interleaved.firmware second --out build/interleaved-second
python -B -m experiments.interleaved.decode --image build/interleaved-second/program.json --pc 25 --gpio 0xfc --oe 0xfc
python -B -m experiments.interleaved.decode --three 100 61 26 67 27
```

The first read denotes ticks 49,999,990 through 49,999,999 inclusive.
The three-copy example gives tick 49,999,999. Its arguments are the
phase PC, medium PC and count, slow PC and count. Use integer counts
after shifting the driven GPIO bits right by two. The other compiler
profiles are `short`, `phase63`, `medium` and `slow`.

## How the intervals arise

A `WAIT_PIN` can test STOP on every tick including its deadline. On a
miss, the next ordinary window starts without a dispatch clock. At a
carry, the program checks low counter bits until it finds a zero. A
masked SET raises that bit and clears all lower bits. An inverted STOP
test between comparisons sends a high sample to one common HALT with
the old count. The test immediately after SET can halt with the new
count. Otherwise its timeout returns directly to the first window.

The first layout put all 37 carry words before initialization. A zero-count
LOOP can skip only 31 words. Moving the scan to the end leaves a 25-word
skip and preserves a distinct old-count HALT. No jump depends on seeing
a stale pad value. For a block of `B` ordinary tests between updates,
feedback reaching the raw input by `SET+1+d` with `d ≤ B−1` extra clocks
is sufficient if the correct value persists through the next scan.

**One engine.** A block has 24 windows of 17,756 samples and 20 of
17,755. For a count with `k` trailing ones, a nonterminal increment
uses `k+1` bit tests, `k+1` old-count probes, SET and a post-SET probe.
Eight increments setting count bit 2 extend that last probe by a clock.
The 63 increments cost 374 clocks. The final all-ones scan includes
ten more onset positions before its last bit test.

`64 × 781,244 + 374 + 10 = 50,000,000`

At tick 781,244, two high samples reach PC 25, count 0. At 781,246
they reach PC 4, count 1. Consecutive decisions returning the same
terminal code form one onset interval even when probes alternate
with bit tests. The [raw-word checker](certificate.py) therefore keeps
sample spans separate from onset intervals. The longest interval admits
17,756 ticks, versus 14,741 for G33. An integer midpoint estimate is
within 8,878 ticks, or 177.56 µs at an ideal 50 MHz.

**Three engines.** A 63-position cyclic phase runs alongside a five-bit
medium counter with 32 windows of 55 samples per block and a finite
five-bit slow counter with 32 windows of 56,445 samples. Carry costs
give a medium period of 56,508 and a slow horizon of 57,799,864.
Decode only the first 50,000,000 ticks. Each slow interval is at most
56,445 ticks wide. Two translated copies of one medium interval of
width at most 55 cannot both intersect it. The overlap has at most
one tick with the recorded phase modulo 63. The [interval walk](../arrival/exact.py)
checks all 963,617 overlaps and all 63 × 63 phase offsets.

A single high sample at 1,760 can leave the medium engine running.
If only the phase copy sees 18 while the others see 17, the decoder
can silently return 18. [G37](../single_tick/README.md) uses different
programs and a common read deadline to recover one-sample events.

## Reproduce the checks

```sh
python -B test/test_interleaved.py -v
python -B -m experiments.interleaved.run --out build/interleaved --compare
```

The [runner](run.py) derives schedules from the binaries, tests rehashed
single-bit mutations and prepares public pin trials. `short` changes only
the 44 ordinary window lengths. The pin model forks a no-event prefix at
each of its 3,200 onset ticks and checks both pulse durations through HALT
and PC readback. There are 188 one-sample misses and zero two-sample
misses. The full program's coverage comes from the instruction walk and
the [independent carry arithmetic](../../test/test_interleaved.py).

For local transition checks, short RTL and functional gate trials, and
long Verilator RTL trials, use the [locked workbench and checked cell models](../resident_io/README.md#reproduce).

```sh
python -B -m experiments.interleaved.run --out build/interleaved-digital --pdk-root build/local-gl/pdk --compare
```

These are synchronous digital experiments. A nominal second assumes
50 MHz. They do not establish analog pulse width, real pad timing,
alignment between dies, clock accuracy or absolute time.
