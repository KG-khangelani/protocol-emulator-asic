# SPDX-License-Identifier: Apache-2.0
"""Public-pin RTL checks for host-serviced restart of an already-loaded program."""
import json
from pathlib import Path
import sys

import cocotb

from test import edge, initialise

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assembler import load_plan
from tools.event_program import compile_program

# Input changes and expected output windows are independent of the software models.
CASES = (
    ("detector", {1: 1, 7: 2, 19: 0, 33: 1, 39: 2, 51: 0},
     ((4, 10, 0x10), (13, 14, 0x20)), 16, 126),
    ("feed_fixture", {1: 4, 7: 0, 33: 4, 39: 0},
     ((4, 4, 0x10),), 6, 118),
)


@cocotb.test()
async def resident_restart_at_public_pins(dut):
    for fixture, input_changes, windows, first_halt, load_edges in CASES:
        spec = ROOT / "experiments" / "event_program" / f"{fixture}.json"
        _, image, _ = compile_program(json.loads(spec.read_bytes()))
        for restart in (False, True):
            initialise(dut)
            steps = load_plan(image)["steps"]
            assert len(steps) == load_edges
            for step in steps:
                dut.ui_in.value = step["ui_in"]
                dut.uio_in.value = step["uio_in"]
                await edge(dut, rst_n=step["rst_n"], ena=step["ena"])
                for port, expected in step["expected"].items():
                    assert int(getattr(dut, port).value) == expected
                if step["host_drives_uio"]:
                    assert int(dut.uio_oe.value) == 0
            arrivals = 0
            for clock in range(1, 65):
                arrivals = input_changes.get(clock, arrivals)
                dut.uio_in.value = arrivals
                dut.ui_in.value = 0xE1 if restart and clock == 30 else 0
                await edge(dut)
                active_windows = windows
                if restart:
                    active_windows += tuple((lo + 32, hi + 32, mask)
                                            for lo, hi, mask in windows)
                expected = next((mask for lo, hi, mask in active_windows
                                 if lo <= clock <= hi), 0)
                actual = (int(dut.uio_out.value), int(dut.uio_oe.value))
                assert actual == (expected, expected), (fixture, restart, clock, actual)
                status = int(dut.uo_out.value)
                assert status & 0x20, (fixture, restart, clock, "program lost")
                assert status >> 6 != 3, (fixture, restart, clock, "FAULTED")
                halted = clock >= first_halt and (
                    not restart or clock < 30 or clock >= first_halt + 32)
                assert (status >> 6 == 2) == halted, (fixture, restart, clock, status)
