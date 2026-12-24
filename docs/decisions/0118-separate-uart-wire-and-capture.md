# D118. Report UART wire timing and register timing separately

20 December 2026 · [G44](../specs/seven-serial.md) ·
[E0116](../../evidence/E0116-seven-serial/README.md)

Keep the seven-operation E0072 engine as an experimental comparison.
Keep the production lock and existing public examples unchanged.
The SPI controller can reuse its eight original binary images. The
UART programs need an explicit choice of which observations to match.

- For UART transmit, require the exact two-frame wire schedule from
  the first enabled clock. The original E0072 example decodes at
  midpoints but starts one tick early and halts one tick late.
  Use the 40-word replacement for the wire comparison. Its dummy RX
  valid flag rises one tick after the old eighth-bit probe. Count the
  probe as a failure of strict equivalence.
- For UART receive, use `pin434` when the dummy output must remain
  released until the original enable edge. The first bit is sampled
  one clock late, inside the held input cell. Use `center434` when
  all sixteen center samples matter and the dummy pin may turn on
  one tick early. Both retain the two result commits, stop checks,
  final status `0xa7` and bounded host service. The full HALT PC is 39.
  Programs that inspect intermediate PCs or decode exact fault
  addresses need the new map.

Report the SPI comparison, the UART wire and host results, and the
strict UART differences together. Seven operations do not reproduce
every old UART observation. The experiment makes no global minimum
or physical replacement claim. Treat [I²C](../specs/p-i2c-controller-100k.md)
as a separate part of the shared-controller question.
