# SPDX-License-Identifier: Apache-2.0
"""Local checks for the reset relation, pin boundary and direct SAT receipts."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.four_op import lockstep as proof


def fixture(key):
    mapping = proof.expected_relation(key)
    rtl = {i+10: {n} for i, n in enumerate(mapping["paired"] + mapping["rtl_only"])}
    gate = {i+500: {n, f"net{i}"} for i, n in enumerate(mapping["paired"])}
    for aliases in rtl.values():
        name = next(iter(aliases))
        if name.startswith("engine.loop_end"):
            aliases.add(name.replace("_end", "_start"))
        aliases.add("alias." + name)
    return rtl, gate


def example_module():
    ports = {}
    n = 2
    for direction, widths in (("input", proof.INPUTS), ("output", proof.OUTPUTS)):
        for name, width in widths.items():
            ports[name] = dict(direction=direction, bits=list(range(n, n + width)))
            n += width
    cell = dict(type="$dff", parameters={"CLK_POLARITY": "1"},
                connections=dict(CLK=ports["clk"]["bits"], D=[3], Q=[n]))
    return dict(attributes={}, ports=ports, cells=dict(ff=cell), netnames=dict(q=dict(hide_name=0, bits=[n])))


def simulated_job(name, relation=None):
    """Small synthetic transcripts for testing the reader without running Yosys."""
    assumptions = dict(reset=["rst_n 0"], reset_zero=["rst_n 0"], constants=["held 1"], step=["joined 1"],
                       pins=["joined 1"], witness=["rst_n 0"], control=["rst_n 0"])
    goals = dict(reset="joined", reset_zero="reset_zero", constants="held", step="linked",
                 pins="pins_ok", control="pins_ok")
    lines = ["Using SAT solver `minisat`."]
    for i in ([1] if name == "pins" else [1, 2]):
        lines.append(f"Setting up time step {i}:")
        conditions = assumptions[name] if i == 1 else []
        if i == 2 and name in ("witness", "control"):
            conditions = ["rst_n 1", "ena 1"] + (["joined 1"] if name == "witness" else [])
        for condition in conditions:
            signal, level = condition.split()
            lines.append(fr"Import set-constraint for this timestep: \{signal} = 1'{level}")
        lines.extend(fr"Import def constraint for this timestep: \{pin}"
                     for pin in ("clk", "ena", "rst_n", "ui_in", "uio_in", "A_DOUT"))
        lines.append("Imported 42 cells to SAT database.")
        if i == 1:
            lines.append("No constraints for initial state found.")
        if (i == 2 or name == "pins") and name in goals:
            lines.append(fr"Import proof-constraint: \{goals[name]} = 1'1")
    if name == "witness":
        lines.extend(["SAT solving finished - model found:", r"2 \joined 1 1 1"])
    elif name == "control":
        lines.append("SAT proof finished - model found: FAIL!")
        values = dict(pins_ok="0", rst_n="1", ena="1", ui_in="0"*8, uio_in="0"*8,
                      A_DOUT="0"*32, differences="0"*28+"1"+"0"*149)
        lines.extend(fr"2 \{signal} -- -- {value}" for signal, value in values.items())
    else:
        lines.append("SAT proof finished - no model found: SUCCESS!")
    return dict(log_sha256="a"*64, transcript=lines, **proof.inspect_job(name, lines, relation))


class LockstepTests(unittest.TestCase):
    def test_every_q_and_alias(self):
        for key, gate_bits, zeros in (("four", 334, 25), ("split5", 321, 9)):
            rtl, gate = fixture(key)
            watches, relation = proof.match(key, rtl, gate)
            self.assertEqual((len(watches["gold"]), len(watches["gate"])), (344, gate_bits))
            self.assertEqual(set(watches["gold"]), set(rtl))
            self.assertEqual(set(watches["gate"]), set(gate))
            self.assertEqual(len(relation["zero"]["gate"]), zeros)
            self.assertEqual(len(relation["zero"]["gold"]), 344-gate_bits+zeros)
            fixed = {relation["paired"][i] for i in relation["zero"]["gate"]}
            self.assertIn("engine.loop_active", fixed)
            self.assertEqual("engine.shift_period[0]" in fixed, key == "four")
            self.assertIn("engine.shift_period[0]", relation["paired"])
            self.assertEqual("engine.phase_active" in relation["paired"], key == "split5")
            self.assertTrue(all(rtl[a] & gate[b] for a, b in zip(watches["gold"], watches["gate"])))

    def test_rejects_missing_ambiguous_and_extra_state(self):
        for op in ("missing", "ambiguous", "extra_rtl", "extra_gate", "loop_alias"):
            gold, gate = fixture("four")
            if op == "missing":
                gate.pop(500)
            if op == "ambiguous":
                gate[500].update(gold[11])
            if op == "extra_rtl":
                gold[1001] = {"extra"}
            if op == "extra_gate":
                gate[1002] = {"extra"}
            if op == "loop_alias":
                for group in gold.values():
                    group.discard("engine.loop_start[1]")
            with self.subTest(op=op), self.assertRaises(ValueError):
                proof.match("four", gold, gate)

    def test_every_boundary_bit_and_shared_input(self):
        self.assertEqual(sum(proof.OUTPUTS.values()), 178)
        self.assertEqual(sum(proof.INPUTS.values()), 51)
        wires, mapping = proof.match("split5", *fixture("split5"))
        bench = proof.miter(wires, mapping)
        self.assertEqual(bench.count(r".\store.program_memory.A_DOUT (A_DOUT)"), 2)
        for port in (*proof.INPUTS, *proof.OUTPUTS):
            self.assertEqual(bench.count(f".\\{port} ("), 2)
            module = example_module()
            module["ports"][port]["bits"].pop()
            with self.subTest(port=port), self.assertRaises(ValueError):
                proof.state(module)
        self.assertIn("gold_q[320:0] == gate_q", bench)
        self.assertIn("differences = gold_pins ^ gate_pins", bench)

    def test_rejects_initialization_wrong_clock_and_missing_q(self):
        original = example_module()
        self.assertEqual(len(proof.state(original)), 1)
        for change in ("init", "clock", "edge", "latch", "unnamed", "duplicate", "tied_reset"):
            module = deepcopy(original)
            ff = module["cells"]["ff"]
            if change == "init":
                module["netnames"]["q"]["attributes"] = {"init": "0"}
            if change == "clock":
                ff["connections"]["CLK"] = [666]
            if change == "edge":
                ff["parameters"]["CLK_POLARITY"] = "0"
            if change == "latch":
                ff["type"] = "$dlatch"
            if change == "unnamed":
                module["netnames"].clear()
            if change == "duplicate":
                module["cells"]["other"] = ff
            if change == "tied_reset":
                module["ports"]["rst_n"]["bits"] = ["0"]
            with self.subTest(change=change), self.assertRaises(ValueError):
                proof.state(module)

    def test_direct_sat_obligations(self):
        actual = proof.solve_script("gate")
        self.assertNotIn("equiv_", actual)
        self.assertNotIn("connect -set", actual)
        self.assertEqual(actual.count("-verify"), 4)
        self.assertIn("-set-at 1 rst_n 0 -prove-skip 1 -prove joined 1", actual)
        self.assertIn("-set-at 1 held 1 -prove-skip 1 -prove held 1", actual)
        self.assertIn("-set-at 1 joined 1 -prove-skip 1 -prove linked 1", actual)
        self.assertIn("-seq 1 -set-at 1 joined 1 -prove pins_ok 1", actual)
        self.assertIn("-falsify", proof.solve_script("mutant"))

    def test_trimmed_correspondence_and_reset_vector(self):
        for key, count in (("trim-four", 309), ("trim-split5", 312)):
            gold, gate = fixture(key)
            watches, relation = proof.match(key, gold, gate)
            self.assertEqual(len(watches["gate"]), count)
            self.assertEqual(relation["zero"]["gate"], [])
            self.assertNotIn("engine.loop_active", relation["paired"])
            self.assertNotIn("engine.shift_period[0]", relation["paired"])
            self.assertEqual("engine.delayed_sample" in relation["paired"], key == "trim-split5")
            bench = proof.miter(watches, relation)
            self.assertIn("assign reset_zero = ~|{gold_q, gate_q}", bench)
            self.assertNotIn("~|{}", bench)
            script = proof.solve_script("gate", relation)
            self.assertIn("-set-at 1 rst_n 0 -prove-skip 1 -prove reset_zero 1", script)
            self.assertEqual("constants.txt" in script, key == "trim-four")
            self.assertEqual(simulated_job("reset_zero", relation)["status"], "UNSAT")
            ids = dict(engine_sha256="1"*64, netlist_sha256="2"*64, model_sha256="3"*64,
                       mutant_sha256="4"*64, production_profile="5"*64)
            result = dict(status="PASS_RESET_LOCKSTEP", variant=key, **ids, relation=relation,
                          miter_sha256=proof.sha(bench.encode()),
                          scripts={k: proof.sha(proof.solve_script(k, relation).encode())
                                   for k in ("gate", "mutant")},
                          jobs={n: simulated_job(n, relation) for n in proof.obligations(relation)})
            self.assertEqual(proof.validate(result, key, **ids)["state_bits"]["gate"], count)
            result["jobs"].pop("reset_zero")
            with self.assertRaises(ValueError):
                proof.validate(result, key, **ids)
            with self.assertRaises(ValueError):
                proof.match(key.removeprefix("trim-"), gold, gate)

    def test_trimmed_split_retains_the_delayed_sample_bit(self):
        gold, gate = fixture("trim-split5")
        delay = "engine.delayed_sample"
        other = "engine.shift_period[0]"
        q = next(q for q, group in gold.items() if delay in group)
        peer = next(q for q, group in gate.items() if delay in group)
        gold[q].add(other)
        gate[peer] = {other}
        watches, relation = proof.match("trim-split5", gold, gate)
        i = relation["paired"].index(delay)
        self.assertEqual((watches["gold"][i], watches["gate"][i]), (q, peer))
        self.assertEqual(relation["zero"]["gold"], [])
        gate[peer].add(delay)
        self.assertEqual(proof.match("trim-split5", gold, gate)[0], watches)
        gold[q].remove(delay)
        with self.assertRaises(ValueError):
            proof.match("trim-split5", gold, gate)

    def test_no_empty_invariant_proof_after_phase_elimination(self):
        gold, gate = fixture("trim-four")
        phases = {"engine.phase_active", "engine.phase_prepared"}
        for q, names in tuple(gold.items()):
            if phases.intersection(names):
                del gold[q]
        watches, relation = proof.match("trim-four", gold, gate)
        self.assertEqual(len(watches["gold"]), 309)
        self.assertNotIn("constants", proof.obligations(relation))
        self.assertIn("assign held = 1'b1", proof.miter(watches, relation))
        gold[1001] = {"engine.shift_period[8]"}
        with self.assertRaises(ValueError):
            proof.match("trim-four", gold, gate)

    def test_offline_validation_and_forged_receipts(self):
        watches, relation = proof.match("four", *fixture("four"))
        ids = dict(engine_sha256="1"*64, netlist_sha256="2"*64, model_sha256="3"*64,
                   mutant_sha256="4"*64, production_profile="5"*64)
        result = dict(status="PASS_RESET_LOCKSTEP", variant="four", **ids, relation=relation,
                      miter_sha256=proof.sha(proof.miter(watches, relation).encode()),
                      scripts={k: proof.sha(proof.solve_script(k).encode()) for k in ("gate", "mutant")},
                      jobs={n: simulated_job(n) for n in proof.JOBS})
        check = proof.validate(result, "four", **ids)
        self.assertEqual(check["mutant_differences"], {"store.program_memory.A_WEN": 1})
        for change in ("reset", "step", "constants", "pins", "control", "witness", "digest", "watch", "mask"):
            altered = deepcopy(result)
            if change == "digest":
                altered["netlist_sha256"] = "0"*64
            elif change == "watch":
                altered["relation"]["zero"]["gate"].pop()
            elif change == "mask":
                altered["jobs"]["control"]["differences"] = {}
            else:
                altered["jobs"][change]["transcript"].pop()
            with self.subTest(change=change), self.assertRaises(ValueError):
                proof.validate(altered, "four", **ids)


if __name__ == "__main__":
    unittest.main()
