# Two live bytes after a UART training pattern

[Contract](../../docs/specs/uart-training.md) ·
[Proof and measurements](../../evidence/E0117-uart-training/README.md) ·
[Decision](../../docs/decisions/0119-price-two-workloads.md)

Generate loadable firmware for the existing 0x22 interface from the
repository root. Each command needs a fresh destination. Use Python
3.11 or later. The model and assembler need only the standard library.

```sh
python -B -m experiments.uart_training.firmware --kind split --training 16 --tx0 0xa5 --tx1 0x3c --out build/train-demo
python -B -m experiments.uart_training.run --out build/train-model --compare
python -B -m unittest test.test_uart_training
```

The first command writes assembly, binary, disassembly metadata,
payloads, loader steps and cost. Hold all external input samples at
zero. Only UIO0 is driven. From the first active step there is one
high idle cell, 16 frames carrying 0x55, then A5 and 3C, each with
a low start, eight LSB-first bits and a high stop. A bit takes 434
steps. Edge 78,555 halts with the line high. The RX byte and its
valid flag are outside this interface.

Try `--kind burst`, `step` or `split` with 0 to 51 training frames.
The last two choices use a loop per payload. The first advances
the burst payload slot in the engine. `--kind pin --training 5`
uses no WAIT or LOOP and needs pin 7 continuously low. The bounds
on the CLI are the limits of these templates. The proofs cover the
specific images named in the evidence. Use the full engine for
burst, step and pin. The split image also runs on the E0072 seven.

## Regenerate hardware evidence

Use the [pinned workbench](../../tools/workbench/) and the actual
functional production netlist. Obtain the matching cell models and
the repaired E0096 seven-triple netlist using the
[route procedure](../routed_pareto/REPRODUCE.md). The runner checks
the cell, hardware and production identities. Pass the actual paths
in the container.

```sh
python -Bu -m experiments.uart_training.run --out build/train-full \
  --pdk-root build/local-gl/pdk \
  --seven-netlist build/routed_pareto/rebalance-seven-d/minimal_complete_7op/src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v \
  --compare
```

`cells.sv` checks each ROM against a free-running reference.
`effects.sv` supplies local lemmas for the counting proof.
`projection.sv` compares the reduced decoder to a masked reference.
`limit.py` checks finite arithmetic, short constructions and the mask
intersection. The accompanying proof supplies the structural reasoning.
The model alone cannot rerun the solvers or verify gate behavior.
