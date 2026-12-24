# Three-program digital OUT monitor

[Contract](../../docs/specs/token-stream.md) · [Measurements](../../evidence/E0093-token-stream/README.md)

Each box below with a word count is a complete, separately loaded chip.
All three use the same ideal clock. The only logic between them is wiring.
A 1 on the first input of the line receiver means K, a 1 on the second
means J. Both low means SE0. Use the joint verdict after the last chip
halts. The other markers have narrower meanings.

```mermaid
flowchart LR
    Peer["Digital peer"] -->|"UIO 0 K, 1 J"| Line["Line receiver<br/>128 words"]
    Line -->|"4 to 0 strobe, 5 to 1 data"| CRC["CRC-5<br/>77 words"]
    Line -->|"4 to 0 strobe, 6 to 2 framed"| Count["Count and join<br/>13 words"]
    CRC -->|"4 to 1 good residue"| Count
    Count -->|"4 accepted, 5 rejected"| Result["Observer"]
```

- A high strobe lasts one cycle. Keep the data valid for the following
  cycle. For the CRC alone, use strobe spacings of 3–75 ticks within a
  field. Leave 80 or more ticks from the final strobe to the first of the
  next field. UIO 4 and 5 pulse for a good or bad residue. The CRC program
  rearms autonomously.
- The line receiver checks SYNC and the OUT PID. It removes stuffed
  reversals and forwards recovered bits. UIO 6 indicates framing success
  and UIO 7 indicates failure. A correct CRC alone cannot establish the
  length, the PID or a well-formed end of packet.
- The joiner counts exactly 16 strobes and then requires the CRC pulse
  and the framing flag. The integrated fixture services the three programs
  between packets with a public TX0 write and two disabled clocks.
  Nothing reads the PC or supplies decoded bits during a packet.
  This is a synthetic common-clock setup. A USB bus needs additional
  physical hardware.

## Build and repeat

Use Python 3.11+ from the repository root. The first two commands run
without external packages. In the new output directory, `firmware/`
contains assembly, binary, listings and public load plans. `before/` and
`selected/` contain the concatenated input/output records and case offsets.

```sh
python -B test/test_token_stream.py
python -B -m experiments.token_stream.run --out build/token-model --compare
```

For the simulation and induction tier, prepare the exact [PDK models and
workbench](../resident_io/README.md#reproduce). Pass the optional
`--gpio-netlist` with the buffered [E0092](../../evidence/E0092-routed-controls/README.md)
netlist to repeat the fourth comparison. The digest is checked before use.
The full sweep runs only in Verilator.

```sh
python -B -m experiments.token_stream.run --out build/token-digital --pdk-root build/local-gl/pdk --compare
```

`--compare` checks only the executed tiers. The retained result records
the three model file digests and simulator and proof versions. See also
the [single address implementation](../token_reply/README.md).
