# SPDX-License-Identifier: Apache-2.0
"""G37 checks independent of the raw-word schedule walker."""
from copy import copy
from itertools import product
from math import prod
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.single_tick import certificate, decode
from experiments.interleaved import firmware
from tools.assembler import AssemblyError
from tools.od128_sim import Od128Chip


def schedule(bits, block, wrap):
    """Derive missed STOP ticks solely from the binary carry rule."""
    gaps, t = [], 0
    for value in range(1 << bits):
        t += block
        if value+1 == 1 << bits and not wrap:
            gaps.extend(range(t, t+2*(bits-1), 2))
            return gaps, t+2*(bits-1)
        # The least significant one of the next count locates the SET.
        index = ((value+1) & -(value+1)).bit_length()-1
        tests = min(bits, index+1)
        gaps.extend(range(t, t+2*tests+1, 2))
        t += 2*tests+2+int(not wrap and index == 2)
    return gaps, t


def run_prefix(program, ticks, cases):
    """Fork a no-event prefix to sample the actual status and PC pins."""
    base = Od128Chip()
    base.load_program(program.image)
    for _ in range(6):
        base.tick()
    base.tick(uio_in=1)
    for _ in range(ticks):
        base.tick(uio_in=base.outputs(0)["uio_out"])
    for pulses, last in cases:
        trial = copy(base)
        for t in range(ticks, last+1):
            pads = trial.outputs(0)["uio_out"] | (2 if t in pulses else 0)
            row = trial.tick(uio_in=pads)
        status = row["uo_out"] >> 6
        if status == 3:
            raise AssertionError("engine fault")
        if status == 2:
            pc = trial.tick(ui_in=0x66, uio_in=row["uio_out"])["uo_out"]
            yield pc, row["uio_out"] >> 2
        else:
            yield None


class SingleTickTests(unittest.TestCase):
    def test_carry_coverage(self):
        gaps, p = schedule(3, 35*63+18, True)
        finite, horizon = schedule(6, 24*17756+20*17755, False)
        self.assertEqual((p, len(gaps)), (17828, 22))
        self.assertEqual((horizon, len(finite)), (50_000_000, 188))
        # A slow bin is shorter than a medium period. Even the 44 gaps
        # of two adjacent periods all have different fine phases.
        self.assertEqual(len({(t+offset) % 63 for t in gaps for offset in (0, p)}), 44)
        self.assertEqual(sum(len(range(t, horizon, p)) for t in gaps), 61699)
        self.assertFalse(any(t % p in gaps for t in finite))
        codes = set()
        for t in finite:
            observation = decode.expected(t)
            self.assertEqual(observation["slow"], (127, 63))
            self.assertEqual(decode.decode_three(observation), t)
            codes.add((t % 63, observation["medium"]))
        self.assertEqual(len(codes), 188)

    def test_missed_pulse_and_duration(self):
        for tick, phase, slow, longer in (
                (2223, 38, (29, 0), (13, 0)),
                (2225, 42, (29, 0), (4, 1)),
                (17826, 122, (31, 0), (96, 0)),
                (49_998_624, 122, (115, 63), (12, 4))):
            single = dict(phase63=(phase, 0), medium=None, slow=slow)
            self.assertEqual(decode.expected(tick), single)
            self.assertEqual(decode.decode_three(single), tick)
            self.assertIsNone(decode.halts(tick)["medium"])
            for duration in (2, 3, 50_000_000):
                sustained = decode.expected(tick, duration)
                self.assertEqual(sustained, dict(single, medium=longer))
                self.assertEqual(decode.halts(tick, duration)["medium"], tick+4)
                self.assertEqual(decode.decode_three(sustained), tick)

    def test_overflow_vs_absence(self):
        absent = dict(phase63=None, medium=None, slow=[127, 63])
        self.assertIsNone(decode.decode_three(absent, elapsed=50_000_003))
        self.assertEqual(decode.halts(None), dict(phase63=None, medium=None, slow=50_000_003))
        with self.assertRaisesRegex(ValueError, "deadline"):
            decode.decode_three(absent, elapsed=50_000_002)
        final_miss = dict(phase63=[98, 0], medium=[59, 4], slow=[127, 63])
        self.assertEqual(decode.decode_three(final_miss), 49_999_998)
        self.assertEqual(decode.halts(49_999_998)["slow"], 50_000_003)
        last = dict(phase63=[100, 0], medium=[59, 4], slow=[25, 63])
        self.assertEqual(decode.decode_three(last), 49_999_999)
        self.assertEqual(set(decode.halts(49_999_999).values()), {50_000_002})

    def test_public_timing_and_isolation_controls(self):
        cases = [({2223}, 2290), ({2286}, 2290), ({2223, 2286}, 2290), ({2286}, 2288)]
        results = {n: list(run_prefix(p, 2223, cases)) for n, p in decode.programs().items()}
        early, later, twice, pending = ({n: v[i] for n, v in results.items()} for i in range(4))
        # The short prefix only tests pin behavior. Emulate the wrong
        # assumption that all statuses were recorded after the deadline.
        self.assertEqual(early, decode.expected(2223))
        self.assertEqual(later, decode.expected(2286))
        self.assertEqual(twice, later)
        self.assertEqual(decode.decode_three(twice), 2286)
        mixed = dict(later, medium=pending["medium"])
        self.assertEqual(decode.decode_three(mixed), 2223)
        with self.assertRaises(ValueError):
            decode.decode_three(mixed, elapsed=2288)

    def test_invalid_observations(self):
        valid = decode.expected(49_999_999)
        for bad in ({}, dict(valid, phase63=None), dict(valid, slow=None),
                    dict(valid, medium=None), dict(valid, slow=[127, 63], medium=None),
                    dict(valid, medium=[17, 8]), dict(valid, phase63=[True, 0]),
                    dict(valid, slow=[127, 62])):
            with self.assertRaises(ValueError):
                decode.decode_three(bad)
        for tick, duration in ((-1, 1), (50_000_000, 1), (False, 1), (0, 0), (0, True)):
            with self.assertRaises(ValueError):
                decode.expected(tick, duration)

    def test_costs_and_distinct_codes(self):
        report = certificate.certify()
        main = report["primary"]
        self.assertEqual((main["words"], main["feedback_pins"], main["load_edges"]), (352, 9, 2936))
        self.assertEqual((main["both_counters_observed"], main["medium_missed"],
                          main["slow_missed"], main["both_missed"]), (49_938_113, 61699, 188, 0))
        self.assertEqual(main["distinct_nonempty_codes_any_duration"], 50_061_887)
        self.assertEqual((main["joint_intervals"], main["widest"]), (855484, 63))
        alternatives = report["alternatives"].values()
        self.assertEqual({(a["feedback_pins"], a["words"]) for a in alternatives},
                         {(10, 322), (11, 320)})
        bound = report["restricted_bound"]
        self.assertEqual((bound["two_copies_at_most"], bound["minimum_engines"]), (16785409, 3))
        self.assertEqual(report["compiler_bound"]["minimum_feedback_pins"], main["feedback_pins"])

    def test_pin_bound_uses_one_miss_code_per_image(self):
        proof = certificate._compiler_bound()
        # Directly try an extra slot at each capacity limit. For zero
        # count pins the compiler rejects a 64th slot before assembly.
        for bits, largest in enumerate(((63, 63), (59, 57), (56, 54), (53, 51),
                                        (50, 48), (47, 45), (44, 42))):
            for wrap, slots in enumerate(largest):
                with self.assertRaises((AssemblyError, ValueError)):
                    firmware.ladder(slots+1, 1, bits, wrap=bool(wrap))
        sizes = proof["alphabet_sizes"]
        finite = [s["finite"] for s in sizes]
        cyclic = [s["cyclic"] for s in sizes]
        self.assertEqual(finite, [64, 121, 232, 440, 832, 1568, 2944])
        self.assertEqual(cyclic, [64, 119, 225, 425, 801, 1505, 2817])
        best = max(prod(finite[b] for b in split)
                   for split in product(range(7), repeat=3) if sum(split) <= 8)
        self.assertEqual(proof["maximizing_split"], [2, 3, 3])
        self.assertEqual((proof["max_codes_with_eight_pins"], best), (44915200, 44915200))
        self.assertLess(best, 50_000_001)


if __name__ == "__main__":
    unittest.main()
