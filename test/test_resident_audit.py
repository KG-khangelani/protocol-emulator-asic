# SPDX-License-Identifier: Apache-2.0
"""Replay the offline checks and perturb individual observations in memory."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.eight_pins import forks
from experiments.four_capture import period
from experiments.four_op import price
from experiments.routed_pareto.route_records import unpack
from tools import verify_resident_research as review


class ResidentAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paths = review.folders()
        cls.production = review.verify()

    def record(self, n):
        return json.loads((self.paths[n] / "result.json").read_bytes())

    def test_all_records_and_checksums(self):
        entries = [*review.JOBS, *review.ROUTES, *review.PUBLIC]
        self.assertEqual(set(entries), set(range(91, 122)) | {123, 124, 125, 128, 131})
        self.assertEqual(set(review.GATE_REPLAYS), {119})
        self.assertEqual(len(set(entries)), len(entries))
        self.assertEqual(review.manifest(self.paths), review.MANIFEST.read_bytes())
        with patch("builtins.print"):
            review.audit()

    def test_execution_tiers_and_counts(self):
        for n, (_, _, count, _) in review.JOBS.items():
            data = self.record(n)
            self.assertEqual(review.gate_edges(n, data), count)
            if n == 91:
                data["hardware"]["public_replay"]["spi"]["backends"].remove("gates")
            elif n in review.LONG:
                data["digital"]["backends"]["gates-short"]["engine_edges"] -= 1
            else:
                data.get("digital", data)["backends"]["gates"] = 0
            with self.subTest(n=n), self.assertRaises(ValueError):
                review.gate_edges(n, data)
        for n in review.LONG:
            data = self.record(n)
            data["digital"]["backends"]["verilated-long"]["engine_edges"] -= 1
            with self.subTest(n=n), self.assertRaises(ValueError):
                review.gate_edges(n, data)

    def test_failure_controls_do_not_count_as_passes(self):
        for n in review.LONG:
            report = self.record(n)
            report["digital"]["proofs"]["mutant"]["status"] = "PASS"
            with patch.object(review, "json") as reader, self.subTest(n=n):
                reader.loads.return_value = report
                with self.assertRaisesRegex(ValueError, "formal verdict"):
                    review.digital(n, self.paths[n] / "result.json", self.production)

    def test_split_control_and_actual_repair(self):
        data = unpack(self.paths[98] / "split5-mask.json.gz")
        logs = data["projection_logs"]
        price.check_projection_logs(logs)
        for k, v in (("valid", 0), ("next_b", 0), ("word", 0x80000000), ("keep", 1)):
            altered = deepcopy(logs)
            altered["witness"][k] = v
            with self.assertRaises(ValueError):
                price.check_projection_logs(altered)
        logs["positive"].pop()
        with self.assertRaises(ValueError):
            price.check_projection_logs(logs)
        for n in (98, 108):
            for archive in self.paths[n].glob("*.json.gz"):
                d = unpack(archive)
                if d["buffers"]:
                    d["buffers"][-1] += " spurious_pin"
                    with self.subTest(archive=archive), self.assertRaisesRegex(ValueError, "buffer"):
                        price.check_stage(d["native"], d["steps"], d["buffers"], d["plan"])

    def test_exact_period_and_full_collision_bitmaps(self):
        original = json.loads(period.RECORD.read_bytes())
        period.audit(original, self.production)
        self.assertEqual(original["cycles"]["representatives"], 239696)
        self.assertEqual(original["cycles"]["rejoins"], 32)
        for i in range(len(original["cycles"]["lines"])):
            bad = deepcopy(original)
            bad["cycles"]["lines"].pop(i)
            with self.subTest(i=i), self.assertRaises(ValueError):
                period.audit(bad, self.production)

    def test_fork_verdict_requires_every_suffix_and_collision(self):
        original = json.loads(forks.RECORD.read_bytes())
        forks.audit(original, self.production)
        self.assertEqual(original["onsets"]["rising_edges"], 910416276)
        self.assertEqual(original["onsets"]["forks"], 151058160)
        self.assertEqual(original["onsets"]["rejoins"], 95123)
        for job in ("onsets", "collision"):
            for field in ("forks", "rising_edges", "rejoins", "lines", "stimulus_sha256"):
                bad = deepcopy(original)
                if field == "lines":
                    bad[job][field].pop(-3)
                else:
                    bad[job][field] = 0
                with self.subTest(job=job, field=field), self.assertRaises(ValueError):
                    forks.audit(bad, self.production)


if __name__ == "__main__":
    unittest.main()
