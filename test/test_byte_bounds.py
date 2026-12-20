# SPDX-License-Identifier: Apache-2.0
"""Independent costs, timing and corruption probes for the byte classifier."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.byte_reply import bounds, firmware


def raw(table, period=16, packing="compact"):
    image = firmware.assemble(table, period=period, packing=packing).image
    return [int(word, 16) for word in image["words"]]


class ByteBounds(unittest.TestCase):
    def test_bounds_and_witness(self):
        report = bounds.audit()
        self.assertEqual(json.loads(json.dumps(report)), report)
        graph = report["pressure"]
        self.assertEqual(graph["sensitive"], [1, 2, 4, 8, 16, 32, 12, 2])
        self.assertEqual(graph["forced_edges"], [6, 1, 1])
        self.assertEqual(graph["cover_sizes"], [3, 1, 1])
        self.assertEqual(graph["aligned_floor"], 250)
        self.assertEqual(graph["center_delay_slots"], [2, 4, 8, 16, 32, 32, 12, 2])
        self.assertEqual(graph["center_with_arms_floor"], 265)
        self.assertEqual(report["ceilings"]["compact_levels"], [2, 4, 8, 16, 32, 64, 27, 5, 1])
        self.assertEqual(report["ceilings"]["explicit"], 255)
        self.assertEqual(report["previous"]["compact"], 241)
        self.assertEqual(report["previous"]["explicit"], 247)
        self.assertEqual(report["raw_images"], 64)
        self.assertEqual(report["command_paths"], 16384)
        self.assertEqual(report["shortened_depth_and_prior_ticks"],
                         [[5, 0], [5, 1], [6, 1], [7, 1]])

    def test_pressure_pairs_without_compiler_labels(self):
        table = firmware.pressure()
        # For each fixed low five bits, tabulate the four possible high pairs
        # directly. An insensitive residual has equal entries for both x6.
        pairs = set()
        for p in range(32):
            children = tuple(tuple(table[p + (b << 5) + (hi << 6)] for hi in range(4))
                             for b in (0, 1))
            self.assertNotEqual(*children)
            pairs.add(children)
        self.assertEqual(len(pairs), 32)
        diagonal = {(a, a, b, b) for a in range(2) for b in range(2)}
        self.assertTrue({(a, b) for a in diagonal for b in diagonal if a != b} <= pairs)
        self.assertEqual(len(set().union(*pairs)), 16)

    def test_insensitive_nonconstant(self):
        table = tuple(v >> 7 for v in range(256))
        self.assertEqual(bounds.costs(table)["sensitive"], [0]*7 + [1])
        for packing, expected in (("compact", 101), ("explicit", 109)):
            words = raw(table, packing=packing)
            self.assertEqual(len(words), expected)
            bounds.check_words(table, 16, packing, words)

    def test_period_end_and_zero_branch(self):
        table = (0,)*256
        words = raw(table, 18724)
        result = bounds.check_words(table, 18724, "compact", words)
        self.assertEqual(result["shortcuts"], [(5, 0)])
        self.assertEqual(result["max_short_timeout"], 65533)
        with self.assertRaises(ValueError):
            firmware.assemble(table, period=18726)
        self.assertGreater(18726*7//2 - 1, 65535)
        pc = next(i for i, w in enumerate(words) if w & 65535 == 65533)
        words[pc] += 1
        with self.assertRaises(ValueError):
            bounds.check_words(table, 18724, "compact", words)

    def test_corrupt_branch_stop_and_reply(self):
        table = firmware.pressure()
        words = raw(table)
        branch = next(i for i, w in enumerate(words) if w >> 24 == 0xd1 and w & 65535 == 54)
        stop = next(i for i, w in enumerate(words) if w & 0xff00ffff == 0xfd000000)
        tx = words.index(0xb6480002)
        for pc, xor in ((1, 1), (4, 1), (branch, 1), (branch, 1 << 16), (branch, 1 << 26),
                        (stop, 1 << 16), (tx, 2), (tx + 1, 1 << 16)):
            changed = words.copy()
            changed[pc] ^= xor
            with self.subTest(pc=pc, xor=xor), self.assertRaises(ValueError):
                bounds.check_words(table, 16, "compact", changed)
        with self.assertRaises(ValueError):
            bounds.check_words(tuple(1-bit for bit in table), 16, "compact", words)

    def test_end_of_memory(self):
        table = firmware.pressure()
        words = raw(table, packing="explicit")
        self.assertEqual(bounds.check_words(table, 16, "explicit", words)["last_decision_pc"], 254)
        words[254] ^= 1
        with self.assertRaises(ValueError):
            bounds.check_words(table, 16, "explicit", words)

    def test_one_changed_noncenter_tick(self):
        # Each first-tick pulse exactly mimics the odd command until the next
        # cell. Static CS consumes all remaining samples in the current cell.
        for table, even in ((firmware.pressure(), 0x20), (firmware.previous(), 0x04)):
            words = raw(table)
            self.assertEqual(words[4] & 0xff00ffff, 0xfd00000f)
            self.assertEqual(words[5] & 0xff00ffff, 0xd100000e)
            self.assertNotEqual(table[even], table[even+1])


if __name__ == "__main__":
    unittest.main()
