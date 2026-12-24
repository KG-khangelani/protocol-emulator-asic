# SPDX-License-Identifier: Apache-2.0
"""Challenge B1 state coverage, timing and physical accounting without Docker."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.dense_route import physical, price as dense, proof
from experiments.rows_route import feedback, measure, price, route
from experiments.routed_pareto.audit_routes import CORNERS, load, sha
from tools.assembler import json_bytes
from tools.production_sram import verify


class RowDesign(unittest.TestCase):
    def test_generated_design_is_the_existing_loader_with_b1_engine(self):
        original = verify()
        b1 = route.sources("b1")
        a2 = route.dense.rtl.sources("seven")
        self.assertEqual(set(b1), set(a2))
        self.assertEqual({k for k in b1 if b1[k] != a2[k]}, {"project.v", "m1_engine.v"})
        self.assertEqual(sha(b1["m1_engine.v"]), route.ENGINE)
        self.assertEqual(sha(b1["project.v"]), route.TOP)
        self.assertEqual(b1["project.v"].count(b"8'hb1"), 2)
        self.assertNotIn(b"8'ha2", b1["project.v"])
        self.assertEqual(route.plan("b1", "plain"), (None, None, 0))
        self.assertEqual(verify(), original)
        with self.assertRaises(ValueError):
            route.plan("seven", "plain")
        with self.assertRaises(ValueError):
            route.plan("b1", "unlisted")
        with self.assertRaises(ValueError):
            route.design(ROOT / "src")

    def test_shared_bits_and_b1_inventory(self):
        relation = route.inventory("b1")
        a2 = set(proof.inventory("seven")["paired"])
        b1 = set(relation["paired"])
        self.assertEqual(len(b1), 157)
        self.assertEqual(b1-a2, {f"engine.scratch[{i}]" for i in range(8)})
        fields = {"pc": 8, "state": 2, "wait_left": 16, "gpio_value": 8, "gpio_oe": 8, "scratch": 8}
        engine = {f"engine.{k}[{i}]" for k, count in fields.items() for i in range(count)}
        self.assertEqual(len(engine), 50)
        self.assertEqual(b1-engine, {k for k in a2 if not k.startswith("engine.") or
                                     k.startswith("engine.sampled_inputs[")})
        self.assertEqual(relation["rtl_only"], [])
        self.assertIn("reset_zero", proof.sat.obligations(relation))
        gold = {i: {n} for i, n in enumerate(relation["paired"])}
        gate = {i+200: {n} for i, n in enumerate(reversed(relation["paired"]))}
        watches, actual = proof.match("b1", gold, gate, variant=route)
        self.assertEqual(actual, relation)
        self.assertEqual(watches["gate"], list(range(356, 199, -1)))
        with self.assertRaises(ValueError):
            proof.match("b1", gold, {**gate, 0: {"extra"}}, variant=route)
        gold.pop(relation["paired"].index("engine.scratch[0]"))
        with self.assertRaises(ValueError):
            proof.match("b1", gold, gate, variant=route)


class RowEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.production = verify()
        cls.inputs, cls.control = price.baseline(cls.production)
        cls.records = {p.name[:-8]: price.unpack(p) for p in price.E126.glob("*.json.gz")}
        cls.result = load(price.E126 / "result.json")
        cls.label = cls.result["selected"]["b1"]
        cls.data = cls.records[cls.label]
        cls.rows = cls.result["routes"]
        cls.row = cls.rows[cls.label]

    def test_reconstruct_and_compare(self):
        result = price.replay_audit(price.E126)
        self.assertEqual(json_bytes(result), (price.E126 / "result.json").read_bytes())
        self.assertEqual(result["status"], "PASS_ROWS_ROUTE")
        self.assertEqual(result["inputs"], self.inputs)
        self.assertEqual(result["selected"], {"b1": self.label})
        self.assertEqual(self.row["sources"], route.identities("b1"))
        self.assertEqual(self.row["quality"]["status"], "PASS_MEASURED_CHECKS")
        self.assertEqual(set(self.row["standalone_sta"]["electrical"]), set(CORNERS))
        self.assertEqual(self.row["ff"], 157)
        self.assertEqual((self.row["lvs_pins"], self.row["klayout_rules"]), (45, 327))
        self.assertEqual(self.row["unannotated_before_filter"], self.row["open_clock_loads"])
        self.assertEqual(self.row["files"]["sdc"], self.control["files"]["sdc"])
        comparison = result["comparison"]["b1"]
        self.assertEqual(comparison["reference"], self.control["label"])
        self.assertEqual(comparison["netlist"], self.control["files"]["nl_v"])
        self.assertEqual([comparison["change"][k] for k in ("ff", "macro_um2", "die_um2")], [-62, 0, 0])
        self.assertAlmostEqual(sum(result["accounting"]["change"].values()),
                               comparison["change"]["cells_um2"], delta=.1)

    def test_cover_all_trials_and_check_proofs(self):
        for label, row in self.rows.items():
            verdict = "logic" if label == self.label else "diagnostic"
            logic = row[verdict]
            self.assertGreater(logic["proven"], 0)
            self.assertGreater(logic["mutant_unproven"], 0)
            direct = logic["direct"]
            self.assertTrue(direct["mutant_differences"])
            self.assertEqual(direct["status"], "PASS_RESET_LOCKSTEP")
            self.assertEqual(direct["state_bits"], {"gate": 157, "gold": 157})
            self.assertEqual((direct["public_outputs"], direct["sram_inputs"]), (24, 154))
            self.assertTrue(logic["influence"]["write_independent"])
            with self.assertRaises(ValueError):
                price.campaign({k: v for k, v in self.records.items() if k != label}, self.production)
        with self.assertRaises(ValueError):
            price.campaign({**self.records, "b1-extra": self.data}, self.production)

    def test_no_substitution_of_a2_or_fabricated_witness(self):
        for name in ("rtl", "netlist", "state", "counterexample", "proof", "control", "read"):
            bad = deepcopy(self.data)
            receipt = bad["proof"]
            if name == "rtl":
                bad["sources"] = self.control["sources"]
            elif name == "netlist":
                bad["files"]["nl_v"] = self.control["files"]["nl_v"]
            elif name == "state":
                receipt["lockstep"]["relation"]["paired"].remove("engine.scratch[3]")
            elif name == "counterexample":
                receipt["lockstep"]["jobs"]["control"]["transcript"] = []
            elif name == "read":
                receipt["influence"]["jobs"]["read"]["transcript"] = []
            else:
                receipt["solver"]["mutant" if name == "control" else "routed"] = ""
            with self.subTest(field=name), self.assertRaises(ValueError):
                proof.assess(bad, self.production, variant=route)

    def test_timing_layout_and_rail_damage(self):
        for name in ("liberty", "slack", "gds", "net", "lvs", "power", "layout", "load"):
            bad = deepcopy(self.data)
            if name == "liberty":
                bad["timing"]["reports"][CORNERS[1]]["script"] = "0"*64
            elif name == "slack":
                bad["timing"]["reports"][CORNERS[0]]["report"] = ""
            elif name == "gds":
                bad["checks"]["gds"] = "a"*64
            elif name == "net":
                bad["interconnect"]["collapsed"] = "a"*64
            elif name == "lvs":
                bad["checks"]["netgen"]["badelements"] = ["unmatched"]
            elif name == "power":
                bad["power"]["project-checksrampower"] = []
            elif name == "layout":
                bad["resolved"]["RT_MAX_LAYER"] = "Metal5"
            else:
                bad["loads"] = []
            with self.subTest(field=name), self.assertRaises(ValueError):
                row = physical.assess(bad, variant=route)
                price.timing.assess(bad, row, require_men_pin=False)

    def test_router_stages_and_warnings(self):
        log = self.data["router"]
        self.assertEqual(self.row["router"]["warnings"], [s for s in log if s.startswith("[WARNING ")])
        self.assertTrue(all(counts[-1] == 0 for counts in self.row["router"]["violations"]))
        end = max(i for i, line in enumerate(log) if line.startswith("[INFO DRT-0199]"))
        for damage in (log[:end], log+["[ERROR DRT] stopped"],
                       [*log[:end], "[INFO DRT-0199]   Number of violations = 1."]):
            with self.assertRaises(ValueError):
                measure.iterations(damage, self.row)

    def test_fetch_address_feedback_is_observable_and_falsifiable(self):
        witness = feedback.assess(self.data, self.row)
        self.assertEqual(witness, self.row["feedback"])
        self.assertEqual(witness["address_xor"], 0xff)
        self.assertEqual(witness["disabled_xor"], witness["same_program_xor"])
        self.assertEqual(witness["same_program_xor"], 0)
        self.assertEqual(witness["enabled_edges"], [33, 1])
        self.assertEqual(witness["matching_state_bits"], 157)
        self.assertEqual(len(witness["setup_ns_by_address_bit"]), 8)
        self.assertGreater(min(witness["setup_ns_by_address_bit"].values()), 0)
        for test in ("state", "flop", "models", "netlist", "control", "direction", "endpoint", "address"):
            bad = deepcopy(self.data)
            w = bad["feedback"]
            if test == "state":
                w["q"][w["instances"][0]] = "irrelevant"
            elif test == "flop":
                w["instances"].pop()
            elif test in ("models", "netlist"):
                w[test] = "1"*64
            elif test == "control":
                del w["transcript"][-2:]
            elif test == "direction":
                w["paths"][0][0] = w["paths"][0][0].replace(" ^ ", " v ")
            elif test == "endpoint":
                w["paths"].pop()
            else:
                w["transcript"][0] = w["transcript"][0].replace("01/fe", "01/01")
            with self.subTest(field=test), self.assertRaises(ValueError):
                feedback.assess(bad, self.row)

    def test_unexplained_area_or_changed_reference(self):
        area = measure.area
        for name in ("cell", "mapping", "synthesis", "a2", "count"):
            bad = deepcopy(self.records)
            first = bad["b1-plain"]
            if name == "cell":
                first["reference"]["tables"][area.LEF][area.FF] += 1
            elif name == "mapping":
                first["synthesis"]["stats"]["design"]["area"] += 1
            elif name == "synthesis":
                first["synthesis"]["stats"]["creator"] = "changed"
            elif name == "a2":
                first["reference"]["nl"] = self.row["files"]["nl_v"]
            else:
                entries = first["checks"]["netgen"]["devices"][0]
                part, = [x for x in entries if x[0] == area.FF]
                part[1] += 1
            with self.subTest(field=name), self.assertRaises(ValueError):
                measure.analyze(self.control, self.rows, bad, self.label)
        with self.assertRaises(ValueError):
            dense.compare(self.control, {**self.row, "macro_um2": 0})


if __name__ == "__main__":
    unittest.main()
