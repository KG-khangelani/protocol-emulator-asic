# SPDX-License-Identifier: Apache-2.0
"""E0119. A rerun must use exactly the physically selected route and its workload identity."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.dense_gates import public, run
from experiments.dense_store import hdl, rtl


class GateBinding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((run.EVIDENCE / "result.json").read_bytes())
        cls.records = run.records()

    def test_both_selected_netlists_and_all_rows(self):
        record = run.replay_audit()
        self.assertEqual(record["edges_per_backend"], 2571889)
        for kind, expected in (("full", 1085350), ("seven", 1486539)):
            row = record["gates"][kind]
            self.assertEqual(row["build"]["netlist"], hdl.netlist_id(kind))
            self.assertEqual(row["build"]["sources"], rtl.identities(kind))
            self.assertEqual(set(row["backends"]), {"icarus", "verilator", "gates"})
            for counts in row["backends"].values():
                self.assertEqual(sum(counts.values()), expected)
                self.assertEqual(counts["byte"], 880129)
                self.assertEqual(counts.get("center", 0), 418625 if kind == "seven" else 0)
            for name, (case, _) in run.programs(kind, self.records).items():
                self.assertEqual(row["vectors_sha256"][name], case["trace"]["vectors_sha256"])

    def test_mixed_sources_and_rejected_route_fail(self):
        for kind in run.EDGES:
            accepted = self.report["routes"][self.report["selected"][kind]]
            wrong = deepcopy(accepted)
            wrong["sources"]["project.v"] = "0"*64
            for item in (wrong, self.report["routes"][kind+"-plain"]):
                with self.assertRaisesRegex(ValueError, "unmatched or rejected"):
                    public.qualify(item, rtl.identities(kind), run.programs(kind, self.records), run.EDGES[kind])

    def test_missing_program_and_partial_inputs(self):
        row = self.report["routes"][self.report["selected"]["seven"]]
        cases = run.programs("seven", self.records)
        del cases["center"]
        with self.assertRaisesRegex(ValueError, "unexpected gate coverage"):
            public.qualify(row, rtl.identities("seven"), cases, run.EDGES["seven"])
        with self.assertRaisesRegex(ValueError, "partial"):
            run.experiment(pdk=Path("missing"))
        with self.assertRaisesRegex(ValueError, "unknown"):
            run.programs("choice", self.records)


if __name__ == "__main__":
    unittest.main()
