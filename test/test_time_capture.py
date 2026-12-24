# SPDX-License-Identifier: Apache-2.0
"""Public-only, independent adapter tests for the G38 and G39 banks."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.traces import Trace
from tools import time_capture as cli
from tools.assembler import assemble, json_bytes, load_plan, program_bytes

DEADLINE = 50_000_008
MASKS = {"phase63": 0, "medium": 12, "slow": 252}


def observed(pc, count, mask):
    if pc is None:
        return dict(status="running", oe=mask)
    return dict(status=160+(pc % 32), gpio=4*count, pc=pc, oe=mask)


def sample(phase, medium, slow):
    return dict(elapsed=DEADLINE, phase63=observed(phase, 0, 0),
                medium=observed(*medium, 12), slow=observed(*slow, 252))


class AdapterTests(unittest.TestCase):
    def test_examples_without_predictor(self):
        for t, document in ((0, sample(2, (None, None), (23, 0))),
                            (49_999_999, sample(100, (21, 3), (127, 63))),
                            (None, sample(None, (None, None), (7, 63)))):
            self.assertEqual(cli.read_sample(document), dict(event=t is not None, raw_tick=t))
            document["elapsed"] += 17
            self.assertEqual(cli.read_sample(document)["raw_tick"], t)

    def test_read_is_strict_even_when_normalized_codes_would_work(self):
        doc = sample(2, (None, None), (23, 0))
        for field, value in (("elapsed", DEADLINE-1), ("elapsed", True), ("elapsed", 50_000_008.0),
                             ("medium", None), ("extra", 1), ("raw_tick", 0)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                cli.read_sample(dict(doc, **{field: value}))
        for lane, field, value in (("medium", "status", 0x60), ("medium", "pc", 3),
                                   ("medium", "gpio", 0), ("phase63", "oe", False),
                                   ("phase63", "status", 0xe2), ("phase63", "status", 0xa1),
                                   ("phase63", "status", 0x82), ("phase63", "pc", 130),
                                   ("slow", "pc", 23.0), ("slow", "gpio", False), ("slow", "gpio", 1),
                                   ("slow", "gpio", 256), ("slow", "oe", 0), ("slow", "when_halted", 2)):
            with self.subTest(lane=lane, field=field, value=value), self.assertRaises(ValueError):
                cli.read_sample(dict(doc, **{lane: dict(doc[lane], **{field: value})}))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            json.loads('{"oe":0,"oe":12}', object_pairs_hook=cli._object)

    def test_wrong_combinations_and_known_silent_errors(self):
        for doc in (sample(None, (None, None), (23, 0)), sample(2, (None, None), (7, 63)),
                    sample(112, (11, 0), (23, 0)), sample(1, (None, None), (23, 0))):
            with self.assertRaises(ValueError):
                cli.read_sample(doc)
        # Keep a plausible but wrong reading as a limitation. One phase tick
        # of skew is not detectable from a consistent final status tuple.
        self.assertEqual(cli.read_sample(sample(38, (11, 0), (23, 0)))["raw_tick"], 18)


class BankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / "build").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT / "build")
        cls.addClassCleanup(temp.cleanup)
        cls.folder = cli.export(Path(temp.name) / "bank")
        cls.bank = cli.validate(cls.folder)
        cls.steps = json.loads((cls.folder / "parallel-load.json").read_bytes())

    def test_every_byte_and_parallel_reset(self):
        self.assertEqual(len(self.steps), 1066)
        for name, lane in self.bank["lanes"].items():
            source = (self.folder / name / "program.asm").read_text(encoding="ascii")
            image = assemble(source)
            binary = (self.folder / name / "program.bin").read_bytes()
            self.assertEqual((program_bytes(image), sha256(binary).hexdigest()), (binary, lane["binary_sha256"]))
            plan = load_plan(image)["steps"]
            pad = 8 if name == "phase63" else 0
            self.assertEqual([s[name] for s in self.steps], [plan[0]]*pad+plan)
        self.assertEqual(sum(row["words"] for row in self.bank["lanes"].values()), 383)

    def test_three_real_loaders_drive_stable_halting_codes(self):
        # Read the exported parallel plan. Once every copy has halted its
        # registers stay fixed until restart. The decoder still needs elapsed.
        for onset, duration in ((0, 2), (17, 1), (3705, 4), (14827, 4)):
            readings = dict(elapsed=DEADLINE)
            for lane, mask in MASKS.items():
                chip = Trace()
                for s in self.steps:
                    item = s[lane]
                    row = chip.edge(item["uio_in"], ui=item["ui_in"], reset=not item["rst_n"],
                                    enable=item["ena"])
                    self.assertFalse(row.oe and item["host_drives_uio"])
                    actual = dict(zip(("uo_out", "uio_out", "uio_oe"), row))
                    self.assertEqual({k: actual[k] for k in item["expected"]}, item["expected"])
                for t in range(-7, onset+duration+10):
                    pins = row.value | int(t == -1) | 2*int(onset <= t < onset+duration)
                    row = chip.edge(pins)
                self.assertEqual((row.status >> 5, row.oe), (5, mask))
                pc = chip.edge(row.value, ui=0x66).status
                readings[lane] = dict(status=row.status, gpio=row.value, oe=row.oe, pc=pc)
            self.assertEqual(cli.read_sample(readings)["raw_tick"], onset)

    def test_bound_examples_and_fail_closed_on_tamper(self):
        names = {p.stem: cli.read_sample(json.loads(p.read_bytes()))["raw_tick"]
                 for p in (self.folder / "examples").glob("*.json")}
        self.assertEqual(names, {"first-gap": 0, "absent": None, "last": 49_999_999,
                                 "medium-gap": 49_999_681, "slow-gap": 49_218_753,
                                 "slow-miss-eight": 24_999_996, "slow-hit-nine": 24_999_996})
        with self.assertRaises(ValueError):
            cli.export(self.folder)
        for name in ("bank.json", "slow/program.bin", "parallel-load.json", "examples/absent.json"):
            file = self.folder / name
            original = file.read_bytes()
            try:
                file.write_bytes(original[:-1])
                with self.assertRaises(ValueError):
                    cli.validate(self.folder)
            finally:
                file.write_bytes(original)

    def test_drop_one_backend_or_measurement(self):
        raw = json.loads(cli.run.EVIDENCE.read_bytes())
        for field, name in (("gates-short", "clocks"), ("icarus-short", "engine_edges"),
                            ("verilated-long", "clocks"), ("verilated-short", "observations")):
            receipt = deepcopy(raw)
            receipt["digital"]["backends"][field][name] = 0
            with self.assertRaises(ValueError):
                cli.examples(receipt)
        raw["digital"]["backends"]["verilated-long"]["observations"]["last"]["codes"]["phase63"][0] += 2
        with self.assertRaises(ValueError):
            cli.examples(raw)
        raw["production"] = {}
        with patch.object(cli.run, "EVIDENCE") as path:
            path.read_bytes.return_value = json_bytes(raw)
            with self.assertRaises(ValueError):
                cli.prepare()

    def test_virgin_export_rejects_incomplete_or_self_consistent_zero_run(self):
        raw = json.loads(cli.run.EVIDENCE.read_bytes())
        jobs = raw["digital"]
        long = jobs["backends"]["verilated-long"]
        jobs["proofs"] = jobs["graph"] = {}
        raw["certificate"]["durations"] = []
        with patch.object(cli.run, "EVIDENCE") as path:
            path.read_bytes.return_value = json_bytes(raw)
            with self.assertRaisesRegex(ValueError, "qualification"):
                cli.prepare()
        long["observations"]["last"]["halt_edges"] = {}
        with self.assertRaisesRegex(ValueError, "unexpected observation"):
            cli.examples(raw)
        long["clocks"] = long["engine_edges"] = raw["model"]["long"]["clocks"] = 0
        with self.assertRaisesRegex(ValueError, "incomplete long"):
            cli.examples(raw)


class FourAndFive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / "build").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT / "build")
        cls.addClassCleanup(temp.cleanup)
        cls.folders = {n: cli.export(Path(temp.name) / str(n), n) for n in (4, 5)}

    def test_earliest_read_and_expected_outputs(self):
        for n, folder in self.folders.items():
            bank = cli.validate(folder)
            self.assertEqual((len(bank["lanes"]), bank["clock_edges_to_load"]), (n, 1058))
            self.assertEqual(sum(p["words"] for p in bank["lanes"].values()), 492 if n == 4 else 505)
            self.assertEqual(sum(p["oe"].bit_count() for p in bank["lanes"].values()), 2 if n == 4 else 0)
            seen = {}
            for file in (folder / "examples").glob("*.json"):
                doc = json.loads(file.read_bytes())
                self.assertEqual(doc["elapsed"], 50_000_006)
                seen[file.stem] = cli.read_sample(doc, n)["raw_tick"]
                self.assertEqual(cli.read_sample(dict(doc, elapsed=DEADLINE), n)["raw_tick"], seen[file.stem])
                with self.assertRaises(ValueError):
                    cli.read_sample(dict(doc, elapsed=50_000_005), n)
                with self.assertRaises(ValueError):
                    cli.read_sample(doc, 9-n)
            self.assertEqual(seen, dict(last=49999999, absent=None, four=119695, five=119695,
                                        **{"last-gap": 49974331}))

    def test_parallel_plans_and_full_pc(self):
        for n, folder in self.folders.items():
            steps = json.loads((folder / "parallel-load.json").read_bytes())
            self.assertEqual(len(steps), 1058)
            sample = dict(elapsed=DEADLINE)
            for name in steps[0]:
                source = (folder / name / "program.asm").read_text(encoding="ascii")
                plan = load_plan(assemble(source))["steps"]
                self.assertEqual([s[name] for s in steps], [plan[0]]*(1058-len(plan))+plan)
                model = Trace()
                for step in steps:
                    s = step[name]
                    row = model.edge(s["uio_in"], ui=s["ui_in"], reset=not s["rst_n"], enable=s["ena"])
                    actual = dict(zip(("uo_out", "uio_out", "uio_oe"), row))
                    self.assertEqual({k: actual[k] for k in s["expected"]}, s["expected"])
                    self.assertFalse(row.oe and s["host_drives_uio"])
                for t in range(-7, 1100):
                    row = model.edge(row.value | int(t == -1) | 2*int(t == 1086))
                self.assertEqual(row.status >> 5, 5)
                sample[name] = dict(status=row.status, gpio=row.value, oe=row.oe,
                                    pc=model.edge(row.value, ui=0x66).status)
            self.assertEqual(cli.read_sample(sample, n)["raw_tick"], 1086)
            sample["phase62"]["status"] ^= 1
            with self.assertRaisesRegex(ValueError, "matching full PC"):
                cli.read_sample(sample, n)

    def test_misses_count_corruption_and_skew(self):
        doc = json.loads((self.folders[4] / "examples/four.json").read_bytes())
        self.assertEqual(doc["medium"], observed(None, None, 12))
        with self.assertRaises(ValueError):
            cli.read_sample(dict(doc, medium=dict(doc["medium"], gpio=4)), 4)
        start = {f"phase{x}": observed(2, 0, 0) for x in (63, 62, 61)}
        wrong = dict(start, elapsed=DEADLINE, medium=observed(12, 1, 12))
        self.assertEqual(cli.read_sample(wrong, 4)["raw_tick"], 37646028)
        shifted = {f"phase{x}": observed(2*(1+17 % x), 0, 0) for x in (63, 62, 61, 59, 5)}
        shifted.update(elapsed=DEADLINE, phase63=observed(38, 0, 0))
        self.assertEqual(cli.read_sample(shifted, 5)["raw_tick"], 12272607)
        shifted.pop("phase5")
        shifted.pop("phase59")
        self.assertEqual(cli.read_sample(dict(shifted, medium=observed(12, 0, 12)), 4)["raw_tick"], 25377237)

    def test_reject_tamper_and_incomplete_records(self):
        raw = json.loads(cli.cyclic_run.EVIDENCE.read_bytes())
        raw["digital"]["backends"]["verilated-long"]["observations"]["last"]["deadline_5"] = 0
        for n, folder in self.folders.items():
            with self.assertRaisesRegex(ValueError, "banks disagree"):
                cli.examples(raw, n)
            with patch.object(cli.cyclic_run, "EVIDENCE") as path:
                path.read_bytes.return_value = json_bytes(raw)
                with self.assertRaisesRegex(ValueError, "qualification"):
                    cli.prepare(n)
            file = folder / "phase62/program.bin"
            original = file.read_bytes()
            try:
                file.write_bytes(bytes([original[0] ^ 1])+original[1:])
                with self.assertRaisesRegex(ValueError, "phase62"):
                    cli.validate(folder)
            finally:
                file.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
