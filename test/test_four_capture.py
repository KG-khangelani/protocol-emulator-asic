# SPDX-License-Identifier: Apache-2.0
"""Independent G39 calendar, sampled-pin controls and readout bounds."""
from copy import copy
from itertools import product
from math import prod
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.arrival import decode as original
from experiments.arrival.firmware import ladder
from experiments.four_capture import certificate, decode, firmware
from tools.od128_sim import Od128Chip


def phases(tick, periods=(63, 62, 61)):
    return {f"phase{q}": (2+2*(tick % q), 0) for q in periods}


def calendar(tick, duration):
    """Use absolute block starts, without consulting instruction layouts."""
    phase = tick % 239398
    for count, start in enumerate((0, 59849, 119699, 179548, 239398)):
        if phase < start+59846:
            if phase+duration <= start:
                return None
            slot = 0 if phase < start+1086 else 1+(phase-start-1086)//1130
            return 12+2*slot, count % 4
    raise AssertionError("missing block")


def pulse(base):
    """Fork the public model and return a direct one-clock detection."""
    chip = copy(base)
    pins = chip.outputs(0)["uio_out"]
    for delta in range(4):
        out = chip.tick(uio_in=pins | (2 if delta == 0 else 0))
        pins = out["uio_out"]
        if out["uio_oe"] != 12 or (out["uo_out"] >> 5 == 5) != (delta == 3):
            raise AssertionError("unexpected direction or HALT time")
    pc = chip.tick(ui_in=0x66, uio_in=pins)["uo_out"]
    return pc, pins >> 2


class FourCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proof = certificate.certify()

    def test_resource_frontier(self):
        report = self.proof
        self.assertEqual((report["engines"], report["feedback_pins"], report["words"],
                          report["allocated_words"], report["load_edges"]), (4, 2, 492, 512, 4102))
        self.assertEqual([(r["engines"], r["minimum_feedback_pins"]) for r in report["frontier"]],
                         [(3, 8), (4, 2), (5, 0)])
        for row in report["frontier"][:2]:
            splits = product(range(7), repeat=row["engines"])
            maximum = max(prod(1+(64 << b) for b in group) for group in splits
                          if sum(group) < row["minimum_feedback_pins"])
            self.assertEqual(maximum, row["max_outcomes_with_fewer_pins"])
            self.assertLess(maximum, 50_000_001)
        self.assertEqual(report["frontier"][1]["max_outcomes_with_fewer_pins"], 65**3*129)
        self.assertEqual(report["two_copies_at_most"], 4097**2)

    def test_every_medium_boundary_and_phase_lift(self):
        table = decode.tables()["medium"]
        self.assertEqual(len(table.bins), 4*53)
        for row in table.bins:
            for tick in (row.lo-1, row.lo, row.first, row.hi, row.hi+1):
                tick %= 239398
                self.assertEqual(table.lookup(tick), calendar(tick, 5))
                codes = dict(phases(tick), medium=calendar(tick, 1))
                self.assertEqual(decode.decode_four(codes), tick)
        for residue in (0, 1, 59846, 202405, 202406, 238265):
            # Include the cutoff where the last of the 210 lifts falls
            # outside the horizon. Every repeated triple needs a distinct
            # fourth symbol even when there is no fourth HALT.
            onsets = range(residue, 50_000_000, 238266)
            self.assertEqual(len(onsets), 210 if residue < 202406 else 209)
            for duration in (1, 5):
                seen = set()
                for tick in onsets:
                    fourth = calendar(tick, duration)
                    seen.add(fourth)
                    self.assertEqual(decode.decode_four(dict(phases(residue), medium=fourth)), tick)
                self.assertEqual(len(seen), len(onsets))
        self.assertEqual(self.proof["min_circular_separation"], 1132)
        self.assertEqual(self.proof["gap_shift_checks"], 14*209)

    def test_omissions_at_every_duration(self):
        probes = [(59846, 3), (119695, 4), (179545, 3), (239394, 4)]
        late = {}
        for start, width in probes:
            for i in range(width):
                for t in range(start+i, 50_000_000, 239398):
                    late[t] = width-i
        self.assertEqual(len(late), 2922)
        self.assertEqual(len({t % 238266 for t in late}), len(late))
        counts = [sum(d >= width for d in late.values()) for width in range(1, 6)]
        self.assertEqual(counts, [2922, 2087, 1252, 417, 0])
        self.assertEqual([r["medium_missed"] for r in self.proof["durations"]], counts)
        self.assertEqual(self.proof["distinct_codes_including_absence"], 50_002_923)
        for t, delay in late.items():
            self.assertIsNone(decode.halts(t, delay)["medium"])
            self.assertEqual(decode.halts(t, delay+1)["medium"], t+delay+3)
        for tick in (59846, 119695, 239394, 49_974_331, 49_999_999):
            for duration in (1, 2, 3, 4, 5, 6, 50_000_000):
                expected = dict(phases(tick), medium=calendar(tick, duration))
                self.assertEqual(decode.expected(tick, duration), expected)
                self.assertEqual(decode.decode_four(expected), tick)

    def test_actual_shortened_slot_collision(self):
        # A one-tick cut to slot 0 occurs four times per medium period.
        # Branch twice off one quiet trajectory of the shortened image.
        bad = firmware.medium(1085)
        good = firmware.medium()
        changed = [i for i, w in enumerate(bad.image["words"]) if w != good.image["words"][i]]
        self.assertEqual(changed, [11])
        chip = Od128Chip()
        chip.load_program(bad.image)
        for _ in range(6):
            chip.tick()
        chip.tick(uio_in=1)
        pins, readings = 0, []
        for tick in range(240480):
            if tick in (2213, 240479):
                readings.append(dict(phases(tick), medium=pulse(chip)))
            pins = chip.tick(uio_in=pins)["uio_out"]
        self.assertEqual(readings[0], readings[1])
        self.assertEqual(readings[0]["medium"], (14, 0))
        self.assertNotEqual(decode.expected(2213), decode.expected(240479))

    def test_one_fewer_slot(self):
        # Even with a separate running symbol, 52 slots allow 209
        # observations for the 210 candidates with the zero triple.
        smaller = original.layout(ladder(52, [1086]+[1130]*51, 2, wrap=True))
        self.assertEqual(len(smaller.bins)+1, 209)
        self.assertEqual(phases(0), phases(49_559_328))
        self.assertEqual(smaller.lookup(0), smaller.lookup(49_559_328))
        self.assertEqual(smaller.sample(49_559_328), 49_559_328)
        self.assertNotEqual(decode.expected(0), decode.expected(49_559_328))

    def test_silent_corruptions_and_repeat(self):
        skew = dict(decode.expected(17), phase63=(38, 0))
        flipped = dict(decode.expected(0), medium=(12, 1))
        self.assertEqual(decode.decode_four(skew), 25_377_237)
        self.assertEqual(decode.decode_four(flipped), 37_646_028)
        first = decode.expected(59846)
        self.assertIsNone(first["medium"])
        for second, received in ((62065, 49_857_440), (298112, 298112)):
            mixed = dict(first, medium=decode.expected(second)["medium"])
            self.assertEqual(decode.decode_four(mixed), received)
        premature = dict(decode.expected(298112), medium=None)
        self.assertEqual(decode.decode_four(premature), 59846)
        with self.assertRaises(ValueError):
            decode.decode_four(premature, elapsed=298114)

    def test_status_deadline_and_five_phases(self):
        for order, read in ((decode.FOUR, decode.decode_four), (decode.FIVE, decode.decode_five)):
            quiet = dict.fromkeys(order)
            self.assertIsNone(read(quiet, elapsed=50_000_006))
            with self.assertRaisesRegex(ValueError, "deadline"):
                read(quiet, elapsed=50_000_005)
            for invalid in ({}, dict(quiet, phase63=(2, 0)), dict(quiet, unused=None)):
                with self.assertRaises(ValueError):
                    read(invalid)
        self.assertEqual(decode.expected(None), dict.fromkeys(decode.FOUR))
        self.assertEqual(decode.halts(None), dict.fromkeys(decode.FOUR))
        self.assertEqual(self.proof["five"]["period"], 70_288_470)
        labels = (63, 62, 61, 59, 5)
        for tick in (0, 1, 238265, 238266, 49_999_999):
            self.assertEqual(decode.decode_five(phases(tick, labels)), tick)
        with self.assertRaises(ValueError):
            decode.decode_five(phases(50_000_000, labels))
        for bad in (dict(decode.expected(0), medium=None), dict(decode.expected(0), medium=(12, 4)),
                    dict(decode.expected(0), phase62=None), dict(decode.expected(0), phase61=(2, 1))):
            with self.assertRaises(ValueError):
                decode.decode_four(bad)
        for t, width in ((-1, 1), (50_000_000, 1), (True, 1), (0, 0), (None, False)):
            with self.assertRaises(ValueError):
                decode.expected(t, width)


if __name__ == "__main__":
    unittest.main()
