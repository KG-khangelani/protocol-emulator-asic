# SPDX-License-Identifier: Apache-2.0
"""B1 full-top compact transfer with target isolation and public readback."""
import json
import os
from pathlib import Path
import sys

if os.getenv("COMPACT_I2C_BUS") == "1":
    import cocotb
    from cocotb.triggers import Timer
    from test import edge, initialise
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root/"tools")]
    from experiments.compact_i2c import cases
    from experiments.i2c.public_bus import run_bus
    from experiments.i2c.target import Target
    from tools.i2c_oracle import assess

    async def registers(dut, case, rx, valid):
        tx = cases.prior.payloads(case)
        for selector, value in ((1, tx["TX0"]), (2, rx), (3, valid), (4, tx["TX1"]),
                                (7, 0xb1), (8, 128), (9, 0)):
            dut.ui_in.value = 0x60+selector
            await Timer(1, unit="ps")
            assert int(dut.uo_out.value) == value, (case.name, selector, value)
        dut.ui_in.value = 0
        await Timer(1, unit="ps")

    async def transaction(dut, case):
        if not case.warm:
            initialise(dut)
        for step in cases.loader(case):
            dut.ui_in.value = step["ui_in"]
            dut.uio_in.value = step["uio_in"]
            await edge(dut, rst_n=step["rst_n"], ena=step["ena"])
            for signal, expected in step["expected"].items():
                assert int(getattr(dut, signal).value) == expected, (case.name, step, signal)
        old = 0x5a if case.warm else 0
        await registers(dut, case, old, 0)
        target = Target(case.intent, response=case.response, stretches=case.stretches,
                        glitch_release=1 if case.name == "negative-sda-high-glitch" else None)
        rows = await run_bus(dut, target, bound_ticks=8000000, extended_pc=True)
        await registers(dut, case, rows[-1]["rx"], rows[-1]["rx_valid"])
        record = cases.pack(case, rows)
        assert record[4][0] == [0, 0, 0, "RUN", 0, old, 0, 0, 0, 3]
        assert record[4][1] == [4, 0, 28, "RUN", 1, old, 0, 0, 0, 3]
        report = assess([dict(r, t=r["t"]-4) for r in rows[1:]], case.intent)
        assert tuple(sorted({e["kind"] for e in report["errors"]})) == case.errors, (
            case.name, report["errors"][:5])
        return record

    @cocotb.test()
    async def rows_public(dut):
        with Path(os.environ["ROWS_I2C_EVENTS"]).open("x", encoding="ascii") as output:
            for n, case in enumerate(cases.cases(os.environ["ROWS_I2C_SMOKE"] == "1"), 1):
                record = await transaction(dut, case)
                output.write(json.dumps(record, separators=(",", ":"))+"\n")
                if n % 20 == 0:
                    output.flush()
                    dut._log.info("checked %d compact bus transactions", n)
