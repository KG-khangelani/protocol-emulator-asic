# D71 — Retain the full SPI edge sweep

On 3 December 2026 we tested whether 20 ranked requester schedules could
reliably expose the worst observed SPI release when changing commands.
The fitted tree missed the worst release on both held-out commands in
Icarus and in the submitted netlist. Clock-edge proximity also missed
the netlist maximum for both commands.

Keep the 960-schedule regression. Use the three archived peak schedules
for fast debugging. Reconsider learned prioritization when an independently
held-out requester or new firmware image provides evidence of transfer.
[E0069 measurements and replay](../../evidence/E0069-spi-test-selection/README.md)
