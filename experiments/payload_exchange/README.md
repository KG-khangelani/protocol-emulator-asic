# G58 · Two live bytes on B2

Read [the transport](../../docs/specs/payload-exchange.md) and
[the result](../../evidence/E0132-payload-exchange/README.md) first.

| File | Purpose |
|---|---|
| [firmware.py](firmware.py) | The 102-row program for 16 or 434 clocks per UART bit |
| [peer.py](peer.py) | Raw UART and SPI peer with absolute pin deadlines |
| [workloads.py](workloads.py) | Interruptions, limits, errors and three broken programs |
| [certificate.py](certificate.py) | Source of every transmitted bit on every path |
| [pairs.py](pairs.py), [pairs.cpp](pairs.cpp) | All 65,536 byte pairs on Verilated RTL |

Check the retained record with Python alone:

```sh
python -B -m experiments.payload_exchange.run
python -B test/test_payload_exchange.py -v
```

Repeat the simulations with the [locked workbench](../../tools/workbench/README.md)
tools and a fresh directory under `build/`. The two 65,536-pair runs take a few
minutes and dominate the time:

```sh
python -Bu -m experiments.payload_exchange.run --out build/exchange-fresh --eda --compare
```
