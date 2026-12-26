# D135. The entry becomes the USB and Ethernet chip, 0x23

26 December 2026 · [Specification](../specs/frame-unit.md) ·
[Results](../../experiments/frame_unit/README.md) · [Board runs](../../evidence/E0133-frame-board/README.md)

**Replaced the same day by [D136](0136-switch-the-entry-to-0x24.md), before it was merged.** The set-up of the
files below is still in use.

The owner chose to switch the entry from the 0x22 chip to 0x23. The page of rules
names low-speed USB and 10 Mbit/s Ethernet as stretch goals, and 0x22 supports neither.

`src/`, `info.yaml` and the flow files now hold 0x23. They have the same chip sources as
the [staged build](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51836779007) that passed every check. The project title loses its "- G2".

The 0x22 inputs move to [`reference/0x22`](../../reference/0x22/README.md) and stay locked.
About 260 scripts and tests read them from `src/`, so they run in a copy of the repository
with those files put back (`tools/use_0x22.py`). None of that evidence is reissued or
claimed for 0x23.

Known costs: 0x23 has 2.4 ns of setup margin where 0x22 has 5.6 ns at a slower clock, it has fewer
kinds of evidence, and the website still describes 0x22. Commit `99596a8` stays a valid
entry to return to.
