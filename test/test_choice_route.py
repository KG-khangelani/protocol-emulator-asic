# SPDX-License-Identifier: Apache-2.0
"""Falsify G50 identity, measurement and proof assumptions without physical tools."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.choice_route import area, endpoint, price, relief, route
from experiments.dense_route import proof
from experiments.routed_pareto.audit_routes import CORNERS, load
from experiments.routed_pareto.route_records import unpack
from tools.assembler import json_bytes
from tools.production_sram import verify


class Sources(unittest.TestCase):
    def test_source_pair_and_reused_state(self):
        frame = price.formal.replay_audit()["inputs"]
        self.assertEqual(route.identities("a3"), frame["a3_sha256"])
        self.assertEqual(route.previous.identities("seven"), frame["a2_sha256"])
        self.assertEqual({k for k in frame["a3_sha256"] if frame["a3_sha256"][k] != frame["a2_sha256"][k]},
                         {"project.v", "m1_engine.v"})
        self.assertEqual(route.rtl.IDS, {"a3": 0xa3})
        with self.assertRaises(ValueError):
            route.identities("seven")
        with self.assertRaises(ValueError):
            route.plan("a3", "unknown")
        inv = route.inventory("a3")
        self.assertEqual(len(inv["paired"]), 219)
        self.assertEqual(inv["zero"], dict(gold=list(range(219, 234)), gate=[]))
        self.assertEqual(set(inv["rtl_only"]), {f"engine.shift_period[{i}]" for i in range(1, 16)})
        for field in ("wait_failure_pc", "loop_start"):
            self.assertTrue({f"engine.{field}[{i}]" for i in range(8)} <= set(inv["paired"]))
        gold = {i: {n} for i, n in enumerate(inv["paired"]+inv["rtl_only"])}
        gate = {k: v for k, v in gold.items() if k < 219}
        self.assertEqual(proof.match("a3", gold, gate, variant=route)[1], inv)
        for name in ("engine.loop_start[7]", "engine.wait_failure_pc[7]", "initialized_count[7]"):
            changed = {**gate, inv["paired"].index(name): {"bogus"}}
            with self.assertRaises(ValueError):
                proof.match("a3", gold, changed, variant=route)

    def test_launcher_has_one_writable_bind_and_pinned_library(self):
        folder = ROOT / "build/routed_pareto/choice-a/a3"
        row = price.launcher(folder, "plain", "0"*64)
        command = row["command"]
        self.assertNotIn(str(ROOT), str(command))
        for opt, value in (("--pull", "never"), ("--network", "none"), ("--cpus", "4"), ("--memory", "6g")):
            self.assertEqual(command[command.index(opt)+1], value)
        self.assertIn("type=volume,source="+route.flow.PDK_VOLUME+",target=/pdk,readonly", command)
        self.assertEqual(command.count("--mount"), 2)
        self.assertIn(route.flow.LIBRELANE_IMAGE, command)
        with self.assertRaises(ValueError):
            price.launcher(ROOT / "src/a3", "plain", "0"*64)

    def test_margins_must_be_positive(self):
        values = {name: {"hold_ns": 1, "setup_ns": .001} for name in CORNERS}
        row = dict(quality=dict(corners=values))
        self.assertTrue(price.positive(row))
        for side in ("hold_ns", "setup_ns"):
            values[CORNERS[-1]][side] = 0
            self.assertFalse(price.positive(row))
            values[CORNERS[-1]][side] = 1

    def test_counting_scope(self):
        antenna = "sg13cmos5l_antennanp"
        types = {area.FF: 3, area.MACRO: 1, antenna: 2, "sg13cmos5l_decap_4": 5,
                 "sg13cmos5l_fill_1": 10}
        self.assertEqual(area.count_cells(types, {"ff": 3}), {area.FF: 3, antenna: 2})
        with self.assertRaises(ValueError):
            area.count_cells({**types, area.MACRO: 2}, {"ff": 3})
        for invalid in (-2, 0, True, .1):
            with self.assertRaises(ValueError):
                area.total({antenna: invalid}, {antenna: 5})
        with self.assertRaises(ValueError):
            area.total({antenna: 1}, {})

    def test_antenna_ratio_selection(self):
        text = """Net: n
      Partial area ratio:  400.00
      Required ratio:   0.00 (Gate area)
      Cumulative area ratio: 145.41
      Required ratio: 200.00 (Cumulative area)
Net: n
      Partial area ratio: 0.21
      Required ratio: 20.00 (Gate area)
"""
        self.assertEqual(relief.ratios(text, {"n"}), {"n": [14541, 20000]})
        with self.assertRaises(ValueError):
            relief.ratios(text, {"n", "other"})
        with self.assertRaises(ValueError):
            relief.ratios(text.replace("145.41", "145.4145.41"), {"n"})
        points = {"source/X": [10000, 10000]}
        points.update({f"cell{i}/A": [12000 + i*100 if i < 4 else 300000+i*100, 10000] for i in range(8)})
        choice = relief.split(points)
        self.assertEqual(choice, relief.split(dict(reversed(list(points.items())))))
        self.assertEqual(choice[3], "cell4/A cell5/A cell6/A cell7/A")
        with self.assertRaises(ValueError):
            relief.split({**points, "second/X": [1, 2]})

    def test_monitor_processes_are_lowered(self):
        old = load(price.E122 / "development.json")
        self.assertEqual(old["miter_sha256"], price.sha(endpoint.miter().encode()))
        self.assertIn("proc\nflatten\n", endpoint.script())
        self.assertEqual(old["first"]["script_sha256"],
                         price.sha(endpoint.script().replace("proc\n", "").encode()))
        self.assertEqual(old["fixed"]["script_sha256"], price.sha(endpoint.script().encode()))
        self.assertIn("Ignoring module endpoint", old["first"]["diagnostics"][0])
        self.assertNotEqual(old["first"]["returncode"], 0)


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.production = verify()
        cls.records = {path.name[:-8]: unpack(path) for path in price.E122.glob("a3-*.json.gz")}
        cls.result = price.replay_audit(price.E122)
        cls.selected = cls.result["selected"]
        cls.baseline = load(price.dense.E119 / "result.json")
        cls.old = cls.baseline["selected"]["seven"]

    def test_exact_replay(self):
        self.assertEqual(json_bytes(self.result), (price.E122 / "result.json").read_bytes())
        self.assertEqual(self.result["status"], "PASS_CHOICE_ROUTE")
        self.assertEqual(self.result["comparison"]["selected"]["reference"], self.old)
        self.assertEqual(self.result["comparison"]["plain"]["reference"], "seven-plain")
        self.assertEqual(self.result["comparison"]["full_dense"]["reference"], self.baseline["selected"]["full"])
        self.assertEqual(self.result["comparison"]["selected"]["change"]["ff"], 0)
        for label, row in self.result["routes"].items():
            selected = label == self.selected
            self.assertEqual(row["quality"]["status"] == "PASS_MEASURED_CHECKS", selected)
            self.assertEqual("logic" in row, selected)
            logic = row["logic" if selected else "diagnostic"]
            direct = logic["direct"]
            self.assertEqual(direct["state_bits"], {"gold": 234, "gate": 219})
            self.assertEqual((direct["public_outputs"], direct["sram_inputs"], direct["shared_read_data"]),
                             (24, 154, 32))
            self.assertTrue(logic["influence"]["write_independent"])
            for bit, target in ((24, 1), (27, 0)):
                check = logic["fetch_valid"][str(bit)]
                self.assertEqual(check["prefetch"], [2, target])
                self.assertEqual(check["next_read_present"], [0, 1])
                first, second = (int(w, 16) for w in check["words"])
                self.assertEqual(first ^ second, 1 << bit)
            self.assertEqual(row["klayout_rules"], 327)
            self.assertEqual(row["lvs_pins"], 45)
        self.assertEqual(verify(), self.production)

    def test_forbid_missing_or_renamed_attempt(self):
        for label in self.records:
            data = deepcopy(self.records)
            data.pop(label)
            with self.assertRaises(ValueError):
                price.campaign(data, self.production)
        with self.assertRaises(ValueError):
            price.campaign({**self.records, "a3-substitute": self.records[self.selected]}, self.production)

    def reject(self, change):
        data = deepcopy(self.records)
        change(data[self.selected])
        with self.assertRaises(ValueError):
            price.campaign(data, self.production)

    def test_provenance_and_handoffs(self):
        for field in ("m1_engine.v", "project.v"):
            self.reject(lambda d: d["sources"].update({field: "0"*64}))
        self.reject(lambda d: d["launcher"]["command"].append("--privileged"))
        self.reject(lambda d: d["resolved"].update(CLOCK_PERIOD=21))
        self.reject(lambda d: d["interconnect"].update(collapsed="0"*64))
        self.reject(lambda d: d["checks"].update(extracted_def="1"*64))
        self.reject(lambda d: d["checks"].update(gds="2"*64))
        self.reject(lambda d: d["read_wire_pf"].update({"0": 0}))
        self.reject(lambda d: d["checks"]["klayout"].update({"bogus": 0}))
        self.reject(lambda d: d["checks"]["paths"][CORNERS[1]]["setup"].pop())
        self.reject(lambda d: d["reports"].update({CORNERS[0]: d["reports"][CORNERS[-1]]}))

    def test_equivalence_and_mutants(self):
        self.reject(lambda d: d["files"].update(nl_v="2"*64))
        self.reject(lambda d: d["proof"]["equivalence"]["control"].update(rc=0))
        self.reject(lambda d: d["proof"]["solver"].update(mutant=d["proof"]["solver"]["routed"]))
        self.reject(lambda d: d["proof"]["lockstep"]["relation"]["paired"].reverse())
        self.reject(lambda d: d["proof"]["lockstep"]["relation"]["zero"]["gold"].pop())
        for job in ("constants", "reset", "step", "control", "pins", "witness", "reset_zero"):
            self.reject(lambda d: d["proof"]["lockstep"]["jobs"][job]["transcript"].pop())
        for job in ("read", "write"):
            self.reject(lambda d: d["proof"]["influence"]["jobs"][job]["transcript"].pop())
        for bit in ("24", "27"):
            for job in ("predicate", "witness"):
                self.reject(lambda d: d["endpoint"][bit]["jobs"][job]["transcript"].pop())
            self.reject(lambda d: d["endpoint"][bit]["registers"].pop())
        self.reject(lambda d: d["endpoint"].update({"27": d["endpoint"]["24"]}))

    def test_standalone_sta_and_branch_derivation(self):
        self.reject(lambda d: d["timing"]["inputs"].update(sdc="0"*64))
        self.reject(lambda d: d["timing"]["reports"][CORNERS[0]].update(script="0"*64))
        self.reject(lambda d: d["timing"]["reports"][CORNERS[0]].update(report=""))
        original, retry = self.records["a3-plain"], self.records["a3-relief"]
        result = relief.analyze(original, retry)
        self.assertEqual((result["eight_load_logic_nets"], result["split"]), (271, 14))
        self.assertEqual(len(result["over_limit"]), 3)
        self.assertEqual(len(result["read_bits"]), 13)
        modified = deepcopy(original)
        net = result["over_limit"][0]
        modified["survey"]["maxima_x100"][net] = [1, 1000]
        with self.assertRaises(ValueError):
            relief.analyze(modified, retry)
        modified = deepcopy(retry)
        modified["read_wire_pf"]["1"] = original["read_wire_pf"]["1"]
        with self.assertRaises(ValueError):
            relief.analyze(original, modified)

    def test_independent_geometry(self):
        data = unpack(price.E122 / "area.json.gz")
        labels = {self.old, "seven-plain"}
        records = {**self.records, **{k: unpack(price.dense.E119 / (k+".json.gz")) for k in labels}}
        rows = {**self.result["routes"], **{k: self.baseline["routes"][k] for k in labels}}
        self.assertEqual(area.analyze(data, records, rows), self.result["geometry"])
        for source in (area.LEF, area.LIB):
            changed = deepcopy(data)
            changed["area_nm2"][source]["sg13cmos5l_a22oi_1"] += 1
            with self.assertRaises(ValueError):
                area.analyze(changed, records, rows)
        for tag in ("a2", "a3"):
            changed = deepcopy(data)
            stats = changed[tag]["stats"]
            for design in (stats["design"], stats["modules"]["\\"+area.TOP]):
                design["area"] += .01
            with self.assertRaises(ValueError):
                area.analyze(changed, records, rows)
        for label in (self.old, self.selected):
            changed = deepcopy(rows)
            changed[label]["cells_um2"] += .2
            with self.assertRaises(ValueError):
                area.analyze(data, records, changed)
            changed = deepcopy(records)
            branch = next(iter(changed[label]["interconnect"]["edits"].values()))
            branch["size"] = 8 if branch["size"] == 4 else 4
            with self.assertRaises(ValueError):
                area.analyze(data, changed, rows)


if __name__ == "__main__":
    unittest.main()
