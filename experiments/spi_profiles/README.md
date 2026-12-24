# Select a program by code size or operation count

[G29 contract](../../docs/specs/spi-profiles.md) ·
[E0101 measurements](../../evidence/E0101-spi-profiles/README.md) ·
[Shared setup and pins](../four_op/README.md)

## Export a measured image

Run the [original selector](select.py) from the repository root with
Python 3.11 or newer. It verifies the E0100 and E0101 records against
the production profile and assembled programs. This example selects
`loop28_wait`, using 35 words and seven classes.

```sh
python -B -m experiments.spi_profiles.select --out build/profile-28 --first-valid 28 --stationary 20 --minimize words --max-words 35 --tx0 0x96
```

`--first-valid` is K in raw ticks per bit. `--stationary` is the maximum
synchronized selected SCK run allowed before MISO release, from 20 to 33.
`--available` accepts space-separated class names. Defaults allow all
nine classes and 128 words, with K = 0, a deadline of 20 and TX0 = `A5`.
The default objective
`--minimize classes` uses words to break ties. `--minimize words`
reverses that ordering. Changing TX0 preserves the instruction bytes.

Inspect `selection.json` and `firmware/load-plan.json`. Exit 2 means
the request failed admission. `no_tested_fit` describes the finite
catalogue. For example, K = 29 with a 22-sample deadline has no
qualifying image here. The [later selector](../spi_deadline/README.md)
adds E0103 and checks a public model exchange. Neither command drives a device.

## Replay the dated catalogue

```sh
python -B test/test_spi_profiles.py
python -B -m experiments.spi_profiles.run --out build/profiles-model --compare
python -B -m experiments.spi_profiles.run --out build/profiles-full --pdk-root build/local-gl/pdk --compare
```

The [runner](run.py) keeps four E0100 images and emits eight
[loop variants](loop.py) under `firmware/`. Inspect `selection` in
`result.json` for the 63,488 full-capacity queries and `model.tests`
for 331 matched cases and 16 boundary probes per loop. A missing CS
guard must reproduce a late release. The full run adds public replay
and [stream and recovery proofs](proof.py) with separate covers.
The generated PC, wait and loop relations in `monitors-*/` are assertions.
