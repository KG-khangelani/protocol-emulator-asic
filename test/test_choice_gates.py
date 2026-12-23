# SPDX-License-Identifier: Apache-2.0
"""The original timed-choice vectors must reach the accepted A3 gate-level design."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.choice_gates import run
from experiments.dense_gates import public
from experiments.timed_choice import rtl


class ChoiceReplay(unittest.TestCase):
    def test_exact_campaign_and_gate(self):
        item = run.replay_audit()
        control = json.loads((run.EVIDENCE / "result.json").read_bytes())
        workload, sha = public.material(run.choice)
        self.assertEqual(item["workload_sha256"], sha)
        self.assertEqual(item["selected"], "a3-relief")
        self.assertEqual(item["build"]["netlist"], control["routes"]["a3-relief"]["files"]["nl_v"])
        self.assertEqual(item["build"]["sources"], rtl.identities())
        self.assertEqual(item["vectors_sha256"], dict(choice=workload["model"]["trace"]["vectors_sha256"]))
        self.assertEqual(item["edges_per_backend"], 1485002)
        self.assertEqual(item["backends"], {n: dict(choice=1485002) for n in ("gates", "icarus", "verilator")})

    def test_incomplete_and_failed_inputs(self):
        with self.assertRaisesRegex(ValueError, "partial A3"):
            run.experiment(netlist=Path("not-a-route"))
        control = json.loads((run.EVIDENCE / "result.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "rejected route"):
            public.qualify(control["routes"]["a3-plain"], rtl.identities(), {}, 0)


if __name__ == "__main__":
    unittest.main()
