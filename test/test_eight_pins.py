# SPDX-License-Identifier: Apache-2.0
"""Independent timing and public-pin checks for the G38 eight-pin construction."""
from collections import deque
from copy import copy
from itertools import product
from math import prod
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.arrival import firmware as old
from experiments.eight_pins import certificate, decode, firmware
from tools.assembler import AssemblyError
from tools.od128_sim import Od128Chip


def medium_onset(tick):
    """From four absolute starts, derive the code and wait for the next test."""
    phase = tick % 14829
    for count, start in enumerate((1, 3708, 7416, 11123, 14830)):
        if phase < start+3704:
            offset = max(0, phase-start)
            slot = 0 if offset < 50 else 1+(offset-50)//63
            return (11+2*slot, count % 4), max(0, start-phase)
    raise AssertionError("no matching block")


def slow_misses():
    """Count the original G33 scans by trailing zeroes of the incoming count."""
    tick, misses = 0, {}
    for count in range(1, 64):
        tick += 14733+33*14741+19*14740
        k = (count & -count).bit_length()-1
        cost = 3+k+int(k in (2, 4))
        for i in range(cost):
            misses[tick+i] = cost-i
        tick += cost
    return misses


def armed():
    chip = Od128Chip()
    chip.load_program(firmware.medium().image)
    for _ in range(6):
        chip.tick()
    chip.tick(uio_in=1)
    return chip


def fork(base, duration):
    chip = copy(base)
    pins = chip.outputs(0)["uio_out"]
    for edge in range(9):
        row = chip.tick(uio_in=pins | (2 if edge < duration else 0))
        pins = row["uio_out"]
        if row["uio_oe"] != 12 or row["uo_out"] >> 5 not in (1, 3, 5):
            raise AssertionError("fault or wrong ownership")
        if row["uo_out"] >> 5 == 5:
            pc = chip.tick(ui_in=0x66, uio_in=pins)["uo_out"]
            return (pc, pins >> 2), edge
    return None, None


def delayed_feedback(extra):
    chip = armed()
    returning = deque([0]*(extra+1))
    # First carry after a complete wrap. Test a freshly cleared low bit.
    for t in range(18560):
        row = chip.tick(uio_in=returning.popleft() | (2 if t == 18544 else 0))
        returning.append(row["uio_out"])
        if row["uo_out"] >> 5 == 5:
            pc = chip.tick(ui_in=0x66)["uo_out"]
            return pc, row["uio_out"] >> 2
    raise AssertionError("no HALT")


class EightPinTests(unittest.TestCase):
    def test_one_full_medium_period_on_public_model(self):
        # Every one-sample onset and all nine durations in each gap.
        # Continue across wrap to check the second instance of tick zero.
        base = armed()
        table = decode.tables()["medium"]
        cases = 0
        for tick in range(14829+8):
            code, delay = medium_onset(tick)
            self.assertEqual((table.lookup(tick), table.sample(tick)), (code, tick+delay))
            for duration in (range(1, 10) if delay else (1,)):
                want = (code, delay+3) if duration > delay else (None, None)
                self.assertEqual(fork(base, duration), want, (tick, duration))
                cases += 1
            base.tick(uio_in=base.outputs(0)["uio_out"])
        self.assertEqual(cases, 14837+8*14)

    def test_start_and_wrap(self):
        for tick, required in ((0, 2), (7412, 5), (14827, 4), (14828, 3), (14829, 2)):
            brief, held = decode.expected(tick, required-1), decode.expected(tick, required)
            self.assertIsNone(brief["medium"])
            self.assertEqual(held["medium"], medium_onset(tick)[0])
            self.assertEqual(decode.decode_three(brief), tick)
            self.assertEqual(decode.decode_three(held), tick)
            self.assertEqual(decode.halts(tick, required)["medium"], tick+required+2)
        self.assertEqual(decode.expected(0), dict(phase63=(2, 0), medium=None, slow=(23, 0)))

    def test_all_slow_misses(self):
        seen = set()
        for tick, delay in slow_misses().items():
            medium, wait = medium_onset(tick)
            self.assertEqual(wait, 0)
            key = 2+2*(tick % 63), medium
            seen.add(key)
            result = dict(phase63=(key[0], 0), medium=medium, slow=(7, 63))
            self.assertEqual(decode.decode_three(result), tick)
            self.assertEqual(decode.expected(tick, delay), result)
            self.assertEqual(decode.halts(tick, delay+1)["slow"], tick+delay+3)
        self.assertEqual(len(seen), 256)
        self.assertEqual(decode.expected(24_999_996, 8)["slow"], (7, 63))
        self.assertEqual(decode.expected(24_999_996, 9)["slow"], (23, 32))

    def test_feedback_boundary(self):
        on_time = delayed_feedback(3702)
        late = delayed_feedback(3703)
        self.assertEqual((on_time, late), ((11, 1), (11, 2)))
        self.assertEqual(decode.expected(18544)["medium"], on_time)
        self.assertEqual(decode.decode_three(dict(decode.expected(18544), medium=late)), 22261)

    def test_deadline_and_malformed_inputs(self):
        zero = dict(phase63=None, medium=None, slow=[7, 63])
        self.assertIsNone(decode.decode_three(zero, elapsed=50_000_008))
        self.assertEqual(decode.halts(None), dict(phase63=None, medium=None, slow=50_000_008))
        self.assertEqual(decode.decode_three(dict(phase63=[100, 0], medium=[21, 3],
                                                  slow=[127, 63])), 49_999_999)
        with self.assertRaisesRegex(ValueError, "deadline"):
            decode.decode_three(zero, elapsed=50_000_007)
        for bad in ({}, dict(zero, slow=None), dict(zero, medium=[11, 0]),
                    dict(zero, phase63=[2, 0]), dict(decode.expected(1), medium=[11, 4]),
                    dict(decode.expected(1), phase63=None), dict(zero, slow=[7, 62])):
            with self.assertRaises(ValueError):
                decode.decode_three(bad)
        for tick, width in ((-1, 1), (50_000_000, 1), (0, 0), (0, False), (None, -1)):
            with self.assertRaises(ValueError):
                decode.expected(tick, width)

    def test_words_and_controls(self):
        images = firmware.programs()
        self.assertEqual(images["phase63"].image, old.ladder(63, 1, wrap=True).image)
        self.assertEqual(images["slow"].image, old.second().image)
        self.assertEqual(certificate.mutations(images["medium"]), dict(tested=4096, rejected=4096))
        with self.assertRaises(AssemblyError):
            old.ladder(59, 63, 2, wrap=True)
        for width in (True, 0, 60):
            with self.assertRaises(ValueError):
                firmware.medium(width)
        # Same readout on two one-tick slow misses if the first slot shrinks.
        alternative = certificate.layout(firmware.medium(45))
        self.assertEqual(alternative.period, 14809)
        a, b = 781246, 39062503
        self.assertEqual((a % 63, alternative.lookup(a)), (b % 63, alternative.lookup(b)))
        self.assertNotEqual(decode.expected(a), decode.expected(b))
        # A second arrival can replace the unobserved medium result.
        first, second = decode.expected(3705), decode.expected(3768)
        self.assertEqual(dict(first, medium=second["medium"]), second)
        self.assertEqual(decode.decode_three(dict(second, medium=None)), 3705)

    def test_bound_and_duration_counts(self):
        proof = certificate.certify()
        self.assertEqual((proof["words"], proof["load_edges"], proof["feedback_pins"]),
                         (383, 3190, 8))
        self.assertEqual((proof["joint_intervals"], proof["duration_decodes"]), (799079, 396810))
        splits = (g for g in product(range(7), repeat=3) if sum(g) <= 7)
        capacity = max(prod((64 << b)+1 for b in group) for group in splits)
        self.assertEqual(proof["bounds"]["max_codes_with_seven_pins"], capacity)
        self.assertEqual(capacity, 34353345)
        self.assertLess(capacity, 50_000_001)
        # Independently count each phase's multiplicity in the truncated last cycle.
        gaps = {t: medium_onset(t)[1] for t in range(14829) if medium_onset(t)[1]}
        self.assertEqual(len(gaps), 13)
        self.assertEqual(len(proof["durations"]), 9)
        for duration, row in enumerate(proof["durations"], 1):
            medium = sum(len(range(t, 50_000_000, 14829)) for t, d in gaps.items() if d >= duration)
            slow = sum(d >= duration for d in slow_misses().values())
            self.assertEqual(row, dict(high_ticks=duration, medium_missed=medium, slow_missed=slow,
                                       both_missed=0, both_observed=50_000_000-medium-slow))


if __name__ == "__main__":
    unittest.main()
