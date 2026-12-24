# Find the latest reliable MOSI tick

[G27 contract](../../docs/specs/spi-aperture.md) ·
[E0100 argument and results](../../evidence/E0100-spi-aperture/README.md) ·
[Shared setup and pins](../four_op/README.md)

K counts the arbitrary MOSI ticks at the start of **each** bit.
Supply the correct bit from raw tick K through the last high tick.
The shortest bit lasts 30 ticks. Keep the G26 record available.

```sh
python -B test/test_spi_aperture.py
python -B test/test_strict_bound.py
python -B -m experiments.spi_aperture.run --out build/aperture-model --compare
python -B -m experiments.spi_aperture.run --out build/aperture-full --pdk-root build/local-gl/pdk --compare
```

The [runner](run.py) writes these [images](programs.py) to `firmware/`.
Stationary release counts synchronized SCK samples while selected.

| Image | Sample age in half | Maximum K | Classes | Words | Stationary release |
|---|---|---:|---:|---:|---:|
| `step` | Low 2 | 2 | 4 | 114 | 20 |
| `split` | High 2 | 17 | 5 | 122 | 20 |
| `guarded` | High 13 | 28 | 5 | 123 | 20 |
| `last` | High 14 | 29 | 5 | 115 | 33 |

The model computes two finite deductions in `result.json`.
[The schedule search](search.py) allows more eight-sample histories
than v1 can execute. At K = 3, requests `AB` and `AD` require disjoint
alternate payloads without both split operations. Inspect
`minimum.requests` and `minimum.intersection`. The
[strict checker](strict_bound.py) excludes K = 29 with the 20-sample
deadline. [G31](../spi_deadline/README.md) resolves the remaining gap.
At K = 30, requests `00` and `FF` can have identical input histories.

The full run checks local RTL facts, proves the four streams with MOSI
free outside each sample, and adds arbitrary-pin recovery for `guarded`
and `last`. Earlier recovery results cover `step` and `split`.
See [proof.py](proof.py) and [strict.sv](strict.sv) for the inductions,
bounded covers and deliberately false controls.

**Keep `unsafe` as a negative control.** It passes the 331 matched
probes. In [the unparked test](workloads.py), CS rises after 29 selected
ticks and SCK falls one tick later. Release takes eight public clocks,
exceeding the six-clock limit. All five traces replay on RTL and gates.
