# Decode a relative arrival from halted v1 programs

The [G33 and G34 contract](../../docs/specs/arrival.md) asks which
information survives until a host reads the result. No observer has to
time an edge or read a running chip. Each engine stops once and holds
its program counter (PC) and any driven count pins.

| Configuration | Engines | Words across stores | Load edges summed across engines | Count pins read back | Minimum STOP samples | Result |
|---|---:|---:|---:|---:|---:|---|
| One wait | 1 | 4 | 44 | 0 | 1 | One interval of 65,536 ticks |
| Straight ladder | 1 | 128 | 1,066 | 0 | 1 | 63 intervals spanning 4,128,768 ticks |
| Counted ladder | 1 | 128 | 1,066 | 6 | 9 | 3,392 intervals spanning 50,000,000 ticks |
| Three copies | 3 | 294 | 2,458 | 10 | 8 | Exact tick within 50,000,000 possibilities |
| Five copies | 5 | 505 | 4,220 | 0 | 1 | Exact tick within 50,000,000 possibilities |

Every copy also needs START and STOP inputs, a clock, its own program
store and one full PC read. The host decodes the terminal values.
Summed load edges charge each copy separately even when a simulation
loads several in parallel.

## One measurement

1. Isolate the peer. Follow each [public load and readback plan](../../docs/specs/g3-program-toolchain.md#public-loading-and-examples)
   on interface `0x22`. Keep both disabled idle flush edges. Use zero idle
   inputs and at least five enabled idle edges before START in this fixture.
2. Keep all engines enabled on a common clock. Present a single high
   START sample on UIO 0, with STOP low on UIO 1. **Tick 0 is the next
   raw sample.** Assert STOP at the desired tick for at least the duration
   in the table. All copies must see the same samples. No host access
   occurs between events.
3. For counted programs, return the level driven on each count pad to
   its own input. The digital model uses the previous registered output.
   Only the engine drives those pins. The one-second program uses UIO 2–7.
   The medium and slow programs use UIO 2–6 on each copy.
4. After capture, check `uo_out[7:5] == 3'b101` with `ui_in=0`. Select
   `ui_in=0x66` to read the full PC on `uo_out`. The ordinary status
   exposes only five PC bits and can alias different intervals. Read
   the count from the driven GPIO levels with bit 2 as the low bit.
   The [v1 top level](../../reference/0x22/src/project.v) implements these selectors.
   A fault, missing HALT or inconsistent code invalidates the reading.

START and STOP each pass through two synchronizer stages. The first
observed high STOP sample at raw tick `t` produces HALT at `t+3`. An
onset during a count update waits for the next observation. Each
finite ladder has a distinct overflow code for a missed deadline.
Cyclic ladders can keep waiting forever. Restart before another capture.

## Build and decode

Use Python 3.11+ from the repository root with fresh output paths. The
[compiler](firmware.py) writes assembly, binary, listing, load plan,
parameters and costs. Choose `baseline`, `straight` or `second`.

```sh
python -B -m experiments.arrival.firmware second --out build/arrival-second
python -B -m experiments.arrival.decode build/arrival-second/program.json --pc 127 --gpio 0xfc --oe 0xfc
```

The [single-engine decoder](decode.py) takes the raw GPIO byte and
direction mask. This example returns ticks 49,985,260 through 49,999,999
inclusive. PC 7 with the same count reports overflow. In Python,
`firmware.ladder(slots, width, bits=0, wrap=False)` accepts a constant
width or one width per slot. `decode.layout(program)` reads the encoded
words. A cyclic interval that crosses rollover has a negative lower
endpoint in the table. The command line splits it into two ranges.

The [exact decoder](exact.py) takes **decoded counts** in decimal.
For three copies pass the 63-phase PC, medium PC and count, then slow PC
and count. For five copies pass PCs in period order 63, 62, 61, 59, 5.
Both examples below report tick `49999999`. Running without arguments
checks the interval and phase arithmetic.

```sh
python -B -m experiments.arrival.exact --three 100 63 25 64 27
python -B -m experiments.arrival.exact --five 100 76 16 74 10
python -B -m experiments.arrival.exact
```

## How the bounds arise

**One engine.** A `WAIT_PIN` tests STOP on issue and on every subsequent
tick through its deadline. A match falls through to a unique HALT. A
timeout jumps directly to the next window, with no intervening dispatch.
In the counted program a block has 53 such windows covering 781,246
samples. After a block the engine searches low bits first for a zero,
sets it and clears all lower bits with a masked SET. A zero-count LOOP
skips forward to the first window. It never tests a freshly changed
pin to make this jump.

The 63 increments take 256 ticks in total, including one extra tick
on each failed test at counter bits 2 and 4. Thus
`64 × 781,246 + 256 = 50,000,000`. Up to eight successive ticks have no
STOP test. The following window includes these possible onsets. Its
longest interval has 14,741 possible ticks, giving a worst midpoint
error of 7,370 ticks or 147.4 µs at an ideal 50 MHz. At tick 24,999,996
a pulse lasting eight samples can disappear entirely.

For a block with `B` sampled STOP ticks, the first carry test occurs at
least `B+2` clocks after SET. If feedback reaches the raw input at
`SET+1+d`, the engine sees it at `SET+3+d`. The sufficient bound is
`d ≤ B−1` extra whole clocks, assuming the correct value persists.
The timing proof uses ideal digital levels. A delayed-feedback test
in [test_arrival.py](../../test/test_arrival.py) shows a wrong count
one clock beyond this bound on a short program.

**Three engines.** The slow interval is at most 56,383 ticks wide.
The medium interval is at most 62 ticks wide and repeats every 56,446.
At most one translated medium interval can intersect a given slow
interval. Their overlap contains at most one tick with the observed
phase modulo 63. The checker walks all 907,930 overlaps in the stated
horizon. A seven-tick pulse starting at 56,439 can vanish during the
medium counter's rollover.

**Five engines.** Each uses a direct cyclic ladder of single-tick
windows. The five periods are pairwise coprime. Their joint phase
repeats at 70,288,470 ticks. The host reconstructs the one possible
tick in range by extending the known phase one period at a time.
An arrival at the full repeat period aliases tick zero.

Both designs require an externally bounded measurement. A one-tick
sample disagreement can silently corrupt the result. If only the
63-phase copy sees tick 18 instead of 17, the three-copy decoder returns
18 and the five-copy decoder returns 12,272,607. Neither system supplies
a free-running clock, a buffered event stream or UTC. The nominal second
uses a 50 MHz target. Pad feedback, clock accuracy, matching sample
times across devices and physical implementation remain unverified.

## Reproduce the checks

```sh
python -B test/test_arrival.py
python -B test/test_arrival_exact.py
python -B -m experiments.arrival.run --mode window --out build/window --compare
python -B -m experiments.arrival.run --mode exact --out build/exact --compare
```

The [binary certificate](certificate.py) checks each carry path and
window from the raw words against the requested parameters. The tests
separate full-length arithmetic from pin-model execution on shorter
programs. For example, the shortened one-second layout tests every
onset in 3,648 ticks with the same carry instructions.

Use the [locked workbench and checked cell models](../resident_io/README.md#reproduce)
for the digital runs. From the mounted repository root run

```sh
python -B -m experiments.arrival.run --mode window --out build/window-digital --pdk-root build/local-gl/pdk --compare
python -B -m experiments.arrival.run --mode exact --out build/exact-digital --pdk-root build/local-gl/pdk --compare
```

The [local proof](rules.sv) checks the actual synchronizer and engine
against independent PC, input history, countdown, GPIO and HALT rules.
It assumes continuous enable and valid issued words from the four
instruction forms used here. Five covers include entry into the longest
wait, deadline match, consecutive windows, HALT and readback after SET.
Reversing priority on the last matching sample must fail at step 4.
The proof covers local transitions. Program layout, interval uniqueness
and end-to-end pin execution have separate checks.

The [public bench](arrival.sv) compares short cases on RTL and submitted
functional gates. The long run uses Verilator RTL. Exact mode exercises
the three-copy and five-copy banks concurrently, including two separate
copies of the 63-phase program. The two banks therefore use eight
instances of seven distinct images in that simulation.
