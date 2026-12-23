# Unmerged receipts from the 20 December 2026 session

Outputs that existed only in the session's untracked `build/` folder, saved
as found. They have not been folded into the evidence records or re-verified.

| Folder | What it records | Goal |
|---|---|---|
| `rows-gates-a` | B1 public replay on both RTL simulators and the routed gates | G54 |
| `rows_i2c_gates` | 1,435 I2C cases on the routed gates. Its event stream hash equals the archived [E0127](../E0127-rows-i2c/README.md) stream, so it is not repeated | G55 |
| `compact_i2c_gates` | Compact I2C cases on the routed gates, with the event stream (recompressed with xz) | G56 |
| `b2-pairs-b` | All 65,536 byte pairs at periods 16 and 434 | G58 |

`experiments/payload_exchange/pairs.cpp` and `pairs.py` were edited after the
`b2-pairs-b` run. No later run was found, so that result does not cover them.
