# SPDX-License-Identifier: Apache-2.0
"""Independent phase arithmetic, tighter clocks and corrupt receipt controls."""
from __future__ import annotations

from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.spi_ceiling import limit, run
from experiments.spi_window import peer, public
from experiments.spi_window.graph import Graph
from tools.production_sram import verify


class Ceiling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images, cls.graphs = run.collection()

    def test_separate_polling_arithmetic(self):
        # Start at the first low sample of any bit. There are 41 tests
        # inside each counted loop, then a final opportunity outside.
        # No graph transition or instruction decoder enters this check.
        delays = {1}
        for _ in range(8):
            new = set()
            for lag, low, high in product(delays, range(7, 88), range(7, 88)):
                self.assertGreaterEqual(low-lag-2, 3)
                self.assertLess(lag+2, low)
                rising = next(t for t in (*range(lag+5, lag+86, 2), lag+86) if t >= low)
                self.assertIn(rising-low, (0, 1))
                end = low+high
                self.assertLess(rising+2, end)
                falling = next(t for t in range(rising+5, rising+88, 2) if t >= end)
                new.add(falling+1-end)
            self.assertEqual(new, {1, 2})
            delays = new

    def test_observation_and_address_costs(self):
        r = limit.certificate()
        self.assertEqual(r["last_candidate"], [7, 88])
        self.assertEqual([limit.first_halt(87, d) for d in range(4)], [90, 91, 92, 93])
        self.assertEqual(r["loop"]["prefix_count"], 24)
        self.assertTrue(all(h < p <= 6 and 7 <= a <= b <= 37 for h, p, a, b in r["loop"]["positions"]))
        self.assertEqual(r["required_addresses"], 6*15*2)
        self.assertEqual(r["instructions"]["without_loop"], 4*39)
        self.assertEqual(r["instructions"]["minimum"], 5)
        self.assertEqual(r["v1"]["address_span"], 1+2*(78-10))
        self.assertLess(r["v1"]["discounted_skip"], 128)
        self.assertNotIn("0", r["v1"]["classes_by_adjacent_pairs"])

    def test_late_low_and_early_clock(self):
        hold, loose = self.graphs["hold"], self.graphs["loose"]
        for k in (hold, loose):
            with self.assertRaisesRegex(ValueError, "unavailable branch"):
                Graph(self.images["hold" if k is hold else "loose"])
        self.assertEqual(peer.transfer(hold, (7, 87), (7, 87))["schedules"], 81**16)
        with self.assertRaises(ValueError):
            peer.transfer(hold, (7, 88), (7, 87))
        self.assertEqual(peer.transfer(loose, (7, 88), (7, 88))["schedules"], 82**16)
        bench = public.Public(self.images["hold"], hold)
        for width, verdict in ((6, "miso_aperture"), (7, "delivered"), (87, "delivered"), (88, "stall")):
            widths = (width,)*16
            rows, rx, flag = bench.case(str(width), public.frame(public.RX, widths))
            self.assertEqual(public.judge(rows, widths, public.RX, rx, flag), verdict)

    def test_stationary_extrema_and_retry(self):
        for name, expected in (("hold", [93, 93]), ("loose", [95, 98])):
            graph = self.graphs[name]
            times = []
            for level in (0, 1):
                # Reverse the fixed-level transitions, one layer per clock.
                done = {i for i, node in enumerate(graph.nodes) if node.halt}
                steps = 0
                while len(done) < len(graph.nodes):
                    incoming = {i for i in range(len(graph.nodes)) if graph.advance(i, level) in done}
                    self.assertLess(done, incoming)
                    done = incoming
                    steps += 1
                times.append(steps)
            self.assertEqual(times, expected)
            w = run.MAXIMUM[name]
            case = public.cut(public.Public(self.images[name], graph), w, 16*w)
            self.assertEqual((case["retry"], case["rx"], case["early_done"], case["early_halt"]),
                             ("delivered", 0x96, False, False))

    def test_audit_detects_decoupled_record(self):
        report = json.loads(run.EVIDENCE.read_bytes())
        self.assertEqual(report["production"], verify())
        self.assertEqual(report["inputs"], run.sources())
        for path in (("lower", "required_addresses"), ("digital", "core"),
                     ("digital", "build", "route", "netlist"), ("digital", "checks", "rules", "v1", "fault",
                                                              "counterexample_step"),
                     ("digital", "checks", "graphs", "hold", "table_sha256"),
                     ("model", "hold", "public", "cuts", 1, "rx"),
                     ("model", "loose", "trace", "vectors_sha256"),
                     ("digital", "backends", "gates", "loose")):
            copy = deepcopy(report)
            item = copy
            for part in path[:-1]:
                item = item[part]
            item[path[-1]] = 0
            with self.subTest(path=path), self.assertRaises(ValueError):
                run.audit(copy)


if __name__ == "__main__":
    unittest.main()
