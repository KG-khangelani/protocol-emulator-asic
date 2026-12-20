# D119. Keep the seven families for paired UART and SPI tests

20 December 2026 · [Workload](../specs/uart-training.md) ·
[Evidence](../../evidence/E0117-uart-training/README.md)

Use SET, WAIT, WAIT_PIN, LOOP, DRIVE, SAMPLE and HALT as the reference
subset for the two tasks below. Keep the protected nine-family engine
and its 0x22 toolchain unchanged.

* Send sixteen training bytes followed by two independently chosen
  live bytes on a single output at 434 clocks per cell.
* In a separately loaded program, handle [last-tick SPI](../specs/spi-deadline.md),
  including its exact release, retry and stationary line limits.

The intersection leaves four feasible masks out of 512. All contain
the same seven families. This gives an application-level reason to
measure the E0072 seven-family derivative, independent of its earlier
assembler survey. The [one-clock UART differences](0118-separate-uart-wire-and-capture.md)
still matter to applications that observe more than this workload.

The minimum depends on program capacity, timing, pin rules and the
instruction alphabet. A spare timed input, an added instruction,
per-payload compilation or a shorter training interval changes the
problem. Compare storage cost separately before choosing a substrate.
