# D127. Detect a missing SPI edge by timing how long the old level survives

20 December 2026 · [Contract](../specs/rows-standalone.md)
· [E0125](../../evidence/E0125-rows-standalone/README.md)

Use a two-clock dwell test on ages 15 and 16 of each half. If the
old level and selection survive both samples, the clock has stalled.
Enter the row that drops MISO and sets STALL. If either signal
changes, enter the guarded start of the next half. The guard checks
the new level and selection before any new transfer is committed.
Use explicit TAKE positions so a retry overwrites all old bits.

This reaches the earliest possible release and HALT on B1 for the
exact waveform. It spends 67 words, accepts independent widths of
15 or 16, and tolerates 29 arbitrary MOSI samples at each bit start.
RX-valid can remain high on cancellation. Only DONE authorizes
consumption of the received byte. The same hazard applies to
consumers of the older target.

Keep this program as the reference for the strict B1 contract.
Programs using another chip-select policy, sampling point or
requester timing need independent validation. The instruction-set
minimum on 0x22 is unchanged.
