# An IN token recognizer and a timed NAK in one store

[Contract](../../docs/specs/token-reply.md) · [Measurements](../../evidence/E0094-token-reply/README.md)

Use this as a digital simulation fixture. The input pair uses one-hot
K and J on UIO 0 and 1. Both low means SE0. The idle value is 2.
Only one side owns the lines. Read back the program with the peer
isolated, apply the two disabled flush clocks and leave the line idle
for six clocks before the first K. After a transaction provide 260
released, idle clocks. The peer must remain released during a reply.

```sh
python -B -m experiments.token_reply.firmware --address 42 --endpoint 2 --out build/my-in
python -B test/test_token_reply.py
python -B -m experiments.token_reply.run --out build/in-model --compare
```

Python 3.11+ and the standard library suffice for these commands. Use
a fresh output directory each time. The first command writes assembly,
binary, a public load and readback plan, a listing, cost and parameters.
An address or endpoint change needs a new program. TX0 and TX1 are unused.
The model run verifies the full address and field sets, checks the timing
bounds, probes the guard and prepares the two simulation streams.

For the actual simulations and formal jobs use the
[locked workbench and checked PDK models](../resident_io/README.md#reproduce).

```sh
python -B -m experiments.token_reply.run --out build/in-digital --pdk-root build/local-gl/pdk --compare
```

Pass `--gpio-netlist PATH` with the eleven-buffer
[E0092](../../evidence/E0092-routed-controls/README.md) netlist to repeat
the additional gate comparison. Only Verilator runs the large sweep.
The other backends test the selected cases and both original failure
controls. A passing run requires that the deliberately premature reply
fail its output assertion.

The peer transmits quantized digital symbols under one clock. A single
late line change or a conflict during transmit can leave a full reply
on the pins. This fixture lacks collision protection and USB electrical
signaling. Do not attach it to a bus.
