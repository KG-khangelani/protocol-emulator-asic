# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


from itertools import combinations
from unittest.mock import patch

from experiments.four_op.programs import spi as step
from experiments.four_op.workloads import late_data
from experiments.resident_io.spi import check_transfer, frame, registers, select
from experiments.resident_io.traces import Trace
from experiments.subset_frontier import census
from experiments.subset_frontier.program import SPLIT, spi


class FrontierTests(unittest.TestCase):
    def test_independent_upward_closure(self):
        table = census.classify()
        names = table["mask_bits_lsb_first"]
        def mask(ops):
            return sum(1 << names.index(op) for op in ops)
        expected = set()
        for program in (step(), spi()):
            ops = {i["opcode"] for i in program.image["instructions"]}
            extensions = set(names) - ops
            for size in range(len(extensions)+1):
                for extra in combinations(extensions, size):
                    expected.add(mask(ops | set(extra)))
        accepted = {i for i, decision in enumerate(table["by_mask"]) if decision in ("step", "split")}
        self.assertEqual(len(expected), 40)
        self.assertEqual(expected, accepted)
        self.assertEqual([m.bit_count() for m in accepted].count(4), 1)

    def test_exclusion_witness_at_each_tick(self):
        labels = census.burst_slots()
        self.assertEqual(labels, ["enable"]*9 + ["abort"]*241 + ["release"]*15 + ["set"]*16 + ["halt"])
        for t, label in enumerate(labels):
            if label == "abort":
                self.assertGreaterEqual(t, 9)
                self.assertLess(t+6, t+16)
        self.assertEqual(census.coverage()["relaxed"]["shorter"]["first"], 265)
        self.assertEqual(census.burst_slots(force_set=False).count("open"), 1)
        self.assertEqual(census.burst_slots(use_aborts=False).count("open"), 241)

    def test_missing_abort_is_an_error(self):
        cases = list(census.cuts())
        self.assertEqual(len(cases), 252)
        with patch.object(census, "cuts", return_value=cases[1:]), self.assertRaisesRegex(ValueError, "incomplete"):
            census.coverage()

    def test_changed_abort_prefix_is_an_error(self):
        cases = list(census.cuts())
        cases[0][1][0] ^= 2
        with patch.object(census, "cuts", return_value=cases), self.assertRaisesRegex(ValueError, "prefix"):
            census.coverage()

    def test_same_external_schedule_and_corruption_boundary(self):
        expected = []
        for generator in (step, spi):
            p, t = generator(), Trace()
            select(t, p.image, "valid", 0x5a)
            widths = (15, 16, 16, 15)*4
            rows = t.run(frame(0xa5, widths))
            check_transfer(rows, 0x5a, widths)
            registers(t, 0xa5, 0x5a)
            expected.append([(r.oe, r.value, r.halted) for r in rows])
        self.assertEqual(expected[0], expected[1])
        self.assertEqual(late_data(Trace(), step().image, "early"), 0x5a)
        self.assertEqual(late_data(Trace(), spi().image, "split"), 0xa5)

    def test_split_is_irredundant(self):
        table = census.classify()
        self.assertEqual(len(spi().image["words"]), 122)
        for omitted in SPLIT:
            mask = sum(1 << table["mask_bits_lsb_first"].index(k) for k in SPLIT - {omitted})
            self.assertTrue(table["by_mask"][mask].startswith("no_"))


if __name__ == "__main__":
    unittest.main()
