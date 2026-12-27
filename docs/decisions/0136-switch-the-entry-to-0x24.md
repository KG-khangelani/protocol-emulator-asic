# D136. The entry becomes the two-channel chip, 0x24

26 December 2026 · [Specification](../specs/two-channel.md) ·
[Results](../../experiments/two_channel/README.md) · Replaces [D135](0135-switch-the-entry-to-0x23.md)

The switch to 0x23 was ready to merge. The owner chose to wait for the two-channel version
instead. It does everything that 0x23 does, on two channels at the same time, and adds CAN, longer queues, live
loading and a reset that needs no clock. The page of rules puts flexibility first, and
names use of the area and several protocols at once.

`src/`, `info.yaml`, `docs/info.md` and `librelane_plugin_two_channel/` now hold 0x24, written by
`experiments/two_channel/flow/official.py`. The Verilog, the configuration and the flow plugin are the same
bytes as in the [staged build](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51955533834)
that passed every check. The 0x22 inputs stay in [`reference/0x22`](../../reference/0x22/README.md) as D135 set it up.

Known costs: the setup margin at 60 MHz is 0.8 ns where 0x23 has 2.4 ns, 0x24 has not run on an FPGA board,
and the website still describes 0x22. Two entries stay ready to return to: `54b424a` (0x23) and `99596a8` (0x22).
