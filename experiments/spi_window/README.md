# Variable clocks in one SPI byte

[G40 contract](../../docs/specs/spi-window.md) · [E0112 findings](../../evidence/E0112-spi-window/README.md) · [Portable lab](LAB.md)

Use Python 3.11+ from the repository root. All output folders must be
fresh. The first command exercises the automatic selector, interrupts
one byte and reads back its replacement. The second creates a standalone
player. The third only generates firmware, with 21, 22 or 23 as the
maximum width.

```sh
python -B tools/spi_window.py --widths 15 22 --request 0x96 --reply 0xa5 --out build/window-example
python -B tools/spi_window.py --pack build/window-kit
python -I -B build/window-kit/spi-window.zip --self-test
python -I -B build/window-kit/spi-window.zip --compare-retry build/window-failure
python -B -m experiments.spi_window.firmware --max-half 23 --tx0 0x96 --out build/window-firmware
```

## Reproduce the software results

```sh
python -B test/test_spi_window.py -v
python -B -m experiments.spi_window.run --out build/window-model --compare
```

This reruns all twelve programs, the local exclusion, the universal
recovery and successful-transfer checks, the old fixed-width probes,
counterexamples and public pin vectors. The test checks the four-class
recurrence independently of instruction execution. The model run checks
every corresponding field against the retained result. It leaves out
the saved digital tool results.

[firmware.py](firmware.py) separates the production assembler from
the extension encoder. The latter can emit a reserved timeout field for
the isolated E0072 engine only. [graph.py](graph.py) tracks wait and
loop state, next address, drive index, shift counts and markers.
[peer.py](peer.py) checks temporal obligations over the closed graph.
[limit.py](limit.py) enumerates the remaining exact-update forks.
[public.py](public.py) generates raw transactions and retains the first
byte through the abort for a real freshness check.

## Reproduce the digital campaign

Use the [locked workbench and cell models](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild).
Complete both experimental reroutes in that guide, or supply the two
original files matching these SHA-256 values. The production netlist
and SRAM models come from the repository's locked production archive.

| Argument | Netlist | SHA-256 |
|---|---|---|
| `--extended` | E0096 repaired extended | `877a11f8ec519bd5b4b76125096e4d06609ba78c1a94cae69881d1ab761dda57` |
| `--four` | E0108 reduced four | `726c0489f6892b80e08f331f5d292a8c6f0dee801b381b613578464f7917e46c` |

Inside the workbench, with the repository as working directory, run

```sh
base=build/routed_pareto
nl=src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v
python -Bu -m experiments.spi_window.run --out build/window-digital \
  --pdk-root build/local-gl/pdk \
  --extended "$base/rebalance-extended-b/council_non_abort_waitpin/$nl" \
  --four "$base/trim-four-b/four/$nl" --compare
```

[hdl.py](hdl.py) regenerates the experimental engines and verifies both
identities. [proof.py](proof.py) writes a transition table from each
program. [shadow.sv](shadow.sv) checks the table and the reply and
receive shifts on the actual engine, with arbitrary sampled pins.
The three guided cover goals per selected image use a regular clock or
a stopped one. Those assumptions are absent from induction.

A complete match prints `PASS_SPI_WINDOW_DIGITAL`. A changed route or
tool receipt can prevent a byte-for-byte comparison. Preserve the new
run separately in that case. The formal side assumes a correctly fetched
ROM. The raw traces exercise the loader and synchronizer directly.
Gate replay is functional and excludes physical delay.
