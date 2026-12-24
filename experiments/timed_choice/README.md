# One decision at a specified time

[Encoding](../../docs/specs/timed-choice.md) · [Capacity](BOUNDS.md) ·
[Engine proofs](../choice_formal/README.md) · [Bench results](../../evidence/E0121-timed-choice/README.md)

Use the isolated A3 engine with device ID `0xa3`. These words are
**incompatible** with the production 0x22 target and the experimental
0xa1 and 0xa2 targets. Check the device ID before the first write.
The [ordered store](../dense_store/README.md) and all other register
numbers are unchanged. Use Python 3.11 or newer from the repository
root. Choose fresh output directories under `build/`.

```sh
python -B -m experiments.timed_choice.firmware --bits 9 --out build/try-nine
python -B -m experiments.timed_choice.firmware --bits 8 --period 434 --yes 0x96 --no 0x69 --out build/try-eight
python -B -m experiments.timed_choice.assembler build/try-eight/program.asm --all-bytes --out build/eight-full
```

To supply your own function, replace `--bits` and its value with
`--table path/to/table.json`. Use an array of 256 or 512 integers,
each 0 or 1. The numeric command is the array index. A one selects
TX0, otherwise TX1. The two examples reach the maximum program length
for each width. Each folder contains a JSON table, assembly, listing,
little-endian binary, program metadata and a public host plan. The
assembler alone writes the last five files. Dispatch warnings are
expected for repeated services with backward transfers.

Pin 7 receives a low start, 8 or 9 LSB-first bits, then a high stop.
Every midpoint is at `P//2` from the beginning of its cell. The source
sets the period P on assembly to an even integer between 8 and 512.
Keep data correct only at those sampled instants. Provide the full
start and stop framing. This is a synchronous digital contract.
UIO2 is active-low CS. UIO0, UIO1 and UIO3 are SCK, MOSI and MISO.
UIO4, UIO5 and UIO6 are READY, DONE and ERROR. The requester waits
for READY and the stop end, uses the [G32 timing and retry rules](../../docs/specs/serial-spi.md),
and consumes RX at DONE. Do not queue serial traffic during service.

## Direct assembly

```text
.target dense255-a3
.idle 0
BRANCH_AT pin=1 level=1 clocks=12 match=seen miss=absent
absent: SET mask=48 value=16 oe=16
HALT
seen: SET mask=48 value=32 oe=32
HALT
```

The issue edge is clock 1. On enabled clock 12 the engine tests
synchronized pin 1. On clock 13 it executes the chosen SET. The
synchronizer runs during disabled intervals. The loader and reset
cancel a pending choice. A choice clears live loop and shift progress
on issue. It never commits a pending byte. A failed raw fetch faults
normally. Both assembler labels must point to loaded words.

## Use other pins and other spacings

```python
from pathlib import Path
from experiments.timed_choice import assembler, firmware

rule = [firmware.coincidence(v) for v in range(512)]
program = firmware.observe(rule)
assembler.write(Path("build/two-windows"), program.text)
```

The 27-word example observes four inputs in nine slots. The first
raw observation is at tick 1 after start, counting the first enabled
edge as zero. Each terminal pulse lasts one clock, then the program
returns to its first row autonomously. The two equal targets on the
return make a fixed-time jump without a constant input.

## Verify the result

```sh
python -B -m experiments.timed_choice.run
python -B -m experiments.timed_choice.run --out build/a3-model --compare
python -B -m experiments.timed_choice.run --out build/a3-chips --compare --eda
python -B -m experiments.choice_formal.run --out build/a3-engine --compare
python -B test/test_timed_choice.py
python -B test/test_choice_formal.py
```

The first command checks the receipts against generated sources,
programs, vectors, selectors, clock bounds and raw sweep predictions.
The second emits fresh model vectors. Use the locked workbench for the
third and fourth. The third runs the public simulations, the exhaustive
disturbance sweep, nine solver jobs and reads the converter waveforms.
The fourth reruns the separate engine, integrated fetch, SRAM, pause and
mutation proofs. A software audit cannot establish a fresh EDA result.

The software reuse helper `assembler.bind` gives pinned functions a
private copy of the module constants. It does not change any global
v1 or A2 target, execute user text as Python or write generated RTL
to `src/`. The public bench and sweep use the same SystemVerilog files
as [A1 and A2](../byte_reply/README.md).
