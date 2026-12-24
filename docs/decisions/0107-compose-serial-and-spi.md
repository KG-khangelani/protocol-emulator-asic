# D107. Carry a serial decision into the SPI service path

20 December 2026 · [G32](../specs/serial-spi.md) · [E0104](../../evidence/E0104-serial-spi/README.md)

Use the program address to remember which reply to send. Each
classification leaf has a separate SPI retry path. With two preloaded
payload bytes the 126-word program handles nine-bit even parity, signals
READY and answers repeated external requests with no host write or reset.
The exercised stream reached 1,024 requests. A different image that
recognizes printable ASCII uses all 128 words.

Use the one-tick DONE pulse to qualify RX in this resident application.
Waiting for HALT would stop useful service. Checking RX-valid alone
accepted a stale byte after an invalid serial stop. The host must be
able to observe completion if it needs the received values.

The peer observes a schedule for serial, selection, trailer and retry.
There is no concurrent reception or queue. Charge the 36-word service
tail for every answer leaf before predicting that a larger classifier
can supply a reply.
