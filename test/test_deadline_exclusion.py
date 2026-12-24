# SPDX-License-Identifier: Apache-2.0
"""Adversarial checks of the two adjacent K=29 timing conflicts."""
from collections import Counter
from itertools import product
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.spi import check_transfer, frame, registers
from experiments.resident_io.traces import Trace
from experiments.spi_deadline import exclude
from experiments.spi_deadline.firmware import compile_tight
from experiments.subset_frontier.workloads import start


def legal_frames(j):
    """Generate the same contrasts with the independent public requester."""
    for name, local in (("P", (16, 15, 15, 16)), ("A", (15, 15, 15, 16)),
                        ("B", (15, 15, 16, 15)), ("C", (15, 16, 16, 15)), ("D", (15, 16, 15, 16))):
        widths = (16, 16)*(j-1) + (15,) + local + (16,)*(13-2*j)
        yield name, widths, 0, frame(0, widths)
        if name in ("A", "D"):
            for bit in ((j, j-1) if name == "D" else (j,)):
                request = 128 >> bit
                wire = frame(request, widths)
                for i in range(sum(widths[:2*bit]), sum(widths[:2*bit])+29):
                    wire[i] &= ~2
                yield ("P" if bit != j else name)+"_data", widths, request, wire


class DeadlineExclusion(unittest.TestCase):
    def test_selected_inputs_and_observed_outputs(self):
        t = Trace()
        t.load("deadline", compile_tight().image)
        for j in range(1, 6):
            origin, wires = exclude.fixtures(j)
            self.assertEqual(origin, 32*(j-1)+30)
            for name, widths, request, wire in legal_frames(j):
                with self.subTest(boundary=j, case=name):
                    self.assertEqual(wire, wires[name])
                    start(t, 0xaa)
                    check_transfer(t.run(wire), 0xaa, widths)
                    registers(t, request, 0xaa)
            for name, wire in wires.items():
                if "_cs" in name:
                    tick, bound = int(name.split("_cs")[1]), 4
                elif name in ("low", "high"):
                    tick, bound = (-2, 21) if name == "low" else (14, 22)
                else:
                    continue
                with self.subTest(boundary=j, case=name):
                    start(t, 0xaa)
                    rows = t.run(wire)[origin+tick+2:]  # include the first synchronized observation
                    self.assertTrue(all(r.oe == 48 for r in rows[bound-1:]))
                    if name in ("low", "high"):
                        self.assertEqual(rows[bound-2].oe, 56)
                        self.assertTrue(rows[bound].halted)

    def test_both_endpoints_of_both_slots(self):
        cols = [tuple(r >> n & 1 for r in range(256)) for n in range(8)]
        choices = cols[1:7] + [tuple(r.bit_count() % 2 for r in range(256))]
        histogram = Counter()
        for msb, lsb in product(choices, repeat=2):
            tx1 = [(a << 7) | b for a, b in zip(msb, lsb)]
            fresh = {tuple(x >> n & 1 for x in slot) for slot in (range(256), tx1) for n in (7, 0)}
            hidden = [column not in fresh for column in cols[::-1]]
            gaps = sum(a and b for a, b in zip(hidden, hidden[1:]))
            self.assertGreater(gaps, 0)
            histogram[str(gaps)] += 1
        self.assertEqual(histogram, {"1": 6, "2": 18, "3": 18, "4": 6, "5": 1})
        self.assertEqual(histogram, exclude.endpoints())

    def test_only_the_time_shifted_overlap_remains(self):
        result = exclude.certificate()
        self.assertEqual(result["unexcluded"], 0)
        self.assertEqual(result["observations"], dict(previous=[-2, -1, 0], B_sck=[14, 15, 30],
                                                      B_cs=[16, 31], D_sck=[14, 15, 17], D_cs=[16]))
        self.assertEqual(result["alignment"], dict(B=[17, 31], D=[16, 30],
                                                  D_sck_cs=[29, 30], D_mosi=[29, 30]))
        early, late = (result["forks"][key] for key in ("at_15", "at_30"))
        self.assertEqual((sum(early.values()), sum(late.values())), (32, 16))
        self.assertEqual((early["issued_join"], early["pending_join"]), (1, 1))
        self.assertNotIn("issued_join", late)

    def test_weakening_the_premises_breaks_the_argument(self):
        early = exclude.contrasts(*exclude.fixtures(2, 28))
        self.assertEqual(early["D_data"], [28, 29, 30])
        relaxed = exclude.contrasts(*exclude.fixtures(2), stationary=22)
        self.assertIn(34, relaxed["high"])
        self.assertIn(18, relaxed["low"])
        for alternative in (early, relaxed):
            with self.assertRaises(ValueError):
                exclude.force(alternative)
        self.assertEqual(exclude.endpoints(extra=1)["0"], 24)

    def test_changed_branch_or_unaligned_history_fails_closed(self):
        original = exclude.fork

        def extra_branch(roles, *, pending):
            counts, joins = original(roles, pending=pending)
            if pending:
                joins.add(("D", "B"))
            return counts, joins

        with patch.object(exclude, "fork", extra_branch), self.assertRaisesRegex(ValueError, "overlap"):
            exclude.certificate()
        origin, wires = exclude.fixtures(2)
        rows = exclude.contrasts(origin, wires)
        duties = exclude.force(rows)["observations"]
        wires["D"][origin+23] ^= 2
        with self.assertRaisesRegex(ValueError, "alignment"):
            exclude.alignment(origin, wires, rows, duties)
        with self.assertRaisesRegex(ValueError, "unexpected differing pin"):
            exclude.contrasts(origin, wires)


if __name__ == "__main__":
    unittest.main()
