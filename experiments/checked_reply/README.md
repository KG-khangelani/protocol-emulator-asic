# Reproduce G30 alternating pin checks

[Contract](../../docs/specs/checked-reply.md) · [E0102 results](../../evidence/E0102-checked-reply/README.md) · [G20 baseline](../token_reply/README.md)

Use this in digital simulation only. One od128 image recognizes a fixed
IN token and emits a NAK on the same two pins. UIO 0 carries K and UIO 1
carries J. Both low means SE0. The idle value is 2. Isolate the peer
during public load and readback. Keep the two disabled flush clocks and
six idle clocks before the first K. Release the pair to J for the reply
and leave 260 idle ticks between transactions. A malformed input can
leave the engine halted even when the output stayed quiet.

## Firmware and model

Run from the repository root with Python 3.11 or later. Only the standard
library is required for this section. Use a new directory under `build/`
for each output.

```sh
python -B -m experiments.checked_reply.firmware --address 63 --endpoint 10 --out build/guard-image
python -B test/test_token_crosscheck.py
python -B test/test_guard_limits.py
python -B -m experiments.checked_reply.run --out build/guard-model --compare
```

The first command writes assembly, a little-endian binary, listing, cost,
parameters and a public load plan. Changing the address or endpoint
requires another image. The model run compares all 2,048 revised programs
with the earlier family, checks the three timing templates and prepares
`selected.txt` and `exhaustive.txt`. It measures 1,200 one-wire
disturbances per program. The separate `faults/guard.hex` file contains
34 selected public cases. `faults/guard.offsets.json` locates each load.
The [resident I/O instructions](../resident_io/README.md#reproduce)
describe the six-byte record format. A model-only run reports
`PASS_CHECKED_REPLY_MODEL`.

## Reconstruct the earlier stimuli

To reproduce [crosscheck.json](../../evidence/E0102-checked-reply/crosscheck.json),
generate the earlier OUT and IN files, or reuse existing G19 and G20
outputs and adjust the two paths. The reader checks their digests against
E0093 and E0094, recovers the wire fields and G20 loader transactions,
and replays 16 challenges with clean retries in the Python model.
The revised G30 stream has different program bytes.

```sh
python -B -m experiments.token_stream.run --out build/guard-out --compare
python -B -m experiments.token_reply.run --out build/guard-in --compare
python -B -m experiments.token_crosscheck --monitor build/guard-out --endpoint build/guard-in \
  --out build/guard-crosscheck --compare evidence/E0102-checked-reply/crosscheck.json
```

## Formal checks, RTL and functional gates

Prepare the [locked workbench and three checked cell files](../resident_io/README.md#reproduce).
Run the following in the container from the mounted repository root.
The final option adds the optional [E0092 eleven-buffer netlist](../../evidence/E0092-routed-controls/README.md).
Omit that line and its preceding continuation if the matching netlist
is unavailable.

```sh
python -Bu -m experiments.checked_reply.run --out build/guard-digital --compare \
  --pdk-root build/local-gl/pdk \
  --gpio-netlist build/routed_pareto/wide-gpio/gpio_only_5op_floor/src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v
```

Expect `PASS_CHECKED_REPLY_DIGITAL` in `result.json`. The three induction
jobs must pass. The deliberate early-drive mutation must fail at step 19.
Icarus RTL, Verilator RTL and each enabled functional gate model run the
163 selected packets and the paired 129,532-edge trace. Only Verilator
runs the 237,568-transaction sweep. `--compare` checks the tiers actually
executed against [result.json](../../evidence/E0102-checked-reply/result.json).
The release-edge regressions in [test_guard_limits.py](../../test/test_guard_limits.py)
run separately in Python.
