# I²C on B1 timed rows

[G55 contract](../../docs/specs/rows-i2c.md) ·
[Evidence](../../evidence/E0127-rows-i2c/README.md) ·
[Decision](../../docs/decisions/0129-rows-i2c.md)

## Build one image

Use Python 3.11 or newer from the repository root. Choose `write`,
`read` or `write_read`. The last command below checks the host tests
without the archived experiment.

```sh
python -B -m experiments.rows_i2c.firmware write_read --address 0x52 --byte 0x96 --out build/rows_i2c_image
python -B test/test_rows_i2c.py Programs -v
```

[firmware.py](firmware.py) emits [ordinary B1 assembly](../timed_rows/assembler.py).
The files include source, listing, image metadata, little-endian binary
and a checked public loader plan. Use interface ID `0xb1`. TX0 is the
seven-bit address shifted left, with bit zero set for standalone read.
TX1 carries write data. The combined image drives the direction bit
separately on its second address pass. Varying address or byte leaves
the binary unchanged. Use an ordinary address from 0x08 through 0x77.

Follow the [G2 isolation rules](../../docs/specs/p-i2c-controller-100k.md).
The target stays disconnected during loading. Check ID, direction,
all program bytes, length and both payloads. Reconnect the idle bus
and flush two disabled edges. A compact load assumes fresh, ordered
initialization. Write all four lanes on a patch. [cases.py](cases.py)
includes the warm replacement of a prior read without reset.

## Replay the retained experiment

```sh
python -B -m experiments.rows_i2c.run
python -B test/test_rows_i2c.py -v
```

These use the standard library. [run.py](run.py) checks input identities
and simulator receipts, reconstructs each measured record, reapplies
the unchanged G2 oracle and checks the complete result. The XZ archive
holds one JSON array per line with name, binary hash, TX0, TX1 and
snapshots in `cases.FIELDS` order. Both RTL simulators write independent
streams. Their common bytes are retained once. [reference.py](reference.py)
predicts those bytes from the row model and event-driven target, skipping
holds within countdowns. It supplies no input to the running HDL test.

To inspect a selected case in a Python session, use the following code.

```python
from experiments.rows_i2c import cases, replay, run

lines = run.seven.unpack(run.EVIDENCE).splitlines()
for case, line in zip(cases.cases(), lines, strict=True):
    if case.name == "write_read-delay-2-1":
        trace, report = replay.measured(case, line)
        print(report["errors"], replay.capture(case, trace, report))
```

## Run the hardware checks

Use the [locked workbench and PDK](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild).
Inside `protocol-emulator-asic-workbench:2026-07-29`, run from the
repository root with networking disabled and fresh output paths.
The dual RTL run uses up to three CPUs and 3 GiB. An optional
`--only icarus --smoke` selects a 95-case diagnostic run. Only complete
streams qualify for packaging.

```sh
python -Bu -m experiments.rows_i2c.simulate --out build/rows_i2c_full
python -Bu -m experiments.rows_i2c.run --simulation build/rows_i2c_full --out build/rows_i2c_rtl_record
```

The second command gives `PASS_ROWS_I2C_RTL` when both simulators agree
with the host replay. For the functional gate run, use one CPU and the
selected B1 route from [E0126](../../evidence/E0126-rows-route/result.json).
Both the simulation and packaging check its identity.

```sh
nl=build/routed_pareto/rows-a/b1/src/runs/routed/final/nl
nl=$nl/tt_um_khangelani_protocol_emulator.nl.v
hash=$(python -Bc 'import json, pathlib
r = json.loads(pathlib.Path("evidence/E0126-rows-route/result.json").read_bytes())
print(r["routes"][r["selected"]["b1"]]["files"]["nl_v"])')
python -Bu -m experiments.rows_i2c.simulate --out build/rows_i2c_gates \
  --pdk-root build/local-gl/pdk --netlist "$nl" --qualified "$hash"
python -Bu -m experiments.rows_i2c.run --simulation build/rows_i2c_full \
  --gates build/rows_i2c_gates --out build/rows_i2c_record
```

The gate run uses Icarus with functional cells and the pinned SRAM models.
The full result requires all three independent streams to agree. The
[cocotb adapter](../../test/test_rows_i2c_public.py) uses the existing
[bus](../i2c/public_bus.py), [scripted target](../i2c/target.py) and
[oracle](../../tools/i2c_oracle.py) on the 5 ns grid. The gate test
omits annotated delays. All bus timing assumes a 20 ns core period and
ideal digital pull-ups.
