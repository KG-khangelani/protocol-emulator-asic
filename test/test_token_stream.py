# SPDX-License-Identifier: Apache-2.0
"""CRC, stuffing, timing and composition checks for the digital token monitor."""
from __future__ import annotations

from fractions import Fraction as Q
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.traces import Trace
from experiments.token_stream.cases import pipeline
from experiments.token_stream.firmware import GOOD, SEED, crc5, examples, order, receiver, transition
from experiments.token_stream.peer import VECTORS, checksum, encode, field
from experiments.token_stream.timing import aperture, certificate


def checksum_stream(fields, step):
    t = Trace()
    t.load("crc", crc5().image)
    pins = [0]*5
    for bits in fields:
        for bit in bits:
            pins.extend([1, int(bit)*2] + [0]*(step-2))
        pins.extend([0]*82)
    rows = t.run(pins)
    return [r.value for r in rows if r.value], rows[-1]


class TokenStreamTests(unittest.TestCase):
    def test_usb_if_examples_and_reversed_residue(self):
        for data, expected in VECTORS:
            self.assertEqual(checksum(data), expected)
            q = SEED
            for bit in data + expected:
                q = transition(q, int(bit))
            self.assertEqual(q, GOOD)
            self.assertEqual(f"{q:05b}"[::-1], "01100")

    def test_all_fields(self):
        valid = set()
        for i in range(65536):
            q = SEED
            bits = f"{i:016b}"
            for bit in bits:
                q = transition(q, int(bit))
            self.assertEqual(q == GOOD, checksum(bits[:11]) == bits[11:])
            if q == GOOD:
                valid.add(bits)
        self.assertEqual(valid, {field(i) for i in range(2048)})

    def test_one_cycle_over_all_states(self):
        cycle = order()
        self.assertEqual({q for q, _ in cycle}, set(range(32)))
        for (q, b), (next_q, _) in zip(cycle, cycle[1:] + cycle[:1]):
            self.assertEqual(transition(q, b), next_q)
            self.assertNotEqual(transition(q, b ^ 1), next_q)

    def test_300_fields_no_host(self):
        fields = [field(i) for i in range(300)]
        marks, last = checksum_stream(fields, 3)
        self.assertEqual(marks, [16]*300)
        self.assertFalse(last.halted)

    def test_short_strobe_alias_and_long_gap(self):
        for gap in (3, 74, 75):
            marks, last = checksum_stream([field(3)], gap)
            self.assertEqual(marks, [16])
            self.assertFalse(last.halted)
        self.assertTrue(checksum_stream([field(3)], 2)[1].halted)
        self.assertNotEqual(checksum_stream([field(1036)], 76)[0], [16])

    def test_missing_length_is_real(self):
        short = "0"*10
        self.assertEqual(checksum_stream([short + checksum(short)], 3)[0], [16])

    def test_boundaries_and_bit_stuffing(self):
        c = certificate()
        self.assertEqual((c["phase_ticks"], c["phases_scored"]), (23, 32))
        self.assertLess(Q(c["lower_ticks"]), Q(197, 6))
        self.assertGreater(Q(c["upper_ticks"]), Q(203, 6))
        self.assertLess(aperture(16)["hi"], Q(203, 6))
        self.assertEqual(encode(field(7))[1][0], 19)
        cells, stuffed = encode(field(1036))
        self.assertEqual(stuffed[-1], len(cells)-4)
        self.assertEqual(cells[-3:], [0, 0, 2])
        for invalid in (True, -1, 2048, 0.5):
            with self.assertRaises(ValueError):
                field(invalid)

    def test_length_gate_and_lost_lock_regression(self):
        images = examples()
        self.assertEqual([v.summary()["words"] for v in images.values()], [128, 77, 13])
        with TemporaryDirectory() as folder:
            root = Path(folder)
            current = pipeline(root / "new", images)
            old = pipeline(root / "old", dict(images, line=receiver(relock=False)), before=True)
        self.assertEqual((current["cases"], current["accepts"]), (68, 36))
        self.assertEqual(len(old["controls"]["slow-before"]["bits"]), 11)
        controls = current["controls"]
        self.assertEqual(controls["valid-0-203/6-0"]["result"], 16)
        for key in ("wrong-length-15", "omit-last-stuff"):
            self.assertEqual(controls[key]["crc"][0][1], 16)
            self.assertEqual(controls[key]["result"], 32)


if __name__ == "__main__":
    unittest.main()
