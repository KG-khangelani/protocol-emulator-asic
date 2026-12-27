# Experiments

| Folder | Contents |
|---|---|
| [`two_channel/`](two_channel/README.md) | **The entry, interface 0x24**: sources, programs, tests, proofs and planted faults |
| [`two_board/`](two_board/) | FPGA image with one channel of 0x24 ([E0134](../evidence/E0134-two-channel-board/README.md)) |
| [`frame_unit/`](frame_unit/README.md) | The one-channel version 0x23, whose serial unit 0x24 uses |
| [`frame_board/`](frame_board/) | FPGA runs of 0x23 ([E0133](../evidence/E0133-frame-board/README.md)) |
| All others | Earlier studies. Most use the 0x22 chip or a variant of it |

Most commands of the earlier studies need the 0x22 files in `src/`. In this version of the repository they stop with
`production input differs`. That is expected. Run them in the copy:

```sh
python tools/use_0x22.py --out build/0x22
cd build/0x22
```

Where such a page names `src/`, read [`reference/0x22/src/`](../reference/0x22/src/).
