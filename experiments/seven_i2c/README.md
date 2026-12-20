# Seven-operation I²C qualification

[Contract](../../docs/specs/seven-i2c.md) · [Findings](../../evidence/E0115-seven-i2c/README.md) ·
[Decision](../../docs/decisions/0117-seven-i2c.md)

## Replay the archive

Run from the repository root with Python 3.11 or newer. These commands
use the standard library. They verify the production lock, rebuild the
images and proof tables, check all three simulation receipts and replay
the scripted target and the G2 oracle on the retained public events.

```sh
python -B -m experiments.seven_i2c.run
python -B test/test_seven_i2c.py -v
```

To inspect an individual transaction, the following snippet prints its
errors and receive sample offsets. Use `write_read-edge-1` for the
unmodified image or `write_read-delay-2-1` for the detection control.

```python
import json
from experiments.seven_i2c import cases, replay, run

name = "write_read-delay-2-1"
raw = run.unpack(run.EVIDENCE.parent)
for case, line in zip(cases.cases(), raw.splitlines(), strict=True):
    if case.name == name:
        record = json.loads(line)
        trace, report = replay.inspect(case, record)
        byte, offsets = replay.capture(case, trace, report, record[2])
        print(name, replay.errors(report), hex(byte), offsets)
```

[cases.py](cases.py) takes the two substitution strings directly from
the E0072 test. The original G4 case records supply the transaction
intents, input timing and expected error categories. The public bus
events themselves are generated in simulation. [bench.py](bench.py)
uses the G2 loader, full program readback, two disabled input flushes,
target, public status selectors and 5 ns event transport. Each archived
row stores the name, instruction hash, TX0, TX1 and event list in
`cases.FIELDS` order. The first row precedes the judged interval.
The compressed archive stores the common set once. Each simulator
independently produces and hashes the full uncompressed stream.

For each original case, `replay.reference_trace` also restores the
old G2 controller timing. It undoes the extra instruction address and
the shortened WAIT, releases SCL for the old STEP slot and runs the
target again. This extra check uses the G4 trace digest after the run.
The target receives no expected controller events.

## Repeat the hardware checks

Use the [locked workbench and PDK preparation](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild).
Use the E0096 `seven-triple` repair under `rebalance-seven-d`. Its
functional netlist must have SHA-256
`f09b49289796e8f03c799a00d0c6a34ec4e2958ea1ea3f1fbc7b08d1fe8f501a`.
The earlier `seven` route has a different file. The runner verifies
the netlist, three cell libraries and both SRAM models.

Inside `protocol-emulator-asic-workbench:2026-07-29`, from the repository
root with networking disabled, three CPUs and 3 GiB of memory, run the
following commands. Each output directory must be fresh.

```sh
nl=build/routed_pareto/rebalance-seven-d/minimal_complete_7op
nl=$nl/src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v
python -Bu -m experiments.seven_i2c.simulate --out build/seven_i2c_all \
  --pdk-root build/local-gl/pdk --netlist "$nl"
python -Bu -m experiments.seven_i2c.proof --out build/seven_i2c_proof
python -Bu -m experiments.seven_i2c.align --out build/seven_i2c_alignment
python -Bu -m experiments.seven_i2c.run --simulation build/seven_i2c_all \
  --formal build/seven_i2c_proof --alignment build/seven_i2c_alignment \
  --out build/seven_i2c_record
```

Adding `--smoke --only icarus` to the simulation command runs a shorter
diagnostic set. Packaging requires all three complete simulator runs.
[proof.py](proof.py) checks the opcode restriction on the engines and
the input transport. [align.py](align.py) compares the full receive
programs with the old G2 binaries. [replay.py](replay.py) checks the
observed samples, deadlines, warm load and negative controls. A complete
replay prints `PASS_SEVEN_I2C_PUBLIC`.

The programs use ideal digital open-drain resolution and a 20 ns core
clock. The formal runs assume correct instruction fetch. Functional gate
simulation has no annotated delays. Hardware loaders must isolate the
target during loading as described in the [G2 specification](../../docs/specs/p-i2c-controller-100k.md).
