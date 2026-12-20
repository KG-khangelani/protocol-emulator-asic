# SPDX-License-Identifier: Apache-2.0
"""Validate simultaneous observations for G39 without using halt times as data."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.arrival.decode import layout
from experiments.four_capture import run
from tools.assembler import json_bytes


class Bank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = {n: layout(p) for n, p in run.programs().items()}
        cls.result = json.loads(run.EVIDENCE.read_bytes())

    def lines(self, label):
        data = self.result["digital"]["backends"]["verilated-"+label]
        lines = []
        for index, case in enumerate(run.CASES[label]):
            row = data["observations"][case.name]
            for lane, name in enumerate(run.LANES):
                at = row["halt_edges"][name]
                pc, count = row["codes"][name] or (-1, 0)
                fields = (index, lane, -1 if at is None else at, pc, count*4, 12 if lane == 3 else 0)
                lines.append("READ "+" ".join(map(str, fields)))
        lines.append(f"CHECKED {len(run.CASES[label])} {data['clocks']}")
        return lines

    def parse(self, lines, label="short"):
        # Model traces are retained as JSON. Load the local pair convention
        # for the short comparison. The reconstructed observations must also
        # serialize to exactly the original record.
        job = dict(self.result["model"][label])
        if label == "short":
            job["observations"] = json.loads(json_bytes(job["observations"]))
            for row in job["observations"].values():
                row["codes"] = {n: tuple(c) if c else None for n, c in row["codes"].items()}
        return run.parse(lines, label, job, self.tables)

    def test_all_public_readouts(self):
        for label in ("short", "long"):
            expected = self.result["digital"]["backends"]["verilated-"+label]
            self.assertEqual(json_bytes(self.parse(self.lines(label), label)), json_bytes(expected))
        short = self.result["digital"]["backends"]["gates-short"]["observations"]
        self.assertNotIn("latched_4", short["miss"])
        self.assertEqual(short["miss"]["latched_5"], 59846)
        self.assertEqual((short["repeat"]["latched_4"], short["repeat"]["latched_5"]), (49857440, 59846))
        self.assertEqual((short["skew"]["latched_4"], short["skew"]["latched_5"]), (25377237, 12272607))

    def test_wrong_tags_counts_order_and_direction(self):
        lines = self.lines("short")
        self.assertEqual(lines[:1], ["READ 0 0 3 2 0 0"])
        for replacement in ("READBAD 0 0 3 2 0 0", "READ 0 0 3 2 0 0 0", "READ 0 0 3 2 4 4",
                            "READ 0 0 4 2 0 0", "READ 0 0 3 4 0 0", lines[1]):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                self.parse([replacement]+lines[1:])
        for wrong in (lines[1:], lines+[lines[0]], lines[:-1], lines+[lines[-1]],
                      lines[:-1]+["CHECKED 8 192769"], lines[:2]+[lines[-1]]+lines[2:-1]):
            with self.assertRaises(ValueError):
                self.parse(wrong)

    def test_active_status_carries_no_live_output(self):
        lines = self.lines("long")
        index = lines.index("READ 1 3 -1 -1 0 12")
        for reading in ("-1 -1 4 12", "-1 12 0 12", "49974334 -1 0 12", "-1 -1 0 0"):
            damaged = lines.copy()
            damaged[index] = "READ 1 3 "+reading
            with self.assertRaises(ValueError):
                self.parse(damaged, "long")


if __name__ == "__main__":
    unittest.main()
