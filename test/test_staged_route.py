# SPDX-License-Identifier: Apache-2.0
"""Try breaking the matched B1/B2 comparison without Docker."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.dense_route import physical, proof
from experiments.routed_pareto.audit_routes import CORNERS, load, sha
from experiments.staged_route import paths, price, route, transfer
from tools.assembler import json_bytes
from tools.production_sram import verify


class StagedDesign(unittest.TestCase):
    def test_protected_inputs_and_restricted_changes(self):
        original = verify()
        b1, b2 = route.b1.sources("b1"), route.sources("b2")
        self.assertEqual(set(b1), set(b2))
        self.assertEqual({k for k in b1 if b1[k] != b2[k]}, {"project.v", "m1_engine.v", "m1_data_store.v"})
        self.assertEqual({k: sha(v) for k, v in b2.items()}, route.identities("b2"))
        self.assertEqual(b2["project.v"].count(b"8'hb2"), 2)
        self.assertNotIn(b"8'hb1", b2["project.v"])
        self.assertEqual(route.plan("b2", "plain"), (None, None, 0))
        with self.assertRaises(ValueError):
            route.plan("b1", "plain")
        with self.assertRaises(ValueError):
            route.plan("b2", "unknown")
        with self.assertRaises(ValueError):
            route.design(ROOT / "src")
        self.assertEqual(original, verify())

    def test_matching_and_aliases(self):
        b1 = set(route.b1.inventory("b1")["paired"])
        relation = route.inventory("b2")
        b2 = set(relation["paired"])
        self.assertEqual(len(b2), 157)
        self.assertEqual(b1-b2, {f"engine.scratch[{i}]" for i in range(8)})
        self.assertEqual(b2-b1, {f"data_store.stage_byte[{i}]" for i in range(8)})
        for word in ("tx_payload", "tx_payload_alt"):
            self.assertLess({f"data_store.{word}[{i}]" for i in range(8)}, b1 & b2)
        self.assertEqual(relation["rtl_only"], [])
        gold = {i: {n} for i, n in enumerate(sorted(b2))}
        gate = {i+200: {n} for i, n in enumerate(sorted(b2, reverse=True))}
        watches, actual = proof.match("b2", gold, gate, variant=route)
        self.assertEqual(actual, relation)
        self.assertEqual(watches["gate"], list(range(356, 199, -1)))
        with self.assertRaises(ValueError):
            proof.match("b2", gold, {**gate, 0: {"extra"}}, variant=route)
        gold.pop(relation["paired"].index("data_store.stage_byte[0]"))
        with self.assertRaises(ValueError):
            proof.match("b2", gold, gate, variant=route)


# G59 is open. These checks start running when its record is filed.
@unittest.skipUnless((price.E133 / "result.json").is_file(), "G59 has no accepted layout yet")
class StagedEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.production = verify()
        cls.inputs, cls.old, cls.control = price.baseline(cls.production)
        cls.records = {p.name[:-8]: price.unpack(p) for p in price.E133.glob("*.json.gz")}
        cls.result = load(price.E133 / "result.json")
        cls.label = cls.result["selected"]["b2"]
        cls.data = cls.records[cls.label]
        cls.ref = cls.records["b2-plain"]["control"]
        cls.rows = cls.result["routes"]
        cls.row = cls.rows[cls.label]

    def test_reconstruct_and_compare(self):
        result = price.replay_audit(price.E133)
        self.assertEqual(json_bytes(result), (price.E133 / "result.json").read_bytes())
        self.assertEqual(result["status"], "PASS_STAGED_ROUTE")
        self.assertEqual(result["inputs"], self.inputs)
        self.assertEqual(self.row["sources"], route.identities("b2"))
        self.assertEqual(self.row["quality"]["status"], "PASS_MEASURED_CHECKS")
        self.assertEqual(set(self.row["standalone_sta"]["electrical"]), set(CORNERS))
        self.assertEqual((self.row["lvs_pins"], self.row["klayout_rules"]), (45, 327))
        self.assertEqual(self.row["unannotated_before_filter"], self.row["open_clock_loads"])
        self.assertEqual(self.row["files"]["sdc"], self.old["files"]["sdc"])
        delta = result["comparison"]["b2"]
        self.assertEqual(delta["reference"], self.old["label"])
        self.assertEqual(delta["netlist"], self.old["files"]["nl_v"])
        self.assertEqual([delta["change"][k] for k in ("ff", "macro_um2", "die_um2")], [0, 0, 0])
        self.assertEqual(result["accounting"]["change"]["registers_um2"], 0)
        self.assertAlmostEqual(sum(result["accounting"]["change"].values()), delta["change"]["cells_um2"], delta=.1)

    def test_every_attempt_has_two_proofs_and_controls(self):
        for label, row in self.rows.items():
            logic = row["logic" if label == self.label else "diagnostic"]
            self.assertGreater(logic["proven"], 0)
            self.assertGreater(logic["mutant_unproven"], 0)
            direct = logic["direct"]
            self.assertTrue(direct["mutant_differences"])
            self.assertEqual(direct["status"], "PASS_RESET_LOCKSTEP")
            self.assertEqual(direct["state_bits"], {"gate": 157, "gold": 157})
            self.assertEqual((direct["public_outputs"], direct["sram_inputs"]), (24, 154))
            self.assertTrue(logic["influence"]["write_independent"])
            with self.assertRaises(ValueError):
                price.campaign({k: v for k, v in self.records.items() if k != label},
                               self.production, self.old, self.control)
        with self.assertRaises(ValueError):
            price.campaign({**self.records, "b2-extra": self.data}, self.production, self.old, self.control)

    def test_reject_mixed_or_missing_logic(self):
        for name in ("rtl", "netlist", "state", "counterexample", "proof", "control", "read"):
            bad = deepcopy(self.data)
            receipt = bad["proof"]
            if name == "rtl":
                bad["sources"] = self.old["sources"]
            elif name == "netlist":
                bad["files"]["nl_v"] = self.old["files"]["nl_v"]
            elif name == "state":
                receipt["lockstep"]["relation"]["paired"].remove("data_store.stage_byte[3]")
            elif name == "counterexample":
                receipt["lockstep"]["jobs"]["control"]["transcript"] = []
            elif name == "read":
                receipt["influence"]["jobs"]["read"]["transcript"] = []
            else:
                receipt["solver"]["mutant" if name == "control" else "routed"] = ""
            with self.subTest(field=name), self.assertRaises(ValueError):
                proof.assess(bad, self.production, variant=route)

    def test_every_ordered_pair_and_each_self_control(self):
        for data, row, live in ((self.ref, self.old, 0), (self.data, self.row, 8)):
            outcomes = paths.assess(data["paths"], row)
            self.assertEqual(set(outcomes), set(CORNERS))
            for entry in outcomes.values():
                self.assertEqual(entry["self_checks"], 48)
                self.assertEqual(entry["missing_by_design"], 256-2*live)
                for side in ("setup", "hold"):
                    self.assertEqual(set(entry["tx0_slack_ns"][side]), set(map(str, range(live))))
            requests = list(paths.queries(row["variant"], data["paths"]["q"]))
            self.assertEqual(len(requests), 304)
            self.assertEqual(len(set(r[:4] for r in requests)), 304)

    def test_hidden_omitted_or_swapped_paths(self):
        for name in ("names", "alias", "query", "truncated", "other", "extra", "missing", "inactive"):
            bad = deepcopy(self.data["paths"])
            report = bad["reports"][CORNERS[0]]
            lines = report["text"].splitlines()
            if name == "names":
                bad["q"] = self.ref["paths"]["q"]
            elif name == "alias":
                net = next(k for k, v in bad["q"].items() if "stage_byte[1]" in v)
                bad["q"][net] = "data_store.stage_byte[7]"
            elif name == "query":
                report["script"] = "bad"
            elif name == "truncated":
                report["text"] = "\n".join(lines[:-4])
            elif name == "other":
                bad["inputs"]["spef"] = self.old["files"]["spef"]
            elif name == "extra":
                report["text"] += "unexpected\n"
            else:
                pairs = list(paths.queries("b2", bad["q"]))
                j = next(i for i, r in enumerate(pairs) if r[-1] == ("0" if name == "missing" else "off"))
                lines[4*j+3] = "No paths found." if name == "missing" else lines[3]
                report["text"] = "\n".join(lines)
            with self.subTest(damage=name), self.assertRaises(ValueError):
                paths.assess(bad, self.row)

    def test_transfer_both_flag_values_and_all_bytes(self):
        for d, target, faults, bits in ((self.ref, self.control, 512, 4096), (self.data, self.data, 0, 8192)):
            record = d["transfer"]
            out = transfer.assess(record, target)
            self.assertEqual(out["programs"], 4)
            self.assertEqual(out["active_cases"], 1024)
            self.assertEqual((out["expected_faults"], out["serial_bits"]), (faults, bits))
            for name in ("bench", "memory", "script", "netlist", "models", "transcript"):
                bad = deepcopy(record)
                if name == "transcript":
                    bad[name].pop(1)
                else:
                    bad[name] = "wrong"
                with self.subTest(damage=name), self.assertRaises(ValueError):
                    transfer.assess(bad, target)
        with self.assertRaises(ValueError):
            transfer.assess(self.ref["transfer"], self.data)

    def test_read_address_feedback_still_exercised(self):
        record = self.data["feedback"]
        out = transfer.check_feedback(record, self.data, self.control)
        self.assertEqual(out["address_xor"], 255)
        self.assertEqual(out["matched_state_bits"], 157)
        for field in ("transcript", "instances", "bench", "models"):
            bad = deepcopy(record)
            bad[field] = bad[field][1:]
            with self.subTest(damage=field), self.assertRaises(ValueError):
                transfer.check_feedback(bad, self.data, self.control)

    def test_extraction_power_and_layout_tampering(self):
        for name in ("liberty", "slack", "gds", "net", "lvs", "power", "layout"):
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
            else:
                bad["resolved"]["RT_MAX_LAYER"] = "Metal5"
            with self.subTest(damage=name), self.assertRaises(ValueError):
                row = physical.assess(bad, variant=route)
                price.timing.assess(bad, row, require_men_pin=False)

    def test_unexplained_area(self):
        for name in ("register", "mapping", "command"):
            bad = deepcopy(self.records)
            first = bad["b2-plain"]
            if name == "register":
                entries = first["checks"]["netgen"]["devices"][0]
                part, = [x for x in entries if x[0] == price.area.FF]
                part[1] += 1
            elif name == "mapping":
                first["synthesis"]["stats"]["design"]["area"] += 1
            else:
                first["synthesis"]["stats"]["invocation"] = "altered"
            with self.subTest(field=name), self.assertRaises(ValueError):
                price.accounting(self.old, self.control, self.rows, bad, self.label)


if __name__ == "__main__":
    unittest.main()
