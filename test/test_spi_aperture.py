# SPDX-License-Identifier: Apache-2.0
"""Test the data window at its edges, including the retained bad program."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.spi import check_transfer, frame, registers, select
from experiments.resident_io.traces import Trace
from experiments.spi_aperture import programs, search, workloads


class ApertureTests(unittest.TestCase):
    def test_decode_phase_one_bit_at_a_time(self):
        # Reconstruct widths and samples independently of the high-level sweep.
        widths = (15, 15, 15, 16, 16, 15, 16, 16)*2
        for name, p in programs.examples().items():
            for bit in range(8):
                for delta in (-1, 0):
                    with self.subTest(name=name, bit=bit, delta=delta):
                        sample = sum(widths[:2*bit])
                        if name == "step":
                            sample += 2
                        else:
                            sample += widths[2*bit] + {"split": 2, "guarded": 13}.get(name, 14)
                        wire = frame(0x69, widths)
                        wire[sample+delta] ^= 2
                        t = Trace()
                        select(t, p.image, "one", 0x59)
                        check_transfer(t.run(wire), 0x59, widths)
                        registers(t, 0x69 if delta else 0x69 ^ (128 >> bit), 0x59)

    def test_first_reliable_tick_30_allows_indistinguishable_requests(self):
        widths = (15,)*16
        self.assertEqual(frame(0, widths), workloads.perturb(255, widths, 30))
        self.assertNotEqual(frame(0, widths), workloads.perturb(255, widths, 29))

    def test_same_parked_cases_can_hide_a_slow_release(self):
        for kind, expected in (("guarded", 4), ("last", 6), ("unsafe", 8)):
            t = Trace()
            t.load("test", programs.examples()[kind].image)
            readings = workloads.controls(t, kind)
            self.assertEqual(readings["unparked"], [expected, None])
            if kind == "unsafe":
                self.assertGreater(readings["short_final_high"][1], 100)
            else:
                self.assertLessEqual(readings["short_final_high"][1], 95)

    def test_search_controls_change_the_answer(self):
        for byte in (0xab, 0xad):
            loose = search.schedules(byte, mandatory=frozenset())
            self.assertIn(0xaa, loose[0])
            self.assertTrue(loose[2])
            self.assertIn(0xaa, search.schedules(byte, prefix=2)[0])
            self.assertNotIn(0xaa, search.schedules(byte)[0])

    def test_invalid_shapes(self):
        with self.assertRaises(ValueError):
            programs.late("guarded", unsafe=True)
        with self.assertRaises(ValueError):
            programs.late("step")


if __name__ == "__main__":
    unittest.main()
