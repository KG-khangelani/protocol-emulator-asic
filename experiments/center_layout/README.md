# Centered byte decisions on A2

[Contract](../../docs/specs/center-layout.md) · [Proof](PROOF.md) ·
[Evidence](../../evidence/E0123-center-layout/README.md) ·
[Compiler](firmware.py) · [Raw checker](certificate.py)

The compiler accepts a JSON array of 256 integers, each 0 or 1,
indexed by command byte. A one selects TX0 and a zero selects TX1.
It uses the A2 loader and seven operation classes. Each relevant data
bit is observed at its center. The two original SPI services occupy
80 words. With the other fixed words included, at most 164 remain
for decisions. The complete 255-word example fills that allowance.

## Build and inspect

Use Python 3.11 or later from the repository root. Choose fresh
output directories. The first command builds the full example and
the second reuses its table with a 434-clock cell.

```sh
python -B -m experiments.center_layout.firmware --out build/center-16
python -B -m experiments.center_layout.firmware --table build/center-16/table.json --period 434 --yes 0x96 --no 0x69 --out build/center-434
python -B -m experiments.center_layout.firmware --worst --markers --out build/center-markers
```

Use `--worst` without `--markers` to see the capacity rejection.
The marker harness replaces both SPI services. It pulses pin 4 for
false or pin 5 for true, then listens again. For the actual service
the first pulse is instead READY on pin 4, held through retries, and
pin 5 means DONE. Check the device ID `0xa2` before loading. Isolate
the peripheral drivers for the whole transfer, follow the generated
write and readback plan and give two disabled idle clocks.

For a serial start at public tick 0, keep CS high and SCK low.
Use a low start, eight LSB-first data cells and a high stop with
even period P in 8…512. Supply bit i at tick `(i+1)P + P/2`.
READY appears at `9P + P/2 + 4` including the input registers.
Keep serial high. After the whole stop and six more idle clocks
send the [G32 request](../serial_spi/README.md#run-one-service).
As there, rely on DONE for the current RX. A stale valid flag can
survive a malformed frame or an interrupted exchange.

For an arbitrary table, get the size before asking the assembler to
build a full image.

```python
import json
from pathlib import Path
from experiments.center_layout.certificate import price

table = json.loads(Path("build/center-16/table.json").read_bytes())
print(price(table)["complete"])
table[0x0b] ^= 1
print(price(table)["complete"])
```

## Replay

The host checks below require only the standard library. The first
regenerates the prices, assembly rejections, raw routes, model vectors
and required RTL receipt and compares the recorded bytes. The second
includes all one-tick data disturbances in the 16-clock example.

```sh
python -B -m experiments.center_layout.run
python -B test/test_center_layout.py -v
```

For a fresh RTL comparison, use the locked
`protocol-emulator-asic-workbench:2026-07-29` at the repository root
with networking disabled. The checked run used three CPUs and 3 GiB.
The [public A2 bench](../dense_store/public.sv) and two checked SRAM
models exercise the top in Icarus and Verilator.

```sh
python -Bu -m experiments.center_layout.run --eda --out build/center-public
```

Omit `--eda` for a model-only run that writes `center.hex` and a
separately labeled result. The function `run.vectors(out)` also
regenerates that file in an existing directory. Its `trace` entry
contains counts, starting offsets and SHA-256 of the decoded bytes.
