# SPDX-License-Identifier: Apache-2.0
"""Exercise the G2 public transport with the seven-operation images."""
import json
import os
from pathlib import Path

import test_i2c_general_public as g2

from experiments.seven_i2c.cases import cases, pack, removed
from tools.i2c_oracle import assess


async def bus_case(dut, case):
    words, payloads = case.load()
    if not case.warm:
        g2.initialise(dut)
        await g2.edge(dut, rst_n=0, ena=0)
    await g2.load_and_check(dut, words, payloads)
    target = g2.Target(case.intent, response=case.response, stretches=case.stretches,
                       glitch_release=1 if case.name == "negative-sda-high-glitch" else None)
    events = await g2.run_bus(dut, target, bound_ticks=8000000, extended_pc=True)
    # No earlier execution is needed to release SCL/SDA and establish
    # marker zero. Keep the reset observation in the archive as well.
    assert events[0]["t"] == 0 and events[0]["oe"] == 0
    assert (events[1]["t"], events[1]["oe"], events[1]["out"], events[1]["bus"]) == (4, 28, 0, 3)
    trace = [dict(r, t=r["t"]-4) for r in events[1:]]
    report = assess(trace, case.intent)
    errors = sorted({e["kind"] for e in report["errors"]})
    if case.warm:
        assert (trace[0]["rx"], trace[0]["rx_valid"]) == (0x5a, 0)
    assert errors == list(case.errors), (case.name, errors, report["errors"][:4])
    return pack(case, events)


async def seven_public(dut):
    stage = Path(os.environ["I2C_GENERAL_RECORD_DIR"])
    with (stage/"events.jsonl").open("x", encoding="ascii") as output:
        for n, case in enumerate(cases(os.environ["I2C_GENERAL_SMOKE"] == "1"), 1):
            row = await bus_case(dut, case)
            output.write(json.dumps(row, separators=(",", ":"))+"\n")
            if n % 25 == 0:
                output.flush()
                dut._log.info("checked %d public transactions", n)
    observations = {}
    for op, words in removed().items():
        g2.initialise(dut)
        await g2.edge(dut, rst_n=0, ena=0)
        await g2.load_and_check(dut, words, {1: 0xa5, 4: 0x5a})
        rows = []
        for _ in range(3):
            await g2.edge(dut)
            row = [int(p.value) for p in (dut.uo_out, dut.uio_out, dut.uio_oe)]
            assert row == [0xe0, 0, 0], (op, row)
            rows.append(row)
        observations[op] = rows
    (stage/"removed.json").write_text(json.dumps(observations))
