# Use 255 words on the isolated A1 and A2 engines

[Interface and timing](../../docs/specs/dense-store.md) ·
[Measurements](../../evidence/E0118-dense-store/README.md) ·
[Store proofs](../dense_formal/README.md)

Use the repository root and fresh destinations below `build/`.
A1 retains the nine families of v1. A2 omits manual step and burst.
Their **experimental** targets are `dense255-a1` and `dense255-a2`.
The 0x22 loader and the physical submission have not changed.

```sh
python -B -m experiments.dense_store.firmware --kind full --example training --out build/train253
python -B -m experiments.dense_store.firmware --kind seven --example crossing --out build/cross131
python -B -m experiments.dense_store.assembler build/cross131/program.asm --kind seven --all-bytes --out build/full-load
python -B -m experiments.dense_store.rtl --kind full --out build/a1-src
```

Try `--example staircase` for a 255-word walk to HALT at PC 254.
The assembly syntax after the target line uses the v1 instruction
fields. A2 rejects removed operations. Each example writes assembly,
little-endian binary, a listing, metadata and a complete public
load plan. The loader checks the ID before the first write. First
touches initialize in order and clear untouched lanes. The compact
plan skips other zero bytes after a reset and still reads **every**
byte. Apply patches with explicit writes, including every intended
zero. Never apply that omission rule to a patch.

Use the Python model to run an image, watching the same public
registers as the hardware bench.

```python
import json
from pathlib import Path
from experiments.dense_store.model import Device

image = json.loads(Path("build/cross131/program.json").read_bytes())
chip = Device("seven")
chip.load_program(image)
for _ in range(11):
    outputs = chip.tick()
    print(chip.read_runtime_register(6), outputs["uio_out"], outputs["uio_oe"])
```

The first two PCs after each of the first two edges are 126 and 127.
The loop alternates addresses 127 and 128, falls through to 129, then
jumps down to PC 1 and halts. A low five-bit status alone would
confuse these addresses with other banks.

## Reproduction

```sh
python -B -m experiments.dense_store.run
python -B -m experiments.dense_store.run --out build/dense-model --compare
python -B -m unittest test.test_dense_store test.test_dense_formal
```

The first command reconstructs the required contracts and compares
the retained reports. The second also writes all model rows. A row
contains three input bytes (reset/enable, UI and UIO) and eight expected
bytes (UO, UIO value, UIO enable, PC, count, error, RX and valid).
The two low bits of the first byte are reset released and enable,
respectively. During writes only, ignore the value on undriven UIO.

Use the [pinned workbench](../../tools/workbench/) for actual RTL
and formal reruns. It contains the simulators and solvers. The
two vendor model files are checked against the production record.

```sh
ulimit -c 0
python -Bu -m experiments.dense_formal.run --out build/new-store-proofs --compare
python -Bu -m experiments.dense_store.run --out build/new-store-rtl --eda --compare
```

The first command runs the store and public top proofs. The second
executes both simulations, the two long-program inductions and eight
deliberate RTL failures. A failed compile or a different first mismatch
does not count. `ulimit -c 0` avoids writing core dumps during those
intentional failures. No production source is generated in place.
