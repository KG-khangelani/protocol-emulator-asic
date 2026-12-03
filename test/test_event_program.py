# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.event_program import build, compile_program, unique


def example(name):
    return json.loads((ROOT / "experiments/event_program" / (name + ".json")).read_bytes())


class EventPrograms(unittest.TestCase):
    def test_cost_and_reference_images(self):
        for name, limit in [("detector", 28), ("feed_fixture", 15)]:
            with self.subTest(name=name):
                _, img, cost = compile_program(example(name))
                self.assertEqual(cost["max_accepted_edges_to_halt"], limit)
                self.assertEqual(cost["words"], len(img["words"]))
                self.assertEqual(cost["free_words"], 128 - len(img["words"]))

    def test_qualified_images_still_match(self):
        report = json.loads((ROOT / "evidence/E0070-event-program/report.json").read_bytes())
        for name, expected in report["programs"].items():
            with self.subTest(name=name):
                self.assertEqual(compile_program(example(name))[2], expected)
        self.assertEqual(set(report["programs"]), {"detector", "feed_fixture"})

    def test_pin_ownership_and_malformed_fields(self):
        for edit in [
            lambda s: s["inputs"].update(ready=4),
            lambda s: s["inputs"].update(other=1),
            lambda s: s["inputs"].update(ready=True),
            lambda s: s["body"]["await"].update(input="expose"),
            lambda s: s["body"]["await"].update(timeout=65536),
            lambda s: s["body"]["await"].update(typo=0),
            lambda s: s["body"]["await"]["match"]["pulses"][0].update(drive={"unknown": 1}),
            lambda s: s["body"]["await"]["match"]["pulses"][0].update(ticks=0),
        ]:
            s = example("detector")
            edit(s)
            with self.assertRaises(ValueError):
                compile_program(s)

    def test_capacity_and_longest_pulse(self):
        s = example("feed_fixture")
        p = {"drive": {"primary_mark": 1}, "ticks": 65537}
        s["body"] = {"pulses": [p] * 41 + [dict(p, ticks=1)] * 2}
        _, image, cost = compile_program(s)
        self.assertEqual(len(image["words"]), 128)
        self.assertEqual(cost["max_accepted_edges_to_halt"], 41 * 65538 + 5)
        s["body"]["pulses"].append(p)
        with self.assertRaisesRegex(ValueError, "128 words"):
            compile_program(s)

    def test_measured_role_switch_cost(self):
        from tools.assembler import load_plan
        for name, size, edges in [("detector", 56, 126), ("feed_fixture", 52, 118)]:
            with self.subTest(name=name):
                _, image, _ = compile_program(example(name))
                steps = load_plan(image)["steps"]
                self.assertEqual(len(steps), edges)
                for action in ("write_byte", "read_byte_after_edge"):
                    self.assertEqual(sum(s["action"] == action for s in steps), size)

    def test_loader_bundle_and_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "image"
            build(ROOT / "experiments/event_program/detector.json", out)
            plan = json.loads((out / "load-plan.json").read_bytes())
            data = bytes(r["uio_in"] for r in plan["steps"] if r["action"] == "write_byte")
            self.assertEqual(data, (out / "program.bin").read_bytes())
            with self.assertRaises(FileExistsError):
                build(ROOT / "experiments/event_program/feed_fixture.json", out)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            json.loads('{"pin": 1, "pin": 2}', object_pairs_hook=unique)
