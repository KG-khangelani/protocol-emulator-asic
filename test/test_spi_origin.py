# SPDX-License-Identifier: Apache-2.0
"""Independent G27 check of the payload supplying the final receive byte."""
from itertools import combinations, product
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.spi_aperture import search

# Bit n of a set denotes a possible *whole* payload byte n. A serial
# observation filters all 256 candidates in parallel, in register order.
ALL = (1 << 256) - 1
EMITS = [[sum(1 << n for n in range(256) if n >> i & 1 == b) for b in (0, 1)] for i in range(8)]
REQUESTS = (0xab, 0xad, 0xb5)


def fixture(request, prefix):
    """Independently build the sampled input and the public reply on each tick."""
    # Five idle execution ticks, eight 16+16 bits, sixteen low ticks, then
    # deselection and HALT on its fifth tick. Inputs lag raw pins by two.
    for tick in range(5 + 8*32 + 16 + 5):
        bit, phase = divmod(tick - 5 - 2, 32)
        if 0 <= bit < 8:
            mosi = (request >> (7-bit)) & 1 if phase >= prefix else 0
            pins = 2*mosi + int(phase >= 16)
        else:
            pins = 0 if bit == 8 and phase < 16 else 4
        # Public outputs lag the raw bit start by four ticks. For replies
        # AA and 55 both change at each internal boundary. Give the search
        # extra freedom by ignoring the first enable at tick 9.
        index, offset = divmod(tick - 5 - 4, 32)
        live = (0xaa >> (7-index)) & 1 if 0 <= index < 8 else None
        yield pins, live, 1 <= index < 8 and offset == 0


def origins(request, prefix=3, *, enforce_changes=True):
    """Allow a group anywhere, idle gaps and any earlier discarded results.

    With at most one phase operation available, path.sv implies that a
    response change inside an uninterrupted STEP group requires a STEP
    on TX pin 3. A group on another TX pin has unconstrained payload.
    No instruction budget, address order or program is imposed here.
    """
    timeline = list(fixture(request, prefix))
    result = {}
    for rx, msb, miso in product(range(8), (False, True), (False, True)):
        if miso and rx == 3:
            continue  # v1 requires distinct TX and RX
        # possible[k] is the bitset after k matching samples. The empty
        # and complete cases survive every tick so the start and end are free.
        possible = [ALL] + [0]*8
        for pins, live, change in timeline:
            must_step = enforce_changes and change
            previous = possible.copy()
            if must_step:
                possible[1:8] = [0]*7
                if not miso:
                    continue
            for k, choices in enumerate(previous[:8]):
                index = 7-k if msb else k
                if not choices or pins >> rx & 1 != request >> index & 1:
                    continue
                if miso and live is not None:
                    choices &= EMITS[index][live]
                possible[k+1] |= choices
        if possible[8]:
            result[rx, msb, miso] = {n for n in range(256) if possible[8] >> n & 1}
    return result


class SpiOriginTests(unittest.TestCase):
    def test_bitset_search_matches_g27_and_excludes_two_arbitrary_payloads(self):
        # Both registers may be arbitrary fixed functions of the reply.
        # At AA they provide at most two bytes. Even allowing a different
        # slot, timing and order for each request cannot hit three disjoint sets.
        expected = {
            0xab: ({0x33, 0xcc}, {0x67, 0x98}),
            0xad: ({0x31, 0xce}, {0x63, 0x9c}),
            0xb5: ({0x39, 0xc6}, {0x73, 0x8c}),
        }
        sets = []
        for request in REQUESTS:
            with self.subTest(request=hex(request)):
                result = origins(request)
                lsb, msb = expected[request]
                self.assertEqual(result, {(0, False, True): lsb, (0, True, True): msb})
                candidates = set.union(*result.values())
                examples, pins, other = search.schedules(request)
                self.assertEqual(candidates, set(examples))
                self.assertEqual(candidates, search.transitions(request))
                self.assertEqual(pins, [0])
                self.assertFalse(other)
                for payload, history in examples.items():
                    search.verify_example(request, payload, history)
                sets.append(candidates)
        self.assertEqual(len(sets), 3)
        self.assertTrue(all(a.isdisjoint(b) for a, b in combinations(sets, 2)))
        pairs = product(range(256), repeat=2)
        self.assertFalse(any(all(x in s or y in s for s in sets) for x, y in pairs))

    def test_early_data_and_relaxed_response_change_the_answer(self):
        for request in REQUESTS:
            with self.subTest(request=hex(request)):
                early = origins(request, prefix=2)
                self.assertIn(0xaa, early[1, True, True])
                loose = origins(request, enforce_changes=False)
                self.assertEqual(loose[1, True, False], set(range(256)))


if __name__ == "__main__":
    unittest.main()
