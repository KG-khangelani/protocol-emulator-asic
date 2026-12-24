# SPDX-License-Identifier: Apache-2.0
"""Record directly replayable public transactions and check workload contracts."""
from __future__ import annotations

import hashlib
from typing import NamedTuple

from tools.assembler import json_bytes, load_plan
from tools.od128_sim import Od128Chip


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


class Pins(NamedTuple):
    status: int
    value: int
    oe: int

    @property
    def halted(self):
        return self.status >> 6 == 2


class Trace:
    """One contiguous 6-byte/edge stream, with entry points for diagnosis."""

    def __init__(self):
        self.chip = Od128Chip()
        self.records = bytearray()
        self.offsets = {}

    def edge(self, pins=0, *, ui=0, reset=False, enable=True):
        outputs = self.chip.tick(rst_n=int(not reset), ena=int(enable), ui_in=ui, uio_in=pins)
        row = Pins(outputs["uo_out"], outputs["uio_out"], outputs["uio_oe"])
        self.records.extend(((not reset) * 2 + enable, ui, pins, *row))
        return row

    def load(self, name, image, tx=None):
        check(name not in self.offsets, f"duplicate case {name}")
        self.offsets[name] = len(self.records) // 6
        plan = load_plan(image, payloads={"TX0": tx} if tx is not None else None)
        for step in plan["steps"]:
            row = self.edge(step["uio_in"], ui=step["ui_in"], reset=not step["rst_n"],
                            enable=step["ena"])
            actual = dict(zip(("uo_out", "uio_out", "uio_oe"), row))
            check(all(actual[k] == v for k, v in step["expected"].items()), (name, step, actual))
            check(not (step["host_drives_uio"] and row.oe), (name, "bus contention", step))
        return len(plan["steps"])

    def run(self, inputs):
        rows = []
        for index, value in enumerate(inputs):
            row = self.edge(value)
            check(row.status & 32 and row.status >> 6 != 3, ("not ready or fault", index, row))
            rows.append(row)
        return rows

    def write(self, path):
        path.with_suffix(".offsets.json").write_bytes(json_bytes(self.offsets))
        with path.open("wb") as stream:
            for i in range(0, len(self.records), 6):
                stream.write(self.records[i:i+6].hex().encode("ascii") + b"\n")

    def summary(self):
        return dict(cases=len(self.offsets), edges=len(self.records)//6,
                    vectors_sha256=hashlib.sha256(self.records).hexdigest())


def check_pulses(rows, pulses, *, halt=None):
    """Exact value, direction and terminal policy, including every quiet tick."""
    expected = bytearray(len(rows))
    for start, width, mask in pulses:
        check(0 <= start < start+width <= len(rows), ("pulse out of range", start, width))
        check(not any(expected[start:start+width]), ("unexpected overlap", start, width))
        expected[start:start+width] = bytes([mask]) * width
    for t, (row, mask) in enumerate(zip(rows, expected)):
        check(row.value == row.oe == mask, ("pulse", t, row, mask))
        check(row.halted == (halt is not None and t >= halt), ("halt", t, row, halt))
