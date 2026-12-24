# SPDX-License-Identifier: Apache-2.0
"""Verify the original 12 choices and both success and refusal paths."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.four_op.programs import ALLOWED
from experiments.resident_io.spi import check_transfer, registers
from experiments.resident_io.traces import Trace
from experiments.spi_aperture.workloads import perturb
from experiments.spi_profiles import catalog, loop, select
from experiments.subset_frontier.program import SPLIT
from tools.assembler import assemble, load_plan, program_bytes
from tools.production_sram import verify


class Profiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = catalog.portfolio()
        cls.previous = json.loads(catalog.prior.EVIDENCE.read_bytes())
        cls.record = json.loads(catalog.EVIDENCE.read_bytes())
        cls.production = verify()

    def test_memory_class_tradeoff(self):
        cases = ((0, "step", "loop2_wait"), (3, "split", "loop17_wait"),
                 (17, "split", "loop17_wait"), (18, "guarded", "loop27_wait"),
                 (27, "guarded", "loop27_wait"), (28, "guarded", "loop28_wait"))
        for k, few, small in cases:
            for objective, expect in (("classes", few), ("words", small)):
                reason, selected = catalog.choose(self.p, k=k, minimize=objective)
                self.assertEqual((reason, selected.name), ("selected", expect))
        self.assertEqual(catalog.choose(self.p, k=0, words=40)[1].name, "loop2_set")
        self.assertEqual(catalog.choose(self.p, k=29, stationary=33)[1].name, "last")

    def test_reject_and_distinguish_unknown(self):
        for query, expected in (
            (dict(k=30), "indistinguishable_requests"),
            (dict(k=29), "strict_timing_conflict"),
            (dict(k=29, stationary=22), "no_tested_fit"),  # later G31 adds a witness
            (dict(k=28, words=34), "no_tested_fit"),
            (dict(k=3, allowed=ALLOWED), "insufficient_classes"),
            (dict(k=0, allowed=SPLIT-{"SAMPLE"}), "insufficient_classes"),
        ):
            self.assertEqual(catalog.choose(self.p, **query), (expected, None))
        for bad in (dict(k=True), dict(k=-1), dict(words=0), dict(words=129),
                    dict(stationary=19), dict(stationary=34), dict(allowed=["BURST"]),
                    dict(minimize="power")):
            with self.assertRaises(ValueError):
                catalog.choose(self.p, **bad)

    def test_every_budget_and_optimization_order(self):
        # Brute-force the ordering without calling the production cost function.
        for k in (0, 3, 18, 28, 29):
            eligible = [p for p in self.p.values() if p.k >= k]
            for limit in range(1, 129):
                fit = [p for p in eligible if p.words <= limit]
                for objective in ("classes", "words"):
                    why, row = catalog.choose(self.p, k=k, words=limit, stationary=33, minimize=objective)
                    if not fit:
                        self.assertEqual((why, row), ("no_tested_fit", None))
                        continue
                    self.assertIn(row, fit)
                    for other in fit:
                        a, b = (len(row.operations), row.words), (len(other.operations), other.words)
                        self.assertLessEqual(a if objective == "classes" else a[::-1],
                                             b if objective == "classes" else b[::-1])

    def test_compact_shapes_and_all_selection_classes(self):
        self.assertEqual(len(self.p), 12)
        self.assertEqual(catalog.exhaustive(self.p), self.record["selection"])
        for program in loop.candidates().values():
            low, high, end, _ = loop.schedule(program)
            self.assertEqual(len(low), len(high))
            self.assertLessEqual(end-3, 31)
            self.assertEqual(len(low), 14)

    def test_incomplete_or_changed_receipt(self):
        for path, value in ((("inputs", "experiments/spi_profiles/loop.py"), "wrong"),
                            (("catalogue", "step", "words"), 115),
                            (("digital", "witnesses", "loop2_set", "stream", "status"), "UNKNOWN"),
                            (("digital", "witnesses", "loop28_wait", "safety", "mode"), "cover"),
                            (("digital", "backends", "gates", "loop17_wait"), 1)):
            data = deepcopy(self.record)
            target = data
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.assertRaises(ValueError):
                catalog.verify_catalogue(self.p, self.previous, self.production, record=data)

    def test_compiler_and_configured_plan(self):
        for reply in (-1, True, 256):
            with self.assertRaises(ValueError):
                select.configure(self.p["step"], reply)
        for reply in (0, 1, 0x96, 255):
            for p in self.p.values():
                image = select.configure(p, reply).image
                self.assertEqual(program_bytes(image), program_bytes(p.program.image))
                self.assertEqual(load_plan(image), load_plan(p.program.image, payloads={"TX0": reply}))

    def test_read_back_export_then_exchange(self):
        (ROOT / "build").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as d:
            out = Path(d) / "one"
            selection = select.choose_verified(out, reply=0x69, k=28, words=40, minimize="words")
            self.assertEqual(selection["name"], "loop28_wait")
            path = out / "firmware"
            image = assemble((path / "program.asm").read_text())
            self.assertEqual(program_bytes(image), (path / "program.bin").read_bytes())
            plan = json.loads((path / "load-plan.json").read_bytes())
            self.assertEqual(plan, load_plan(image))
            t = Trace()
            for edge in plan["steps"]:
                row = t.edge(edge["uio_in"], ui=edge["ui_in"], reset=not edge["rst_n"], enable=edge["ena"])
                seen = dict(zip(("uo_out", "uio_out", "uio_oe"), row))
                for k, v in edge["expected"].items():
                    self.assertEqual(seen[k], v)
            t.run([4]*5)
            widths = (15, 16, 16, 15)*4
            check_transfer(t.run(perturb(0xa5, widths, 28)), 0x69, widths)
            registers(t, 0xa5, 0x69)
            with self.assertRaises(ValueError):
                select.choose_verified(out, reply=0)
            decline = Path(d) / "unavailable"
            self.assertEqual(select.choose_verified(decline, reply=0, k=30)["status"],
                             "indistinguishable_requests")
            self.assertFalse(decline.exists())


if __name__ == "__main__":
    unittest.main()
