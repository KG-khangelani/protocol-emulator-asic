# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


from experiments.four_op import programs, subset, workloads
from experiments.resident_io.spi import check_transfer, frame, registers, select
from experiments.resident_io.traces import Trace
from tools.assembler import assemble


class FourTests(unittest.TestCase):
    def test_necessary_groups_are_only_a_lower_bound(self):
        table = subset.census()
        self.assertEqual(table["tested"], 512)
        self.assertEqual(table["lower_bound"], 4)
        self.assertEqual(table["smaller_subsets_excluded"], 1+9+36+84)
        self.assertEqual(len(table["smallest"]), 6)
        self.assertIn(sorted(programs.ALLOWED), table["smallest"])

    def test_payload_and_instruction_shape(self):
        for name, p in programs.examples().items():
            self.assertTrue({i["opcode"] for i in p.image["instructions"]} <= programs.ALLOWED)
            self.assertEqual(assemble(p.source), p.image)
            self.assertEqual(p.summary()["words"], {"spi": 114, "detector": 23, "feed": 22, "uart": 65}[name])
        with self.assertRaisesRegex(ValueError, "unsupported operation"):
            programs.wrap(programs.spi().source.replace("SHIFT_STEP tx=3 rx=1 order=msb payload=TX0",
                                                      "WAIT cycles=0", 1))

    def test_tunings_with_public_selection(self):
        for low, slack in ((7, 0), (7, 1), (15, 1), (91, 0), (91, 1)):
            t, widths = Trace(), (low, low+slack)*8
            select(t, programs.spi(half=low, slack=slack).image, "spi", 0x81)
            check_transfer(t.run(frame(0xc3, widths)), 0x81, widths)
            registers(t, 0xc3, 0x81)

    def test_reject_unsupported_windows(self):
        for low, slack in ((6, 0), (92, 1), (15, 2), (8.5, 1), (15, True)):
            with self.assertRaises(ValueError):
                programs.spi(half=low, slack=slack)
        for period in (3, 65538, True):
            with self.assertRaises(ValueError):
                programs.uart(period)

    def test_stale_result_before_abort_is_not_completion(self):
        t = Trace()
        select(t, programs.spi().image, "abort", 0x96)
        wire = frame(0xe3)
        t.run(wire[:230])
        self.assertEqual(t.edge(wire[229] | 4, ui=0x63).status, 1)
        self.assertEqual(t.edge(wire[229] | 4, ui=0x62).status, 0xe3)
        rows = t.run([wire[229] | 4]*2 + [4]*4)
        self.assertTrue(all(not r.halted and not r.value & 48 for r in rows))
        self.assertEqual(rows[-1].oe, 48)
        check_transfer(t.run(frame(0x20)), 0x96, (16,)*16)
        registers(t, 0x20, 0x96)

    def test_receive_line_glitch_needs_marker(self):
        for original in (False, True):
            t = Trace()
            t.load("uart", programs.uart(15, original=original).image)
            pins = [2]*330
            pins[4] = 0
            rows = t.run(pins)
            self.assertLess(next(i for i, r in enumerate(rows) if r.halted), 316)
            self.assertEqual(bool(rows[-1].oe & rows[-1].value & 16), not original)

    def test_reserved_zero_period_is_distinct(self):
        rtl = subset.reduced()
        self.assertIn(b"wire shift_manual_valid = !instruction[21]", rtl)
        self.assertNotEqual(rtl, subset.reduced(alias=True))
        self.assertIn(b"wire wait_valid = 1'b0;", rtl)
        self.assertNotEqual(rtl, (ROOT / "src/m1_engine.v").read_bytes())
        self.assertEqual(workloads.late_data(Trace(), programs.spi().image, "control"), 0x5a)


if __name__ == "__main__":
    unittest.main()
