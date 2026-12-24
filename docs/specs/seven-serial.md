# G44. Can seven operations run the original serial workloads?

20 December 2026. Prospective test of the isolated
[E0072](../../evidence/E0072-isa-pareto-ablation/README.md)
`minimal_complete_7op` engine. It retains `SET`, `WAIT`, `WAIT_PIN`, `LOOP`,
`DRIVE`, `SAMPLE` and `HALT`. Keep the 128-word program store, the public
loader, both payload registers and the two input stages unchanged.
Test the two removed serial encodings as faults. Keep the qualified
production files and all historical evidence fixed.

Use the G2 pin contracts with one program per direction and timing
profile, or per SPI mode and bit order. Vary payloads independently
through the public registers and external pins. Require clean
load, readback, an idle handoff and fresh result validity. Observe only
public pins for the end-to-end comparison. Report changes in program
counter, internal sampling schedule and host interface separately.

## Four SPI modes

Replay the exact 1,052 transfers from
[the original public comparison](../../test/test_spi_timed_gpio.py).
Use both orders, 25 clocks per half and the original
[held response](p-spi-host-4mode.md). Compare pin, state and
result traces against the compact10 records and check the original
[wire oracle](../../tools/spi_four_mode_oracle.py). Expect 1,048
accepted transfers and four edge-only rejections. Count these by mode,
since most of the byte sweep covers only modes 1 and 3. Extend the
checks with unfavorable response timing and deliberate sampling errors.

## Two UART frames

- Check [transmit](p-uart-tx-8n1.md) from the first enabled tick,
  including both start edges, all bit widths, stop holds and HALT.
  Compare the E0072 program against this stronger test, even if the
  original midpoint decoder accepts its bytes. Keep any counterexample.
  Report the original dummy RX-valid probe at the first eighth-bit
  launch separately. The reference burst writes the result on the
  same edge that changes TX. A split sample may change that timing.
- Check [receive](p-uart-rx-8n1.md) at the required 434 clocks per bit
  and the four-clock stress point. Use [frame timing](../../tools/uart_rx_oracle.py)
  at all four start phases. Require the correct two result commits and
  HALT at their specified edges. Test dummy TX ownership separately
  from the raw sampling instants. On this engine a `SAMPLE` cannot
  simultaneously enable a pin. Try the exact center schedule and the
  exact pin schedule, and count any deviation from the original in each.
  Isolate a one-tick sample displacement with deliberate input changes.
- Use the unchanged [host reader](../../tools/uart_rx_host_service.py)
  with the [bounded service rule](p-uart-rx-host-service.md).
  Check last-safe copies, loss after overwrite and quarantine of invalid
  results. Include bad first and second stops, a false start, missing
  frames, interruption and a fresh batch after reset and reload.
  Separate arbitrary-byte reasoning or exhaustive reduced-period tests
  from explicitly simulated pairs at 434 clocks per bit.

## Comparison and evidence

Use Icarus and Verilator for the RTL, and replay representative cases
or the full set on the [E0096 repaired seven-operation netlist](../../evidence/E0096-repaired-routes/README.md)
with the same public observations. Require identical observations for
matched runs. Preserve images, stimulus and observation identities,
the failed controls, and an offline check of the compact evidence.
An omitted check or incomplete run cannot count as a pass.
All timing is discrete at the 50 MHz target. The experiment excludes
physical delay, baud drift, analog behavior, production replacement
and claims of a global minimum. I²C is a separate experiment.

### Decoder sensitivity

Reading the generator before simulation suggests a possible collision.
The constant replacing the burst-enable signal also feeds phase decode.
Alongside the original faults, try valid legacy bursts with the period
high bits set. Count which period and pin choices can reach a phase
operation and test whether a misread stream can finish successfully.
Do not extend the historical sample of rejected words to all encodings.
