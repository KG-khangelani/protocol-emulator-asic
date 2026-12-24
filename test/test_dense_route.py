# SPDX-License-Identifier: Apache-2.0
"""Challenge the G47 source, connectivity, timing and solver evidence without Docker."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.dense_route import interconnect, physical, price, proof, route
from experiments.routed_pareto.audit_routes import CORNERS, load, sha
from tools.assembler import json_bytes
from tools.production_sram import verify


class DenseDesign(unittest.TestCase):
    def test_exact_engine_and_dense_loader(self):
        production = verify()
        full, seven = (route.identities(k) for k in ("full", "seven"))
        self.assertEqual(full["m1_engine.v"], sha((ROOT / "src/m1_engine.v").read_bytes()))
        self.assertEqual(seven["m1_engine.v"], load(route.rtl.OLD)["variants"][route.rtl.KEY]["m1_engine_sha256"])
        self.assertEqual({k for k in full if full[k] != seven[k]}, {"m1_engine.v", "project.v"})
        self.assertEqual(full["m1_program_store.v"], sha((route.rtl.HERE / "store.v").read_bytes()))
        for kind, value in (("full", "a1"), ("seven", "a2")):
            source = route.rtl.sources(kind)["project.v"]
            self.assertEqual(source.count(("8'h"+value).encode()), 2)
            self.assertNotIn(b"8'h22", source)
            self.assertEqual(route.plan(kind, "plain"), (None, None, 0))
        self.assertEqual(production, verify())
        with self.assertRaises(ValueError):
            route.plan("full", "unknown")
        with self.assertRaises(ValueError):
            route.design(Path("src/full"))

    def test_state_map_and_omitted_period(self):
        for kind, count, zeros in (("full", 235, 0), ("seven", 219, 15)):
            inv = proof.inventory(kind)
            self.assertEqual(len(inv["paired"]), count)
            self.assertEqual(inv["zero"], {"gold": list(range(count, count+zeros)), "gate": []})
            self.assertEqual(set(inv["rtl_only"]), {f"engine.shift_period[{i+1}]" for i in range(zeros)})
            self.assertEqual("constants" in proof.sat.obligations(inv), bool(zeros))
            self.assertTrue({"initialized_count[7]", "load_error", "program_bank[4]", "engine.shift_period[0]",
                             "engine.loop_active", "store.read_address[7]"} <= set(inv["paired"]))
            self.assertFalse(any("word_valid" in k for k in inv["paired"]))
            gold = {i: {n} for i, n in enumerate(inv["paired"]+inv["rtl_only"])}
            gate = {i+1000: {n} for i, n in enumerate(inv["paired"])}
            self.assertEqual(proof.match(kind, gold, gate)[1], inv)
            with self.assertRaises(ValueError):
                proof.match(kind, gold, {**gate, 3000: {"extra"}})
            with self.assertRaises(ValueError):
                proof.match(kind, gold, {**gate, 3000: {"load_error"}})
            gold.pop(inv["paired"].index("initialized_count[7]"))
            with self.assertRaises(ValueError):
                proof.match(kind, gold, gate)

    def test_mode_inverter_control(self):
        decoy = "sg13cmos5l_inv_1 a (.A(unrelated), .Y(s));"
        one = "sg13cmos5l_buf_4 b (.A(ui_in[7]), .X(x));"
        two = "sg13cmos5l_inv_1 c (.Y(y), .A(x));"
        changed, path = proof.mode_mutant("\n".join((decoy, two, one)))
        self.assertEqual(path, [one, two])
        self.assertEqual(changed, "\n".join((decoy, "sg13cmos5l_buf_1 c (.X(y), .A(x));", one)))
        stronger, _ = proof.mode_mutant(one+"\n"+two.replace("inv_1", "inv_4"))
        self.assertIn("sg13cmos5l_buf_4 c (.X(y)", stronger)
        with self.assertRaises(ValueError):
            proof.mode_mutant(two+"\n"+one.replace("ui_in[7]", "ui_in[6]"))
        with self.assertRaises(ValueError):
            proof.mode_mutant(one+"\n"+two+"\n"+two)

    def test_buffer_collapse_includes_clocks_and_excludes_only_physical_cells(self):
        class Layout:
            def __init__(self, text):
                self.text = text

            def read_bytes(self):
                return self.text.encode()

        native = """UNITS DISTANCE MICRONS 1000 ;
COMPONENTS 2 ;
 - s sg13cmos5l_buf_1 + PLACED ( 1 2 ) N ;
 - d sg13cmos5l_dfrbpq_1 + PLACED ( 3 4 ) N ;
END COMPONENTS
NETS 2 ;
 - x ( s X ) ( d D ) + USE SIGNAL ;
 - ck ( PIN clk ) ( d CLK ) + USE CLOCK ;
END NETS
"""
        final = native.replace("COMPONENTS 2", "COMPONENTS 4").replace(
            "END COMPONENTS", " - relief_012 sg13cmos5l_buf_4 + PLACED ( 5 6 ) N ;\n"
            " - ANTENNA_2 sg13cmos5l_antennanp + PLACED ( 7 8 ) N ;\nEND COMPONENTS")
        final = final.replace("NETS 2", "NETS 3").replace(
            "( s X )", "( s X ) ( relief_012 A ) + USE SIGNAL ;\n"
            " - relieved_011 ( relief_012 X ) ( ANTENNA_2 A )")
        result = interconnect.collect(Layout(native), Layout(final))
        self.assertEqual(result["before"], result["collapsed"])
        self.assertEqual(result["antenna_nets"], {"ANTENNA_2": "relieved_011"})
        self.assertEqual(result["edits"]["relieved_011"]["sinks"], ["d/D"])
        for old, new in (("d CLK", "s A"), ("d D", "s A"), ("dfrbpq_1", "buf_1"), ("antennanp", "inv_1")):
            with self.assertRaises(ValueError):
                interconnect.collect(Layout(native), Layout(final.replace(old, new)))


class DenseEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.production = verify()
        cls.records = {p.name[:-8]: price.unpack(p) for p in price.E119.glob("*.json.gz")}
        cls.report = load(price.E119 / "result.json")
        cls.full = cls.records[cls.report["selected"]["full"]]
        cls.seven = cls.records[cls.report["selected"]["seven"]]

    def test_reconstruct_campaign(self):
        actual = price.replay_audit(price.E119)
        self.assertEqual(json_bytes(actual), (price.E119 / "result.json").read_bytes())
        self.assertEqual(actual["status"], "PASS_DENSE_ROUTES")
        self.assertEqual(set(actual["selected"]), {"full", "seven"})
        for key, label in actual["selected"].items():
            row = actual["routes"][label]
            self.assertEqual(row["quality"]["status"], "PASS_MEASURED_CHECKS")
            self.assertEqual(row["ff"], row["logic"]["direct"]["state_bits"]["gate"])
            self.assertEqual(row["open_clock_loads"], row["unannotated_before_filter"])
            self.assertEqual((row["klayout_rules"], row["lvs_pins"]), (327, 45))
            self.assertEqual(row["sources"], route.identities(key))
            delta = actual["comparison"][key]["change"]
            self.assertEqual((delta["ff"], delta["die_um2"], delta["macro_um2"]), (-118, 0, 0))
            self.assertLess(delta["cells_um2"], 0)
            self.assertEqual(set(row["critical_paths"]), set(CORNERS))

    def test_cannot_drop_failure_or_change_repair_checkpoint(self):
        row = self.report["routes"]["full-plain"]
        self.assertEqual(row["quality"]["status"], "FAIL_MEASURED_CHECKS")
        self.assertNotIn("logic", row)
        self.assertEqual(row["diagnostic"]["direct"]["status"], "PASS_RESET_LOCKSTEP")
        self.assertEqual(row["diagnostic"]["proven"], 414)
        self.assertEqual({k: row["quality"]["worst"][k] for k in ("slew", "fanout")}, {"slew": 17, "fanout": 2})
        self.assertEqual(set(self.records["full-plain"]["fanout"]), {"_5160_", "_5324_"})
        failed = self.report["routes"]["seven-plain"]
        self.assertEqual(failed["quality"]["status"], "FAIL_MEASURED_CHECKS")
        for entries in failed["pin_violations"].values():
            self.assertEqual(len(entries), 1)
            self.assertTrue(entries[0].startswith("cap store.program_memory/A_DOUT[29] "))
        caps = self.records["seven-plain"]["read_wire_pf"]
        self.assertEqual({int(i) for i, v in caps.items() if v > 0.035}, {1, 2, 3, 12, 29})
        self.assertLess(self.seven["read_wire_pf"]["29"], caps["29"])
        with self.assertRaises(ValueError):
            price.campaign({k: v for k, v in self.records.items() if k != "full-plain"}, self.production)
        altered = deepcopy(self.full)
        altered["native"]["after_odb_sha256"] = "3"*64
        with self.assertRaises(ValueError):
            price.campaign({**self.records, self.report["selected"]["full"]: altered}, self.production)
        altered = deepcopy(self.full)
        fast = altered["libraries"]["nom_fast_1p32V_m40C"]
        self.assertIn("m40C", fast[0])
        self.assertIn("m55C", fast[2])
        fast[2] = fast[2].replace("m55C", "m40C")
        with self.assertRaises(ValueError):
            price.campaign({**self.records, self.report["selected"]["full"]: altered}, self.production)

    def test_first_inverter_was_unobservable_at_the_requested_depth(self):
        pilot = load(price.E119 / "development.json")
        self.assertEqual(pilot["odb_sha256"], self.records["full-plain"]["native"]["after_odb_sha256"])
        self.assertEqual(pilot["sources"], self.full["sources"])
        spec = proof.inventory("full")
        self.assertEqual(pilot["script"], proof.sat.solve_script("mutant", spec).splitlines())
        first = pilot["first"]
        self.assertEqual(first["returncode"], 1)
        self.assertIn("-falsify", first["conclusion"])
        self.assertEqual(first["transcript"][-1], "SAT proof finished - no model found: SUCCESS!")
        with self.assertRaises(ValueError):
            proof.sat.inspect_job("control", first["transcript"], spec)
        mode = pilot["mode"]
        self.assertEqual(proof.sat.inspect_job("control", mode["transcript"], spec), mode["observation"])
        self.assertEqual(mode["observation"]["differences"], {"store.program_memory.A_WEN": 1})

    def test_reject_physical_corruption(self):
        def damage(row, path, value):
            keys = path.split("/")
            for k in keys[:-1]:
                row = row[int(k) if k.isdigit() else k]
            row[int(keys[-1]) if keys[-1].isdigit() else keys[-1]] = value

        for path, value in (("buffers", []), ("interconnect/collapsed", "1"*64),
                            ("interconnect/edits", {}), ("sources/m1_program_store.v", "1"*64),
                            ("resolved/CLOCK_PERIOD", 21), ("lint", []), ("steps", [38, 39]),
                            ("checks/netgen/nets", [1, 2]), ("checks/klayout/Gat.a", 1),
                            ("checks/netgen/pins/0", []), ("checks/gds", "2"*64),
                            ("checks/verdict", "Mismatch"), ("slacks/"+CORNERS[1]+"/ws.max", "0")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                bad = deepcopy(self.full)
                damage(bad, path, value)
                physical.assess(bad)

    def test_reject_equivalence_corruption(self):
        for field in ("constants", "reset", "reset_zero", "step", "pins", "witness", "control"):
            bad = deepcopy(self.seven)
            bad["proof"]["lockstep"]["jobs"][field]["transcript"] = []
            with self.subTest(field=field), self.assertRaises(ValueError):
                proof.assess(bad, self.production)
        for label in ("model", "mutant", "no_verdict", "sources", "netlist"):
            bad = deepcopy(self.full)
            eq = bad["proof"]["equivalence"]
            if label == "model":
                eq["model_sha256"] = "1"*64
            elif label == "mutant":
                eq["control"]["netlist_sha256"] = bad["files"]["nl_v"]
            elif label == "no_verdict":
                bad["proof"]["solver"]["routed"] = ""
            elif label == "sources":
                bad["sources"] = self.seven["sources"]
            else:
                bad["files"]["nl_v"] = self.seven["files"]["nl_v"]
            with self.subTest(label=label), self.assertRaises(ValueError):
                proof.assess(bad, self.production)

    def test_memory_dependence_and_response_control(self):
        row = self.report["routes"][self.report["selected"]["full"]]
        self.assertEqual(row["critical_memory_pins"][CORNERS[1]]["setup"], ["A_DOUT[26]", "A_WEN"])
        for data in (self.full, self.seven):
            result = proof.assess(data, self.production)["influence"]
            self.assertTrue(result["write_independent"])
            index = 26 if data["variant"] == "full" else 20
            self.assertEqual(result["read_xor"], {"A_DOUT": 1 << index, "uio_out": 1 << (index % 8)})
            for name, marker in (("write", r"\linked = 1'1"), ("read", r"4 \data_a ")):
                bad = deepcopy(data)
                lines = bad["proof"]["influence"]["jobs"][name]["transcript"]
                target, = [i for i, line in enumerate(lines) if marker in line]
                lines[target] = lines[target].replace(marker, r"\linked = 1'0")
                with self.assertRaises(ValueError):
                    proof.assess(bad, self.production)


if __name__ == "__main__":
    unittest.main()
