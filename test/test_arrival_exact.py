# SPDX-License-Identifier: Apache-2.0
"""Cross-check the two exact decoders against pins and independent timing formulas."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.arrival import exact
from experiments.arrival.certificate import certify
from experiments.arrival.decode import layout
from experiments.arrival.firmware import ladder
from experiments.resident_io.traces import Trace


def capture(program, tick, duration):
    """One sampled START pulse. Feed only the driven counter pins back."""
    t = Trace()
    t.load("capture", program.image)
    t.run([0]*5 + [1])
    feedback = 0
    for i in range(tick+12):
        row = t.edge(feedback | (2 if tick <= i < tick+duration else 0))
        feedback = row.value & row.oe
        if row.halted:
            read = t.edge(feedback, ui=0x66)
            return exact.code(read.status, read.value), i
    return None


class ExactArrival(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = exact.programs()
        cls.tables = {n: layout(p) for n, p in cls.images.items()}
        cls.proof = exact.certificate()

    def test_image_cost_and_periods(self):
        self.assertEqual(set(self.images), set(exact.THREE) | set(exact.FIVE))
        self.assertEqual(self.proof["ticks"], [0, 49_999_999])
        for key, cost in (("three", (3, 10, 294, 2458, 8)), ("five", (5, 0, 505, 4220, 1))):
            record = self.proof[key]
            self.assertEqual(record["distinct_ticks"], 50_000_000)
            self.assertEqual(tuple(record[k] for k in
                                   ("engines", "feedback_pins", "words", "load_edges", "stop_high_ticks")), cost)
        for name, program in self.images.items():
            raw = certify(program)
            self.assertEqual(raw["period"], self.tables[name].period)
            self.assertLessEqual(len(program.image["words"]), 128)
        self.assertEqual(self.tables["slow"].period, 57_729_143)
        self.assertEqual(self.tables["medium"].period, 56_446)
        self.assertEqual(self.proof["five"]["prefix_periods"], [63, 3906, 238266, 14057694, 70288470])

    def test_count_by_distinct_interval_boundaries(self):
        # Each interior boundary starts a new interval. Coincident medium
        # and slow changes contribute just one new interval.
        medium, slow = self.tables["medium"], self.tables["slow"]
        p = medium.period
        starts = {b.lo % p for b in medium.bins}
        cuts = sum(len(range(s or p, exact.HORIZON, p)) for s in starts)
        cuts += sum(0 < b.lo < exact.HORIZON and b.lo % p not in starts for b in slow.bins)
        self.assertEqual(1+cuts, 907_930)
        self.assertEqual(self.proof["three"]["joint_intervals"], 1+cuts)
        self.assertEqual(self.proof["three"]["widest"], 62)
        self.assertEqual(self.proof["three"]["slow_max"], p-63)

    def test_counted_boundaries_and_wrap(self):
        # The first i increments cost 3*i plus one per trailing cleared
        # one. The latter count is i-popcount(i). Derive slot codes directly.
        for name, width, pc in (("medium", 55, 21), ("slow", 56_376, 20)):
            previous = 0
            for i in range(32):
                base = i*32*width + 4*i - i.bit_count()
                for j in range(32):
                    first = base+j*width
                    for tick in {previous, first, first+width-1}:
                        if tick < exact.HORIZON:
                            codes = exact.expected(tick)
                            self.assertEqual(codes[name], (pc+2*j, i))
                            self.assertEqual(exact.decode_three(codes), tick)
                    previous = first+width
        for tick in range(56_439, 56_446+55):
            codes = exact.expected(tick)
            self.assertEqual(codes["medium"], (21, 0))
            self.assertEqual(exact.decode_three(codes), tick)

    def test_sampled_pin_results_and_minimum_pulse(self):
        for tick in (0, 17, 1760):
            result = {}
            for name, p in self.images.items():
                code, stop = capture(p, tick, 1 if name in exact.FIVE else 8)
                self.assertEqual(stop, self.tables[name].halt(tick))
                result[name] = code
            self.assertEqual(result, exact.expected(tick))
            self.assertEqual(exact.decode_three(result), tick)
            self.assertEqual(exact.decode_five(result), tick)
        self.assertIsNone(capture(self.images["medium"], 56_439, 7))
        self.assertEqual(capture(self.images["medium"], 56_439, 8), ((21, 0), 56_449))

    def test_mixed_radix_and_last_tick(self):
        ticks = {i*94_631 % exact.HORIZON for i in range(2048)}
        ticks.update((0, 1, 14_057_693, 14_057_694, 49_999_999))
        for tick in ticks:
            phases = {f"phase{p}": (2+2*(tick % p), 0) for p in (63, 62, 61, 59, 5)}
            self.assertEqual(exact.decode_five(phases), tick)
            self.assertEqual(exact.decode_three(exact.expected(tick)), tick)
        codes = dict(phase63=(100, 0), medium=(63, 25), slow=(64, 27))
        self.assertEqual(exact.decode_three(codes), 49_999_999)

    def test_one_clock_skew_can_be_silent(self):
        codes = exact.expected(17)
        codes["phase63"] = exact.expected(18)["phase63"]
        self.assertEqual(exact.decode_three(codes), 18)
        self.assertEqual(exact.decode_five(codes), 12_272_607)
        repeated = {n: self.tables[n].lookup(70_288_470) for n in exact.FIVE}
        self.assertEqual(exact.decode_five(repeated), 0)
        aliases = self.proof["controls"]["aliases_with_zero"]
        self.assertEqual(aliases["three_without"], dict(phase63=1, medium=63, slow=56_448))
        self.assertEqual(aliases["five_without"]["phase5"], 14_057_694)

    def test_reject_out_of_range_inconsistent_and_incomplete_reads(self):
        for bad in (-1, True, 50_000_000):
            with self.assertRaises(ValueError):
                exact.expected(bad)
        for bad in ((128, 0), (1, 128), (2, 1), (True, 0)):
            with self.assertRaises(ValueError):
                exact.code(*bad)
        zero = exact.expected(0)
        for decode in (exact.decode_three, exact.decode_five):
            outside = {name: table.lookup(50_000_000) for name, table in self.tables.items()}
            for invalid in ({}, outside, dict(zero, phase63=(0, 0)), dict(zero, phase63=(2, 1))):
                with self.assertRaises(ValueError):
                    decode(invalid)
        for invalid in (dict(zero, slow=self.tables["slow"].overflow),
                        dict(zero, phase63=(126, 0)), dict(zero, medium=(83, 31))):
            with self.assertRaises(ValueError):
                exact.decode_three(invalid)

    def test_width_relaxations_have_real_collisions(self):
        fine, medium, slow = (self.tables[n] for n in exact.THREE)
        wide = layout(ladder(32, 64, 5, wrap=True))
        long = layout(ladder(32, 56_449, 5))
        for mid, coarse, other in ((wide, slow, 63), (medium, long, 56_448)):
            self.assertTrue(all(table.lookup(0) == table.lookup(other) for table in (fine, mid, coarse)))
            with self.assertRaisesRegex(ValueError, "widths"):
                exact._cover(fine, mid, coarse)


if __name__ == "__main__":
    unittest.main()
