# SPDX-License-Identifier: Apache-2.0
"""Check G35 against closed-form intervals, independently timed samples and public pins."""
from copy import copy, deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.arrival import firmware as earlier
from experiments.interleaved import certificate, decode, firmware
from tools.assembler import AssemblyError, assemble
from tools.od128_sim import Od128Chip


def intervals(bits, widths, post, wrap_pc=None):
    """No instruction inspection. A count change clears k low ones.

    Yield the HALT code and interval size. Consecutive probes before SET
    sample only odd offsets. After SET every offset except zero is sampled.
    """
    old_pc = 4*bits+1
    for count in range(1 << bits):
        for j, width in enumerate(widths):
            yield old_pc+4+2*j, count, width, "all"
        k = len(f"{count:b}".split("0")[-1])
        if k < bits:
            yield old_pc, count, 2*(k+1), "odd"
            yield 4*k+4, count+1, 2+post[k], "after"
        elif wrap_pc is not None:
            yield old_pc, count, 2*bits, "odd"
            yield wrap_pc, 0, 2, "after"
        elif bits > 1:
            yield old_pc, count, 2*(bits-1), "odd"


def start(program):
    chip = Od128Chip()
    chip.load_program(program.image)
    for _ in range(6):
        chip.tick()
    chip.tick(uio_in=1)
    return chip


def onsets(program, ticks):
    """Sample every intervening clock once, forking only before STOP."""
    base = start(program)
    for t in range(max(ticks)+1):
        feedback = base.outputs(0)["uio_out"]
        if t in ticks:
            for width in (1, 2):
                trial = copy(base)
                pins = feedback
                for elapsed in range(12):
                    row = trial.tick(uio_in=pins | (2 if elapsed < width else 0))
                    pins = row["uio_out"] & row["uio_oe"]
                    if row["uo_out"] >> 6 == 2:
                        pc = trial.tick(ui_in=0x66, uio_in=pins)["uo_out"]
                        yield (t, width), (pc, pins >> 2, elapsed)
                        break
                else:
                    yield (t, width), None
        base.tick(uio_in=feedback)


class InterleavedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.programs = firmware.programs()
        cls.tables = {name: decode.layout(p) for name, p in cls.programs.items()}

    def check_schedule(self, table, expected):
        rows = list(expected)
        self.assertEqual(len(rows), len(table.bins))
        lo = 0
        for (pc, count, length, mode), b in zip(rows, table.bins):
            hi = lo+length-1
            self.assertEqual(b, (pc, count, lo, hi, lo+int(mode != "all")))
            self.assertEqual(table.decode((pc, count)), b)
            offsets = {0, length-1} if mode == "all" else range(length)
            for offset in offsets:
                tick = lo+offset
                delayed = (mode == "odd" and offset % 2 == 0) or (mode == "after" and offset == 0)
                self.assertEqual(table.lookup(tick), (pc, count))
                self.assertEqual(table.sample(tick), tick+int(delayed))
                self.assertEqual(table.halt(tick), tick+int(delayed)+3)
            lo += length
        self.assertEqual(lo, table.period)

    def test_second_and_final_overflow(self):
        p = firmware.second()
        t = decode.layout(p)
        self.check_schedule(t, intervals(6, [17756]*24+[17755]*20, (0, 0, 1, 0, 0, 0)))
        self.assertEqual((len(p.image["words"]), t.period, t.hold), (128, 50_000_000, 2))
        self.assertEqual((t.lookup(49_999_999), t.lookup(50_000_000)), ((25, 63), (127, 63)))
        self.assertEqual(t.halt(None), 50_000_003)
        self.assertIsNone(t.pins(127, 252, 252))
        with self.assertRaises(ValueError):
            t.pins(127, 248, 252)
        r = certificate.certify(p)
        self.assertEqual((r["bins"], r["blind_ticks"], r["max_width"]), (2943, 188, 17756))
        self.assertEqual((r["carry_ticks"], r["terminal_ticks"]), (374, 10))

    def test_every_short_onset_with_both_durations(self):
        # The only changes to the full image shorten the 44 ordinary waits.
        long = firmware.second().image["words"]
        short = firmware.short().image["words"]
        self.assertEqual([i for i, (a, b) in enumerate(zip(long, short)) if a != b],
                         list(range(28, 116, 2)))
        self.assertTrue(all(long[i][:4] == short[i][:4] for i in range(128)))
        result = certificate.short_sweep()
        self.assertEqual((result["onsets"], result["cases"]), (3200, 6400))
        self.assertEqual((result["one_tick_overflows"], result["two_tick_overflows"]), (188, 0))

    def test_public_scan_set_and_rollover(self):
        reads = dict(onsets(self.programs["medium"], {1760, 1761, 1762, 56496, 56506, 56507, 56508}))
        self.assertEqual(reads[1760, 2], (21, 0, 4))
        self.assertEqual(reads[1761, 1], (21, 0, 3))
        self.assertEqual(reads[1762, 2], (4, 1, 4))
        self.assertEqual(reads[56496, 2], (21, 31, 4))
        self.assertEqual(reads[56506, 2], (100, 0, 4))
        self.assertEqual(reads[56507, 1], (100, 0, 3))
        self.assertEqual(reads[56508, 1], (25, 0, 3))
        for tick in (1760, 1762, 56496, 56506):
            self.assertIsNone(reads[tick, 1])
        self.assertIsNone(self.tables["medium"].halt(None))

    def test_independent_raw_intervals(self):
        self.assertEqual(self.programs["phase63"].image, earlier.ladder(63, 1, wrap=True).image)
        self.check_schedule(self.tables["medium"], intervals(5, [55]*32, [0]*5, wrap_pc=100))
        self.check_schedule(self.tables["slow"], intervals(5, [56445]*32, [0]*5))
        for key, words, period, missed in (("medium", 101, 56508, 94), ("slow", 98, 57799864, 92)):
            p = self.programs[key]
            r = certificate.certify(p)
            self.assertEqual((len(p.image["words"]), r["period"], r["blind_ticks"]),
                             (words, period, missed))

    def test_exact_union_of_boundary_ticks(self):
        proof = certificate.exact()
        medium, slow = self.tables["medium"], self.tables["slow"]
        # Count the union of both sets of cut points without lifting any
        # intervals. Coincident cuts produce only one new joint interval.
        starts = {b.lo for b in medium.bins}
        n = sum(len(range(a, 50_000_000, medium.period)) for a in starts)
        n += sum(b.lo < 50_000_000 and b.lo % medium.period not in starts for b in slow.bins)
        self.assertEqual(n, proof["joint_intervals"])
        self.assertEqual((n, proof["distinct_ticks"], proof["widest"]), (963617, 50_000_000, 55))
        self.assertEqual((proof["words"], proof["load_edges"], proof["feedback_pins"]), (326, 2722, 10))
        # Check all slow cuts and a full set of early and late medium cuts.
        ticks = {b.lo for b in slow.bins}
        for start in starts:
            ticks.add(start)
            ticks.add(start+((49_999_999-start)//medium.period)*medium.period)
        for t in ticks:
            for tick in (t-1, t, t+1):
                if 0 <= tick < 50_000_000:
                    self.assertEqual(decode.decode_three(decode.expected(tick)), tick)

    def test_skew_missing_and_inconsistent_codes(self):
        codes = decode.expected(17)
        codes["phase63"] = decode.expected(18)["phase63"]
        self.assertEqual(decode.decode_three(codes), 18)
        last = {"phase63": (100, 0), "medium": (61, 26), "slow": (67, 27)}
        self.assertEqual(decode.decode_three(last), 49_999_999)
        outside = {n: t.lookup(50_000_000) for n, t in self.tables.items()}
        for bad in ({}, outside, dict(last, slow=(97, 31)), dict(last, medium=(100, 31)),
                    dict(decode.expected(0), phase63=(126, 0))):
            with self.assertRaises(ValueError):
                decode.decode_three(bad)

    def test_initial_layout_cannot_skip_37_words(self):
        # First attempt placed every carry word before the initialization.
        source = firmware.second().source.splitlines()
        cut = source.index("carry:")
        first = source[:3] + source[cut:] + source[3:cut]
        with self.assertRaisesRegex(AssemblyError, "37 words.*31"):
            assemble("\n".join(first))

    def test_rehashed_wrong_probe_and_direction(self):
        for pc, mask in ((1, 1 << 26), (2, 1 << 10), (3, 1), (26, 1), (116, 1 << 27), (127, 1)):
            p = deepcopy(firmware.second())
            words = p.image["words"]
            words[pc] = f"{int(words[pc], 16) ^ mask:08x}"
            data = b"".join(int(w, 16).to_bytes(4, "little") for w in words)
            p.image["binary_sha256"] = sha256(data).hexdigest()
            with self.assertRaises(ValueError):
                certificate.certify(p)
        for args in ((45, 1, 6), (1, 0, 2), (1, 1, 7), (1, 2, True), (2, [1], 1)):
            with self.assertRaises(ValueError):
                firmware.ladder(*args)


if __name__ == "__main__":
    unittest.main()
