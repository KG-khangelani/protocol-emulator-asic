# SPDX-License-Identifier: Apache-2.0
"""Independent clock arithmetic, malformed frames and negative controls for G40."""
from __future__ import annotations

import copy
from itertools import product
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.spi_window import firmware, limit, peer, public, run
from experiments.spi_window.graph import Graph
from tools import spi_window as lab
from tools.assembler import assemble
from tools.production_sram import verify


class Timing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images, cls.graphs = run.collection()

    def test_phase_recurrence_four(self):
        # Independently propagate clocks through the seven identical
        # blocks and the terminal polling block. No PC or simulator here.
        delays = {2}
        for bit in range(8):
            results = set()
            for lag, low, high in product(delays, range(15, 23), range(15, 23)):
                rise = low-lag
                fall = rise+high
                self.assertGreaterEqual(rise-2, 3)
                self.assertLessEqual(rise, 20)
                self.assertGreater(fall, 19)
                first = max(19, rise)+5
                if bit != 7:
                    second = first+(7 if fall > first else 2)
                    confirm = second+(9 if fall > second else 2)
                    self.assertLessEqual(fall, confirm+1)
                    results.add(max(0, confirm-fall)+2)
                else:
                    poll = next(t for t in range(first, first+21, 5) if t >= fall)
                    results.add(poll+3-fall)
            self.assertEqual(results, set(range(2, 11) if bit != 7 else range(3, 8)))
            delays = results
        self.assertEqual({w["opcode"] for w in self.images["four"]["instructions"]},
                         {"WAIT_PIN", "SET", "SHIFT_STEP", "HALT"})
        data = peer.transfer(self.graphs["four"], (15, 22), (15, 22))
        self.assertEqual(data["byte_schedule_pairs"], 2**64)
        self.assertEqual(data["release_public_offset"], [3, 7])

    def test_exact_forks(self):
        proof = limit.certificate()
        self.assertEqual(len(proof["v1"]), 5)
        self.assertTrue(all(not r["possible_tx"] for r in proof["v1"]))
        self.assertIn(4, proof["preserve_example"]["possible_tx"])
        self.assertEqual(proof["observation"]["select_four"][-1], [])
        for key, end in [("exact", 16), ("triple", 17)]:
            result = peer.transfer(self.graphs[key], (15, end), (15, end), exact=True)
            self.assertEqual(result["drive_public_offset"], [4, 4])
            with self.assertRaises(ValueError):
                peer.transfer(self.graphs[key], (15, 16), (15, end+1), exact=True)
        with self.assertRaisesRegex(ValueError, "misplaced update"):
            peer.transfer(self.graphs["adaptive"], (15, 16), (15, 16), exact=True)

    def test_corrected_deadlines(self):
        for key, expected in (("legacy", (6, 128, 124)), ("one_guard", (5, 75, 77)),
                              ("overrun", (4, 92, 94)), ("wide", (4, 90, 92)),
                              ("adaptive", (4, 34, 52)), ("omitted", (4, 34, 93))):
            s = peer.safety(self.graphs[key])
            self.assertEqual((s["high_cs"], s["stationary_0"]["halt"], s["stationary_1"]["halt"]), expected)
        with self.assertRaisesRegex(ValueError, "late release"):
            peer.transfer(self.graphs["initial"], (15, 21), (15, 21))

    def test_aborted_last_clock(self):
        for k in ("legacy", "wide"):
            bench = public.Public(self.images[k], self.graphs[k])
            after_rise = public.cut(bench, 15, 16)
            last = public.cut(bench, 66, 1056)
            self.assertEqual(after_rise["release"], 7 if k == "legacy" else 5)
            self.assertEqual(last["early_done"], k == "legacy")
            self.assertEqual(last["rx"], 0x69 if k == "legacy" else 0x96)
            self.assertEqual(last["retry"] == "delivered", k == "wide")

    def test_reject_unsupported_control(self):
        with self.assertRaisesRegex(ValueError, "unavailable branch"):
            Graph(self.images["triple"])
        bad = firmware.four().source.replace("pin=0", "pin=1", 1)
        with self.assertRaisesRegex(ValueError, "data-dependent"):
            Graph(assemble(bad))
        g = copy.copy(self.graphs["adaptive"])
        done = next(i for i, v in enumerate(g.nodes) if v.marker == 1)
        g.edges = ((done,)*4, *g.edges[1:])
        with self.assertRaisesRegex(ValueError, "DONE before RX"):
            peer.safety(g)

    def test_earlier_probe_kept(self):
        for k, done in (("omitted", 13), ("adaptive", 0), ("four", 0)):
            bench = public.Public(self.images[k], self.graphs[k])
            erased = public.missing(bench)
            self.assertEqual((erased["cases"], len(erased["done"])), (63, done))

    def test_one_tick_more(self):
        for name, end in (("four", 22), ("adaptive", 23), ("wide", 81)):
            lo = run.BOUNDS[name][0]
            with self.assertRaises(ValueError):
                peer.transfer(self.graphs[name], (lo, end+1), (lo, end+1))


class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = lab.library()
        cls.evidence = json.loads(cls.lib[0])

    def test_replay_bound_to_induction_and_gates(self):
        mutations = (("digital", "checks", "graphs", "four", "table_sha256"),
                     ("digital", "checks", "graphs", "trimmed", "engine_sha256"),
                     ("digital", "backends", "extension_gates", "wide"),
                     ("model", "adaptive", "safety", "high_cs"),
                     ("model", "wide", "public", "last_fall", "rx"))
        self.assertEqual(self.evidence["production"], verify())
        for path in mutations:
            bad = copy.deepcopy(self.evidence)
            node = bad
            for k in path[:-1]:
                node = node[k]
            node[path[-1]] = 0
            with self.subTest(path=path), self.assertRaises(ValueError):
                run.audit(bad)

    def test_program_selection(self):
        for width, name in [(15, "exact"), (16, "exact"), (17, "four"), (22, "four"), (23, "adaptive")]:
            self.assertEqual(lab.choose("auto", (width,)), (name, (width,)*16))
        for widths in ([], [14], [15]*15, [15]*15+[24], [True]*16):
            with self.assertRaises(ValueError):
                lab.choose("auto", widths)
        for key in ("compact", "exact", "triple"):
            with self.assertRaises(ValueError):
                lab.choose(key, (15, 22))

    def test_replay_and_export(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "one"
            r = lab.example(self.lib, "auto", lab.DEFAULT, 0x3c, 0x81, "last", dest)
            self.assertEqual((r["rx"], r["miso"], r["profile"]), (0x81, 0x3c, "four"))
            self.assertEqual(len((dest / "program.bin").read_bytes()), 4*127)
            self.assertIn("s_miso", (dest / "spi.vcd").read_text())
            self.assertEqual(len((dest / "public.hex").read_text().splitlines()), r["public_edges"])
            with self.assertRaises(FileExistsError):
                lab.example(self.lib, "auto", lab.DEFAULT, 0x3c, 0x81, 5, dest)

    def test_byte_independence_and_validation(self):
        for name, width in lab.PROFILES.items():
            hashes = set()
            for tx, rx, cut in ((0, 255, 0), (255, 0, 5), (0x96, 0x69, "last")):
                r = lab.example(self.lib, name, (15, width), tx, rx, cut)
                hashes.add(r["program_sha256"])
                self.assertEqual((r["miso"], r["rx"]), (tx, rx))
            self.assertEqual(len(hashes), 1)
        for tx, rx, cut in ((-1, 0, 6), (5, 256, 5), (0, 0, 4), (0, 0, 241)):
            with self.assertRaises(ValueError):
                lab.example(self.lib, "auto", (15,), tx, rx, cut)

    def test_swapped_template_rejected(self):
        raw, src = self.lib
        with self.assertRaisesRegex(ValueError, "unverified program"):
            lab.example((raw, dict(src, four=src["adaptive"])), "auto", (22,), 1, 2, 5)

    def test_export_matched_counterexample(self):
        clips = lab.captured(self.lib[0])
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "pair"
            values = lab.compare_retry(clips, dest)
            self.assertEqual(json.loads((dest / "comparison.json").read_bytes()), values)
            self.assertEqual([values[k]["fresh"] for k in ("legacy", "wide")], [False, True])
            for k in clips:
                text = (dest / (k+".vcd")).read_text()
                self.assertIn("#160\n", text)
                self.assertTrue(text.endswith("#6000\n0!\n"))
            with self.assertRaises(FileExistsError):
                lab.compare_retry(clips, dest)
        with self.assertRaisesRegex(ValueError, "retry mismatch"):
            lab.compare_retry(dict(clips, wide=clips["legacy"]))


if __name__ == "__main__":
    unittest.main()
