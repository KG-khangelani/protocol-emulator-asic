# The earlier 0x22 chip

These files are the exact inputs of the earlier entry, interface ID 0x22, kept at the
path each one had. The current chip in `src/` (ID 0x24) is made from them by
[`experiments/frame_unit/rtl.py`](../../experiments/frame_unit/rtl.py) and
[`experiments/two_channel/rtl.py`](../../experiments/two_channel/rtl.py).

The released evidence, the judge audit and most older tests check the 0x22 chip and
expect it in `src/`. This makes a separate copy of the last commit with these files in place:

```sh
python tools/use_0x22.py --out build/0x22
cd build/0x22
```

There, `tools/verify_v1_release.py` works as before after its
[setup](../../README.md#run-the-judge-audit). So do `make check` and `make test`, which need the
[locked Docker workbench](../../tools/workbench/README.md).
`tools/production-profile.json` still locks these files. The layout workflows for the
earlier chips (`gds-g1`, `gds-g2`, `gds-sram`) must be started on the `v1.0.0` tag.
Run `tools/check_isa_spec_conformance.py --write-evidence` only in the copy: it records the hashes of `src/`.
