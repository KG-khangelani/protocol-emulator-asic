# SPDX-License-Identifier: Apache-2.0
"""Test the three vector digests and the single selected B1 layout independently."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.dense_gates import public
from experiments.rows_gates import run
from experiments.timed_rows import rtl


class RowsReplay(unittest.TestCase):
    def test_entire_campaign(self):
        item = run.replay_audit()
        control = json.loads((run.EVIDENCE / "result.json").read_bytes())
        self.assertEqual(item["selected"], "b1-plain")
        self.assertEqual(item["build"]["netlist"], control["routes"]["b1-plain"]["files"]["nl_v"])
        self.assertEqual(item["build"]["sources"], rtl.identities())
        for key, mod in (("rows", run.core), ("standalone", run.standalone), ("bridge", run.bridge)):
            r, sha = public.material(mod)
            self.assertEqual(item["workloads_sha256"][key], sha)
            self.assertEqual(item["vectors_sha256"][key], r["model"]["trace"]["vectors_sha256"])
        self.assertEqual(item["edges_per_backend"], 2462464)
        counts = dict(rows=114313, standalone=569090, bridge=1779061)
        self.assertEqual(item["backends"], {n: counts for n in ("gates", "icarus", "verilator")})

    def test_partial_and_cross_design_inputs(self):
        with self.assertRaisesRegex(ValueError, "partial B1"):
            run.experiment(out=Path("bogus"), pdk=Path("none"))
        control = json.loads((run.EVIDENCE / "result.json").read_bytes())
        bad = rtl.identities()
        bad["project.v"] = "0"*64
        with self.assertRaisesRegex(ValueError, "unmatched or rejected"):
            public.qualify(control["routes"]["b1-plain"], bad, {}, 0)


if __name__ == "__main__":
    unittest.main()
