# Compile a programmable byte-to-reply service

[Contract](../../docs/specs/byte-reply.md) · [Bounds](BOUNDS.md) ·
[Measurements](../../evidence/E0120-byte-reply/README.md) · [A1/A2 loader](../dense_store/README.md)

From the repository root, with Python 3.11 or newer, use fresh
destinations below `build/`. No third-party Python libraries are needed.

```sh
python -B -m experiments.byte_reply.firmware --out build/pressure
python -B -m experiments.byte_reply.firmware --previous --kind full --out build/irregular
python -B -m experiments.byte_reply.firmware --packing explicit --out build/last-word
```

The default target is the experimental seven-family A2. The second
example uses A1. The example called `previous` is the irregular table
that cost 308 words in E0091. The last example exercises PC 254.
Each command writes the assembly, listing, raw little-endian program,
metadata, complete table and checked public load plan. Check the ID
before sending a single write. These are distinct experimental devices.
The 0x22 production assembler rejects these targets. Hardware reads
raw bytes, so enforce this distinction in the host.

## Write your own rule

For example, grant one response to a sparse set of commands and
use the other for every remaining byte. The generator turns the
following list into a program. Its index is the numeric command
value. The order on pin 7 is least significant bit first.

```sh
python -B -c "import json; print(json.dumps([int(n in (0,7,11,67,135,251)) for n in range(256)]))" > build/rule.json
python -B -m experiments.byte_reply.firmware --table build/rule.json --period 434 --yes 0x96 --no 0x69 --out build/my-rule
```

Use stable, aligned data for every entire cell. Keep CS high and SCK
low until READY and the end of the stop cell. The constant CS level
supplies timing inside the program. A pin change elsewhere within
a cell can change the answer even if every midpoint is correct.
The two payloads may be initialized independently. To change a
payload between sessions, re-enter the loader and rearm. A loading
access restarts the engine.

| Raw pin | Meaning |
|---|---|
| UIO7 | Serial input, high when idle |
| UIO2, UIO0, UIO1 | Active-low CS, SCK and MOSI |
| UIO3 | MSB-first SPI MISO |
| UIO4, UIO5, UIO6 | READY, DONE and ERROR |

Use the [original request and retry timing](../../docs/specs/serial-spi.md).
Read RX on DONE. An invalid command can leave an older valid byte.
The silicon interface, oscillator mismatch and line noise require
their own qualification.

## Check, reproduce or challenge

```sh
python -B -m experiments.byte_reply.run
python -B -m experiments.byte_reply.run --out build/byte-model --compare
python -B -m experiments.byte_reply.run --out build/byte-rtl --eda --compare
python -B test/test_byte_bounds.py
python -B test/test_byte_reply.py
```

The first two commands reconstruct the model, raw decisions,
expected public vectors, monitor hashes, mandatory verdicts and every
disturbance record. Only `--eda` launches the solvers, both RTL
backends, and the independent Verilator sweep. Use the pinned workbench
for it. An expected assertion failure must yield a witness at the exact
step. The model-only output omits RTL verdicts. Compare the decompressed
bytes of `flips.bin.gz` across platforms.

The sweep resets control between trials using an existing read
selector. It never writes a new payload or program. To inspect an
individual raw record, use five bytes at `5*(128*command + 16*bit + phase)`.

```python
import gzip
from experiments.byte_reply.run import EVIDENCE

rows = gzip.decompress((EVIDENCE / "flips.bin.gz").read_bytes())
for phase in (0, 1, 8):
    i = 5*(128*0x20+phase)
    cmd, offset, hi, lo, reply = rows[i:i+5]
    print(hex(cmd), 16+offset, 256*hi+lo, hex(reply))
```

The columns are command, disturbed raw tick since the start edge,
first READY tick and returned byte. Tick zero is the first low start
sample. Bit zero occupies ticks 16 through 31.
