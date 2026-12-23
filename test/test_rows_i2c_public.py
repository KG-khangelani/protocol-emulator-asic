# SPDX-License-Identifier: Apache-2.0
"""Public B1 wrapper for the existing event-driven G2 bus fixture."""
import json
import os
from pathlib import Path
import sys

if os.getenv("ROWS_I2C_BUS") == "1":
    import cocotb
    from test import edge, initialise
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / "tools")]
    from experiments.i2c.public_bus import run_bus
    from experiments.i2c.target import Target
    from experiments.rows_i2c.cases import cases, loader, pack
    from tools.i2c_oracle import assess

    async def transaction(dut, case):
        if not case.warm:
            initialise(dut)
        for step in loader(case):
            dut.ui_in.value = step["ui_in"]
            dut.uio_in.value = step["uio_in"]
            await edge(dut, rst_n=step["rst_n"], ena=step["ena"])
            for signal, expected in step["expected"].items():
                assert int(getattr(dut, signal).value) == expected, (case.name, step, signal)
        target = Target(case.intent, response=case.response, stretches=case.stretches,
                        glitch_release=1 if case.name == "negative-sda-high-glitch" else None)
        rows = await run_bus(dut, target, bound_ticks=8000000, extended_pc=True)
        record = pack(case, rows)
        old = 0x5a if case.warm else 0
        assert record[4][0] == [0, 0, 0, "RUN", 0, old, 0, 0, 0, 3]
        assert record[4][1] == [4, 0, 28, "RUN", 1, old, 0, 0, 0, 3]
        report = assess([dict(r, t=r["t"]-4) for r in rows[1:]], case.intent)
        assert tuple(sorted({e["kind"] for e in report["errors"]})) == case.errors, (
            case.name, report["errors"][:5])
        return record

    @cocotb.test()
    async def rows_public(dut):
        path = Path(os.environ["ROWS_I2C_EVENTS"])
        with path.open("x", encoding="ascii") as output:
            for n, case in enumerate(cases(os.environ["ROWS_I2C_SMOKE"] == "1"), 1):
                record = await transaction(dut, case)
                output.write(json.dumps(record, separators=(",", ":"))+"\n")
                if n % 25 == 0:
                    output.flush()
                    dut._log.info("checked %d B1 bus transactions", n)
