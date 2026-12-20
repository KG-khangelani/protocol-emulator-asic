# SPDX-License-Identifier: Apache-2.0
"""Check direct serial costs by enumerating physical fall-through choices."""
from __future__ import annotations

from functools import lru_cache
from itertools import product
from pathlib import Path
from random import Random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.certificates import verify_binary, verify_cost
from experiments.resident_io.serial import serial_program
from experiments.resident_io.traces import Trace, check_pulses


def direct_minimum(table):
    """Optimize the unshared direct grammar without paths, matching or antichains.

    Each two-word test has a private physical successor at PC+2. For c copies
    of one residual we can send 0 through c of those fall-throughs to the one
    child and the rest to the zero child. Branches can reuse any copy. Each
    residual with no fall-through therefore needs exactly one new copy, as
    all its incoming edges are branches. Extra copies can only add downstream
    obligations. The terminal cost is six words per copy, with three entry
    and five error words shared across the image.
    """
    levels = []
    for depth in range(len(table).bit_length()):
        stride = 1 << depth
        levels.append(sorted({table[prefix::stride] for prefix in range(stride)}))

    @lru_cache(None)
    def cost(depth, copies):
        if depth == len(levels) - 1:
            return 6 * sum(copies)
        children = levels[depth+1]
        least = float("inf")
        for ones in product(*(range(n+1) for n in copies)):
            required = [0] * len(children)
            for residual, count, high in zip(levels[depth], copies, ones):
                required[children.index(residual[::2])] += count - high
                required[children.index(residual[1::2])] += high
            following = tuple(max(1, n) for n in required)
            least = min(least, cost(depth+1, following))
        return 2 * sum(copies) + least

    return 3 + cost(0, (1,)) + 5


class SerialCrosscheck(unittest.TestCase):
    def test_minimum_matches_certificate_and_direct_image(self):
        rng = Random(30464)
        for bits, count in ((1, 4), (2, 16), (3, 256), (4, 500), (5, 100)):
            for index in range(count):
                if bits <= 3:
                    table = tuple((index >> x) & 1 for x in range(1 << bits))
                else:
                    table = tuple(rng.randrange(2) for _ in range(1 << bits))
                with self.subTest(bits=bits, index=index, table=table):
                    minimum = direct_minimum(table)
                    _, image, cert = serial_program(table, 8, share=False)
                    self.assertEqual(verify_cost(table, cert["direct"]), minimum)
                    self.assertEqual(len(image["words"]), minimum)
                    verify_binary(table, 8, image, cert)

    def test_asymmetric_predicates_after_listen_timeout(self):
        cases = (
            (8, 8, 65, lambda x: ((x & 1) & (x >> 7)) ^ ((x >> 4) & 1)),
            (9, 18, 64, lambda x: int((x & 0x17) == 0x13 or (x >> 4) & 15 == 6)),
        )
        for bits, period, words, predicate in cases:
            with self.subTest(bits=bits, period=period):
                table = tuple(predicate(x) for x in range(1 << bits))
                _, image, cert = serial_program(table, period)
                self.assertEqual(len(image["words"]), words)
                verify_binary(table, period, image, cert)
                trace = Trace()
                trace.load("asymmetric", image)
                raw = [2] * 65540  # Cross the 16-bit listen timeout before the first start.
                expected = []
                for value in Random(9191).sample(range(len(table)), len(table)):
                    stop_center = len(raw) + (bits+1)*period + period//2
                    expected.append((stop_center+3, 1, 16 if predicate(value) else 32))
                    # Pin 1 carries a start, LSB-first data and exactly one stop cell.
                    data = format(value, f"0{bits}b")[::-1]
                    for digit in "0" + data + "1":
                        raw.extend([2 * int(digit)] * period)
                check_pulses(trace.run(raw + [2]*20), expected)


if __name__ == "__main__":
    unittest.main()
