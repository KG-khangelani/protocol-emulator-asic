# SPDX-License-Identifier: Apache-2.0
"""Adversarial checks for the local K29 timing certificate."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.spi import frame, registers
from experiments.resident_io.traces import Trace
from experiments.spi_aperture import strict_bound as bound
from experiments.spi_aperture.programs import late
from experiments.subset_frontier.workloads import start


class StrictTimingTests(unittest.TestCase):
    def test_independent_requester(self):
        for j in range(1, 7):
            cases = bound._fixtures(j, 29)
            # Generate using the ordinary pin requester, then suppress
            # just the variable prefix of the single raised request bit.
            widths = (16, 16)*(j-1) + (15, 15) + (16, 16)*(8-j)
            alternate = widths[:2*j-1] + (16, 15) + widths[2*j+1:]
            pos = sum(widths[:2*j-2])
            self.assertEqual(cases["A"], frame(0, widths)[pos:])
            self.assertEqual(cases["B"], frame(0, alternate)[pos:])
            one = frame(1 << (8-j), widths)[pos:]
            one[:29] = [x & ~2 for x in one[:29]]
            self.assertEqual(cases["X"], one)

    def test_no_park_assumption(self):
        cases = bound._fixtures(3, 29)
        for name, fall in (("A", 30), ("B", 31)):
            cs = cases[name+"_cs"]
            self.assertEqual(cs[:29], cases[name][:29])
            self.assertTrue(all(x & 4 for x in cs[29:33]))
            self.assertEqual(cs[fall-1:fall+1], [5, 4])
        self.assertEqual(cases["C"][:35], [0]*15 + [1]*20)

    def test_unique_input_roles(self):
        result = bound.certificate()
        self.assertEqual(result["observed_input_ticks"], {
            "A": [dict(mosi=29, clock=30, cs=31, transmit=32)],
            "B": [dict(mosi=29, clock=30, cs=31, stall=32, transmit=33)],
        })
        self.assertEqual(result["unexcluded"], 0)
        self.assertEqual(result["excluded"], {
            "fault": 24, "missed_cs": 24, "fresh_payload": 24,
            "low_falls_through": 12, "high_falls_through": 12,
        })

    def test_exact_local_obligations_against_both_programs(self):
        # Every interior boundary. The twenty-clock deadline binds on
        # the selected stall. The K29 witness needs one more clock here.
        for name, k in (("guarded", 28), ("last", 29)):
            t = Trace()
            t.load(name, late(name).image)
            for j in range(1, 7):
                prefix = frame(0)[:32*(j-1)]
                for label, raw in bound._fixtures(j, k).items():
                    with self.subTest(program=name, boundary=j, path=label):
                        start(t, 0xaa)
                        rows = t.run(prefix+raw)[len(prefix):]
                        if label in ("A", "B", "X"):
                            change = 35 if label == "B" else 34
                            self.assertNotEqual(rows[change-1].value, rows[change].value)
                            registers(t, 1 << (8-j) if label == "X" else 0, 0xaa)
                        elif label == "C":
                            self.assertEqual(rows[36].oe, 48 if k == 28 else 56)
                            self.assertEqual(rows[37].oe, 48)
                        else:
                            self.assertEqual(rows[34].oe, 48)

    def test_endpoint_classes(self):
        # Project explicit TX1 choices to their two endpoint columns.
        # Use parity for a function that equals no interior coordinate.
        cols = [tuple((r >> n) & 1 for r in range(256)) for n in range(8)]
        possible = cols[1:-1] + [tuple(bin(r).count("1") % 2 for r in range(256))]
        counts = Counter()
        for msb in possible:
            for lsb in possible:
                tx1 = [(x << 7) | y for x, y in zip(msb, lsb)]
                endpoints = {tuple((x >> n) & 1 for x in tx1) for n in (0, 7)}
                counts[str(len(set(cols[1:-1]) - endpoints))] += 1
        self.assertEqual(counts, {"4": 30, "5": 18, "6": 1})
        self.assertEqual(counts, bound.certificate()["endpoint_classes_by_unavailable_count"])

    def test_timing_and_endpoint_relaxations(self):
        for option in (dict(k=28), dict(stationary=21), dict(fresh_available=True)):
            _, outcomes = bound._search(2, **option)
            self.assertGreater(outcomes["open"], 0)
        cases, _ = bound._search(2, stationary=21)
        # With one more clock the second guard can be followed by DRIVE
        # at input 33 and the delayed SCK test on input 34.
        self.assertIn(dict(mosi=29, clock=30, cs=31, transmit=33, stall=34), cases["B"])

    def test_unexamined_branch_fails_closed(self):
        original = bound._branch

        def omit_skip(pair, match, miss, guard_level, fresh_available):
            if miss == "skip":
                return None
            return original(pair, match, miss, guard_level, fresh_available)

        with patch.object(bound, "_branch", omit_skip), self.assertRaisesRegex(ValueError, "unexcluded"):
            bound.certificate()

    def test_bad_pin_difference_fails_closed(self):
        original = bound._fixtures

        def second_difference(j, k):
            rows = original(j, k)
            rows["B"][29] ^= 2
            return rows

        with patch.object(bound, "_fixtures", second_difference), self.assertRaisesRegex(ValueError, "pin"):
            bound.certificate()


if __name__ == "__main__":
    unittest.main()
