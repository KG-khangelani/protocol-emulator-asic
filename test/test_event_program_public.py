# SPDX-License-Identifier: Apache-2.0
"""Independent clock-by-clock expectations for runtime-reloaded event programs."""
import json
import os
from pathlib import Path
import sys

import cocotb

from test import edge, initialise

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assembler import load_plan
from tools.event_program import compile_program


# (first edge to present a raw input byte, value), drive windows inclusive,
# first HALT edge. Inputs arrive before their named rising edge.
CASES = [
    ("detector", "complete", [(1, 3)], [(4, 10, 16, 16), (13, 14, 32, 32)], 16),
    ("detector", "no-ready", [], [], 10),
    ("detector", "ready-too-late", [(8, 3)], [], 10),
    ("detector", "last-ready-last-done", [(7, 1), (21, 3)], [(10, 16, 16, 16), (24, 25, 32, 32)], 27),
    ("detector", "last-ready-late-done", [(7, 1), (22, 3)], [(10, 16, 16, 16), (24, 26, 64, 64)], 28),
    ("feed_fixture", "simultaneous-primary-wins", [(1, 12)], [(4, 4, 16, 16)], 6),
    ("feed_fixture", "last-primary", [(3, 4)], [(6, 6, 16, 16)], 8),
    ("feed_fixture", "late-primary-last-backup", [(4, 4), (7, 12)], [(10, 11, 32, 32)], 13),
    ("feed_fixture", "both-late", [(4, 4), (8, 12)], [(10, 13, 64, 64)], 15),
    ("remap", "active-low-mixed-outputs", [], [(2, 6, 1, 3)], 8),
]


@cocotb.test()
async def event_programs_reload(dut):
    assert not hasattr(dut, "engine_instruction")
    records = []
    for spec_name, name, arrivals, windows, halt in CASES:
        if spec_name == "remap":
            spec = {"schema": "event-program-v1", "inputs": {"ready": 7}, "outputs": {"a": 0, "b": 1},
                    "body": {"await": {"input": "ready", "level": 0, "timeout": 0, "miss": {},
                                       "match": {"pulses": [{"drive": {"a": 1, "b": 0}, "ticks": 5}]}}}}
        else:
            spec = json.loads((ROOT / "experiments/event_program" / f"{spec_name}.json").read_bytes())
        _, image, cost = compile_program(spec)
        initialise(dut)
        for step in load_plan(image)["steps"]:
            dut.ui_in.value = step["ui_in"]
            dut.uio_in.value = step["uio_in"]
            await edge(dut, rst_n=step["rst_n"], ena=step["ena"])
            for port, expected in step["expected"].items():
                assert int(getattr(dut, port).value) == expected, (name, step["action"], port)
            if step["host_drives_uio"]:
                assert int(dut.uio_oe.value) == 0
        changes = dict(arrivals)
        assert halt <= cost["max_accepted_edges_to_halt"]
        trace = []
        for n in range(1, halt + 4):
            if n in changes:
                dut.uio_in.value = changes[n]
            await edge(dut)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            mode = int(dut.uo_out.value) >> 6
            expected = next(((value, mask) for lo, hi, value, mask in windows if lo <= n <= hi), (0, 0))
            assert (out, oe) == expected, (name, n, out, oe, expected)
            assert mode != 3 and (mode == 2) == (n >= halt), (name, n, mode)
            trace.append([n, out, oe, mode])
        records.append(dict(case=name, program=spec_name, halt=halt, trace=trace,
                            binary_sha256=image["binary_sha256"]))
    Path(os.environ["EVENT_TRACE"]).write_text(json.dumps(records, separators=(",", ":")) + "\n")
