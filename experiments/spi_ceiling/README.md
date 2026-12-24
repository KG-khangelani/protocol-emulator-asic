# Reproduce the held-output bound

[G41 conditions](../../docs/specs/spi-ceiling.md) ·
[E0113 result and counting argument](../../evidence/E0113-spi-ceiling/README.md)

Use Python 3.11 or later at the repository root. The software run needs
only the standard library and a fresh directory beneath `build/`.

```sh
python -B test/test_spi_ceiling.py -v
python -B -m experiments.spi_ceiling.run --out build/ceiling-model --compare
```

This generates both programs, verifies every valid combination of
half widths by merging equivalent controller states, checks recovery
from arbitrary pin histories, regenerates public probes and replays
the finite counts in [limit.py](limit.py). The comparison checks all
regenerated fields. The test also checks the independent arithmetic
and perturbs the stored digital result.

For an RTL and functional gate rerun, prepare the
[workbench, cell models and extended route](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild).
The `--extended` argument must be the uncompressed E0096 comparison
netlist with SHA-256
`877a11f8ec519bd5b4b76125096e4d06609ba78c1a94cae69881d1ab761dda57`.
The two environment variables below point to the PDK root and that
file. This run also compares the retained digital receipts.

```sh
python -B -m experiments.spi_ceiling.run --out build/ceiling-digital \
  --pdk-root "$PDK_ROOT" --extended "$EXTENDED_NL" --compare
```

The [firmware generator](firmware.py) uses a reserved WAIT_PIN mode
available only on the isolated E0072 implementation. Keep these
vectors off production hardware. For v1 use the
[variable clock lab](../spi_window/LAB.md) under its own timing rules.

[proof.py](proof.py) drives [schedule.sv](schedule.sv) on both
decoders, including a deliberately false assertion. The [G40 graph
proof](../spi_window/proof.py) uses the extended decoder for both
programs. [probes.py](probes.py) finds stationary witnesses by
breadth-first search and emits the two interruption tests. The public
bench runs the same raw edges on both RTL simulators and the full
experimental gates. No route, timing or product qualification is
performed by this command.
