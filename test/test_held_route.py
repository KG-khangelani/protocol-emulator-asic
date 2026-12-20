# SPDX-License-Identifier: Apache-2.0
"""Challenge the G42 decoder, physical measurements and proof receipts offline."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.held_route import boundary, engine, lockstep, physical, price, projection, qualify, receipts, route
from experiments.routed_pareto.audit_routes import load, sha
from tools.assembler import json_bytes
from tools.production_sram import verify


class HeldDecoder(unittest.TestCase):
    def test_exact_projection_chain(self):
        layers = projection.sources()
        self.assertEqual(layers["decode"], (engine.original(), engine.engine(constant=False)))
        self.assertEqual(layers["period"], (layers["decode"][1], engine.engine()))
        self.assertIn(b"reg [15:0] shift_period;", layers["decode"][1])
        self.assertNotIn(b"shift_period <=", layers["period"][1])
        self.assertEqual(sha(layers["period"][1]), route.identity_for())
        self.assertEqual(layers["examples"], (engine.original(), engine.engine()))
        self.assertEqual(len({sha(v) for pair in layers.values() for v in pair}), 5)
        for text in ("wire shift_manual_valid = !instruction[21] &&", "wire wait_valid = 1'b0;",
                     "wire instruction_shift_burst = 1'b0;", "wire phase_drive_word = 1'b0;",
                     "wire phase_sample_word = 1'b0;", "if (!preserve_shift) begin"):
            self.assertIn(text.encode(), engine.engine())
        self.assertNotIn(b"!instruction[21] &&", layers["alias"][1])
        self.assertNotIn(b"!preserve_shift", layers["destructive"][1])
        self.assertNotIn(b"preserve_shift", (ROOT / "src/m1_engine.v").read_bytes())

    def test_every_compatible_fixture(self):
        prior, current = qualify.window.collection()[1], qualify.ceiling.collection()[1]
        self.assertEqual(set(qualify.WINDOW), {k for k, g in prior.items() if not g.split})
        self.assertEqual(set(qualify.CEILING), set(current))
        self.assertEqual({k for k, g in prior.items() if g.split}, {"legacy", "wide", "one_guard", "overrun"})
        for key in (*qualify.WINDOW, *qualify.CEILING):
            graph = {**prior, **current}[key]
            self.assertEqual([w for w in graph.words if w >> 29 == 5], [0xb6400000]*8)
            self.assertTrue({min(w >> 29, 6) for w in graph.words} <= {0, 3, 4, 5, 6})
        self.assertEqual({min(w >> 29, 6) for w in current["hold"].words}, {0, 3, 4, 5, 6})

    def test_loop_state_is_live_and_distinct(self):
        phases = ["engine.phase_active", "engine.phase_prepared"]
        spec = lockstep.inventory(phases)
        self.assertEqual(len(spec["paired"]), 334)
        self.assertEqual(spec["zero"], {"gold": [334, 335], "gate": []})
        self.assertEqual(sum(n.startswith("engine.loop_") for n in spec["paired"]), 25)
        gold = {i: {name} for i, name in enumerate(spec["paired"]+phases)}
        gate = {i+2000: {name, "port"+str(i)} for i, name in enumerate(spec["paired"])}
        self.assertEqual(lockstep.match(gold, gate)[1], spec)
        with self.assertRaises(ValueError):
            lockstep.match(gold, {**gate, 3000: {"extra"}})
        a, b = [spec["paired"].index(f"engine.loop_{name}[0]") for name in ("start", "end")]
        gold[a] |= gold.pop(b)
        with self.assertRaises(ValueError):
            lockstep.match(gold, gate)

    def test_public_decoder_probes(self):
        words = set(boundary.rejected())
        self.assertEqual(len(words), 31)
        self.assertTrue({0xb6400000 | (1 << bit) for bit in range(2, 22)} <= words)
        self.assertIn(0xb6680000, words)
        self.assertEqual((0xb6680000 >> 5) & 0xffff, 16384)
        probe = boundary.vectors()
        offsets = probe.offsets
        self.assertEqual(len(offsets), 74)
        names = list(offsets)

        def end(name):
            i = names.index(name)
            start = offsets[name]
            stop = offsets[names[i+1]] if i+1 < len(names) else len(probe.records)//6
            self.assertGreater(stop-start, 8)
            # Read the terminal status, full PC, RX valid, RX data and sticky status.
            return tuple(probe.records[6*(stop-k)+3] for k in (8, 6, 5, 4, 1))

        for w in words:
            for n in (0, 7):
                self.assertEqual(end(f"reject-{n}-{w:08x}"), (0xe0+n, n, 0, 0, 0xe0+n))
        for t in (0, 2):
            self.assertEqual(end(f"jump-c703000{t}"), (0xaa, 10, 1, 255, 0xaa))
            self.assertEqual(end(f"jump-c503000{t}"), (0xea, 10, 0, 0, 0xea))
        self.assertEqual(sum(k.startswith("manual") for k in names), 8)
        for k in names:
            if k.startswith("manual"):
                self.assertEqual(end(k), (0xa8, 8, 1, 255, 0xa8))

    def test_reject_another_design_or_plan(self):
        with self.assertRaises(ValueError):
            route.identity_for("four")
        with self.assertRaises(ValueError):
            route.plan(route.NAME, "address")
        with self.assertRaises(ValueError):
            qualify.design(Path("build/routed_pareto/trim-four-b/four"))
        with self.assertRaises(ValueError):
            qualify.design(Path("src/hold5"))


class HeldCapture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.production = verify()
        cls.data = price.unpack(price.E114 / (price.LABEL+".json.gz"))

    def test_reconstruct_whole_record(self):
        report = price.replay_audit(price.E114)
        self.assertEqual(json_bytes(report), (price.E114 / "result.json").read_bytes())
        self.assertEqual(set(report["comparison"]), {"four", "split5", qualify.hdl.KEY})
        row = report["routes"][price.LABEL]
        self.assertEqual(row["ff"], row["logic"]["direct"]["state_bits"]["gate"])
        self.assertEqual(row["open_clock_loads"], row["unannotated_before_filter"])
        self.assertEqual(row["added_buffers"], 0)
        self.assertEqual(row["logic"]["backends"][route.NAME], row["logic"]["backends"][route.NAME+"-gates"])
        traces = {}
        for path, keys in ((qualify.window.EVIDENCE, qualify.WINDOW), (qualify.ceiling.EVIDENCE, qualify.CEILING)):
            cases = load(path)["model"]
            traces.update({key: cases[key]["trace"] for key in keys})
        self.assertEqual(traces, self.data["replay"]["traces"])
        probes = boundary.vectors().summary()
        self.assertEqual(row["logic"]["decoder_probes"], probes)
        for observed, field in (("gate_edges", "edges"), ("cases", "cases")):
            self.assertEqual(row["logic"][observed], sum(r[field] for r in traces.values())+probes[field])

    def test_rejected_attempts_are_distinct(self):
        history = load(price.E114 / "development.json")
        first, second = [history["staging"]["hold-five-"+s] for s in "ab"]
        self.assertFalse(first["has_run"])
        self.assertTrue(second["has_run"])
        self.assertEqual((first["run_linter"], second["run_linter"]), (1, 0))
        self.assertNotEqual(first["config_sha256"], second["config_sha256"])
        self.assertEqual(first["engine_sha256"], second["engine_sha256"])
        self.assertEqual(second["engine_sha256"], self.data["engine"])
        self.assertEqual(history["final_monitor_sha256"], self.data["projection"]["monitor_sha256"])
        self.assertEqual(history["induction"]["summary"][-1], "DONE (UNKNOWN, rc=4)")
        waveform = history["induction"]["waveform"]
        initial = dict(zip(waveform["columns"], waveform["frames"][0]))
        self.assertEqual((initial["side[0].state"], initial["side[0].left"]), (1, 0))
        self.assertEqual(sum("reached cover statement" in line for line in history["examples"]["summary"]), 2)
        self.assertEqual(len(self.data["projection"]["logs"]["examples"]["witnesses"]), 5)

    def test_unsupported_words_and_mutants_must_be_observable(self):
        proof = self.data["projection"]
        for label in ("decode", "period", "examples", "alias", "destructive"):
            with self.subTest(label=label):
                altered = deepcopy(proof)
                altered["logs"][label]["summary"].pop(1)
                with self.assertRaises(ValueError):
                    receipts.validate(altered, self.production)
        for i, event in enumerate(receipts.COVERS):
            altered = deepcopy(proof)
            altered["logs"]["examples"]["witnesses"][f"trace{i}"][event] = 0
            with self.assertRaises(ValueError):
                receipts.validate(altered, self.production)
        for label in ("alias", "destructive"):
            altered = deepcopy(proof)
            sample = altered["logs"][label]["witnesses"]["trace"]
            sample["prefetch[1]"] = sample["prefetch[0]"]
            with self.assertRaises(ValueError):
                receipts.validate(altered, self.production)
        altered = deepcopy(proof)
        altered["logs"]["alias"]["witnesses"]["trace"]["word"] ^= 1 << 21
        with self.assertRaises(ValueError):
            receipts.validate(altered, self.production)
        altered = deepcopy(proof)
        altered["logs"]["examples"]["witnesses"]["trace0"]["last_issue"] ^= 1 << 19
        with self.assertRaises(ValueError):
            receipts.validate(altered, self.production)

    def test_lint_and_proof_are_for_this_engine(self):
        for change in ("lint", "monitor", "period"):
            altered = deepcopy(self.data["projection"])
            if change == "lint":
                altered["lint"]["files"]["m1_engine.v"] = sha(engine.original())
            elif change == "monitor":
                altered["monitor_sha256"] = "0"*64
            else:
                altered["sources"]["period"].reverse()
            with self.assertRaises(ValueError):
                receipts.validate(altered, self.production)

    def test_physical_failures(self):
        corner = physical.CORNERS[0]
        for change in ("slack", "load", "power", "native", "timing", "diode", "linter", "fanout"):
            with self.subTest(change=change):
                d = deepcopy(self.data)
                if change == "slack":
                    d["slacks"][corner]["ws.max"] = d["slacks"][corner]["ws.min"]
                if change == "load":
                    d["loads"][0] = d["loads"][0].replace("));", "), .X(other));")
                if change == "power":
                    d["power"]["project-checksrampower"].append("[ERROR PSM-0069] bad rail")
                if change == "native":
                    d["native"]["connections"][0]["pin"] = "A_ADDR[7]"
                if change == "timing":
                    raw = json.loads(d["metrics"])
                    raw["timing__hold__ws__corner:"+corner] += 1
                    d["metrics"] = json.dumps(raw)
                if change == "diode":
                    d["diodes"] += 1
                if change == "linter":
                    d["resolved"]["RUN_LINTER"] = True
                if change == "fanout":
                    d["resolved"]["MAX_FANOUT_CONSTRAINT"] = 9
                with self.assertRaises(ValueError):
                    physical.assess(d)

    def test_logic_failures(self):
        for change in ("reset", "pair", "control", "mutant", "basis", "case", "gate", "probe", "log"):
            with self.subTest(change=change):
                d = deepcopy(self.data)
                if change == "reset":
                    d["lockstep"]["jobs"]["reset_zero"]["transcript"].pop(0)
                if change == "pair":
                    d["lockstep"]["relation"]["paired"].pop()
                if change == "control":
                    d["lockstep"]["jobs"]["control"]["differences"] = {}
                if change == "mutant":
                    d["equivalence"]["control"]["netlist_sha256"] = d["files"]["nl_v"]
                if change == "basis":
                    d["solver"]["routed"] = d["solver"]["mutant"]
                if change == "case":
                    d["replay"]["traces"]["hold"]["vectors_sha256"] = d["replay"]["traces"]["loose"]["vectors_sha256"]
                if change == "gate":
                    d["replay"]["backends"][route.NAME+"-gates"].pop("initial")
                if change == "probe":
                    d["boundary"]["rejected_words"].remove("b6680000")
                if change == "log":
                    d["logs"][route.NAME+"-gates-hold"].append("PIN_EDGES=1")
                with self.assertRaises(ValueError):
                    price.logic(d, self.production)


if __name__ == "__main__":
    unittest.main()
