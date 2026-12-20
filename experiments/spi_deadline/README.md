# Meet the K = 29 release deadline

[G31 contract](../../docs/specs/spi-deadline.md) ·
[E0103 argument and results](../../evidence/E0103-spi-deadline/README.md) ·
[Shared setup and pins](../four_op/README.md)

When the final tick is the only reliable tick in a 30-tick bit,
the smallest attainable release deadline under the G27 contract is
**22 stationary selected samples**.
The [tight image](firmware.py) uses all 128 words and five classes.
It releases MISO by 22 and halts by 36 synchronized stationary samples.
The corresponding public bounds are 24 and 38 clocks. Four synchronized
high CS samples still force release, regardless of SCK.

## Build and check the target

The [combined tool](../../tools/spi_target.py) checks E0100, E0101
and E0103. It reads back the public plan in the model, cuts a request
after 29 ticks, verifies release and retries with request `69`.

```sh
python -B tools/spi_target.py build --first-valid 29 --stationary 22 --tx0 0x96 --out build/spi-tight
python -B tools/spi_target.py check build/spi-tight
```

Inspect `selection.json`, `program.asm`, `program.bin` and
`load-plan.json` in the export directory. The check regenerates the
selection, files and model exchange. K = 29 with a deadline of 20
or 21 returns `deadline_conflict`. With 22 samples and only 127 words
it returns `no_tested_fit`. Minimum word count remains open.

## Reproduce E0103

```sh
python -B test/test_deadline_exclusion.py
python -B test/test_spi_target.py
python -B -m experiments.spi_deadline.run --out build/deadline-model --compare
python -B -m experiments.spi_deadline.run --out build/deadline-full --pdk-root build/local-gl/pdk --compare
```

In `result.json`, `lower` records the [finite exclusion](exclude.py)
using adjacent reply bits, input contrasts and possible branch outcomes.
The full run checks [local engine rules](rules.sv) alongside G27's
archived facts, [stream and arbitrary-pin inductions](proof.py),
separate covers and public RTL and gate replays. Setting the bound to
21 on `tight` alone must fail at solver step 30.

The [runner](run.py) emits three controls alongside `firmware/tight/`.
`omitted` loses an early SCK check. On a missing final fall, the original
timeout 70 in `initial` takes 94 public ticks to halt. The chosen timeout
13 takes 37. Timeout 12 in `short` falsely stalls on a legal all-16 frame.
