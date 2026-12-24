# SPDX-License-Identifier: Apache-2.0
"""Check the minimum-set capture boundary with lightweight local fixtures."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.four_op import price, qualify, route
from experiments.routed_pareto.audit_routes import ARCHIVED, E92, REFERENCE, load
from tools.production_sram import verify


def replay_fixture(key, production, **options):
    """Use real source digests with in-memory logs and a dummy netlist."""
    refs = qualify.references(key, production, **options)
    counts = {k: v["edges"] for k, v in refs["traces"].items()}
    names = ("four-gates",) if key == "four" else ("split5", "split5-gates")
    backends = {name: dict(counts) for name in names}
    logs = {f"{name}-{k}": [f"PIN_EDGES={n}"] for name in names for k, n in counts.items()}
    gate = dict(status="PASS_MINIMUM_GATE_REPLAY", variant=key, engine_sha256=route.identity_for(key),
                netlist_sha256="a"*64, production_profile=production["profile_sha256"],
                backends=backends, **refs)
    return dict(variant=key, engine=gate["engine_sha256"], files={"nl_v": "a"*64}, replay=gate, logs=logs)


class MinimumRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.production = verify()

    def test_literal_staged_paths_only(self):
        self.assertEqual(qualify.literal(Path("build/equiv-four")), ROOT / "build/equiv-four")
        for path in ("build/../src", "build/[command]/four", "build/$HOME/split5", ROOT.parent):
            with self.subTest(path=path), self.assertRaises(ValueError):
                qualify.literal(Path(path))
        for path in ("src/four", "build/other/split5", "build/routed_pareto/unknown"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                qualify.design(Path(path))

    def test_source_replay_bindings(self):
        for key, names, edges in (("four", {"events", "uart", "spi", "reject"}, 356510),
                                  ("split5", {"split"}, 340498)):
            traces = qualify.references(key, self.production)["traces"]
            self.assertEqual(set(traces), names)
            self.assertEqual(sum(t["edges"] for t in traces.values()), edges)
        with self.assertRaisesRegex(ValueError, "unexpected"):
            qualify.references("four", self.production, extra=True)
        with self.assertRaisesRegex(ValueError, "reference"):
            qualify.references("split5", {})

    def test_late_data_requires_both_cases(self):
        # Simulate only the trace interface. The actual late-data evidence
        # and every input digest are rechecked when the campaign is collected.
        src = load(qualify.E99)
        stub = dict(status=qualify.STATES[qualify.E100], production=self.production,
                    model=dict(traces={k: dict(edges=i+1) for i, k in enumerate(("guarded", "last"))}),
                    digital=dict(build=src["digital"]["build"], backends=dict(gates={"guarded": 1, "last": 2})))
        with patch.object(qualify, "load", side_effect=lambda p: stub if p == qualify.E100 else load(p)), \
                patch.object(qualify, "digest", return_value="a"*64):
            supplied = qualify.references("split5", self.production, extra=True)
            self.assertEqual(set(supplied["traces"]), {"split", "guarded", "last"})
            stub["digital"]["backends"]["gates"]["last"] = 1
            with self.assertRaisesRegex(ValueError, "unconfirmed"):
                qualify.references("split5", self.production, extra=True)

    def test_final_deadline_must_include_the_failing_controls(self):
        data = replay_fixture("split5", self.production, extra=True, deadline=True)
        result = price.verify_replay(data, self.production)
        self.assertEqual(result["gate_edges"], 974568)
        self.assertTrue(result["aperture"] and result["deadline"])
        for name in ("split5", "split5-gates"):
            self.assertEqual(result["backends"][name], dict(split=340498, guarded=190882, last=190816,
                                                            tight=244798, controls=7574))
            for key in ("tight", "controls"):
                bad = deepcopy(data)
                del bad["logs"][name+"-"+key]
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    price.verify_replay(bad, self.production)
        with self.assertRaisesRegex(ValueError, "requires"):
            qualify.references("split5", self.production, deadline=True)

    def test_invariants_proved_before_any_substitution(self):
        for key, n in (("four", 25), ("split5", 9)):
            lines = price.invariants.lemma(key).splitlines()
            verify = [i for i, s in enumerate(lines) if s.startswith("sat -verify")]
            connect = [i for i, s in enumerate(lines) if s.startswith("connect -set")]
            self.assertEqual((len(verify), len(connect)), (2, n))
            self.assertLess(max(verify), min(connect))
            self.assertIn("-set-at 1 rst_n 0", lines[verify[0]])
            for wire in price.invariants.signals(key):
                for index in verify:
                    self.assertIn("-prove "+wire+" 0", lines[index])
                self.assertIn("-set-at 1 "+wire+" 0", lines[verify[1]])
            self.assertEqual(sum("shift_period" in lines[i] for i in connect), n-9)

    def test_split_compilation_uses_isolated_engine_and_correct_gate(self):
        src, out, gate = Path("build/example/split5"), Path("build/example/out"), Path("build/example/gate.v")
        cells = qualify.references("split5", self.production)["cell_sha256"]
        hashes = {Path(k).name: v for k, v in cells.items()}
        with patch.object(qualify, "prepare_models", return_value=out / "models"), \
                patch.object(qualify, "digest", side_effect=lambda p: hashes[p.name]), \
                patch.object(qualify, "run_cmd") as execute:
            qualify.compile_split(src, gate, out, Path("build/pdk"), self.production, cells)
        rtl, net = (call.args[0] for call in execute.call_args_list)
        self.assertIn(str(src / "src/m1_engine.v"), rtl)
        self.assertNotIn(str(ROOT / "src/m1_engine.v"), rtl)
        self.assertNotIn(str(gate), rtl)
        self.assertIn("-DSIM", net)
        self.assertIn(str(gate), net)
        self.assertNotIn(str(src / "src/m1_engine.v"), net)
        self.assertEqual(rtl[-1], str(qualify.four.BENCH))
        self.assertEqual(net[-1], rtl[-1])

    def test_replay_requires_both_split_backends_and_unmodified_traces(self):
        for key, total in (("four", 356510), ("split5", 340498)):
            record = replay_fixture(key, self.production)
            result = price.verify_replay(record, self.production)
            self.assertEqual(result["gate_edges"], total)
            self.assertFalse(result["aperture"])
        for field in ("sources", "traces", "cell_sha256", "netlist_sha256", "engine_sha256", "status"):
            bad = deepcopy(record)
            bad["replay"][field] = {}
            with self.subTest(field=field), self.assertRaises(ValueError):
                price.verify_replay(bad, self.production)
        for name in ("split5", "split5-gates"):
            bad = deepcopy(record)
            del bad["replay"]["backends"][name]
            with self.assertRaisesRegex(ValueError, "backend"):
                price.verify_replay(bad, self.production)
            bad = deepcopy(record)
            bad["logs"][name+"-split"] *= 2
            with self.assertRaisesRegex(ValueError, "incomplete"):
                price.verify_replay(bad, self.production)

    def test_projection_positive_and_negative(self):
        expected = dict(status="PASS_SPLIT_PROJECTION", engine_sha256=route.identity_for("split5"),
                        production_profile=self.production["profile_sha256"],
                        positive=dict(status="PASS", mode="prove", depth=4, engine="smtbmc bitwuzla"),
                        control=dict(status="FAIL", mode="bmc", depth=4,
                                     engine="btor btormc", counterexample_step=2))
        projections = price.projections(expected, self.production)
        self.assertNotEqual(projections["four"]["engine_sha256"], expected["engine_sha256"])
        for field, value in (("control", dict(expected["control"], counterexample_step=3)),
                             ("positive", dict(expected["positive"], status="UNKNOWN")),
                             ("production_profile", "other"), ("engine_sha256", route.identity_for("four"))):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "projection"):
                price.projections(dict(expected, **{field: value}), self.production)

    def test_equivalence_script_must_use_the_staged_rtl_and_intended_netlist(self):
        work = Path("build/equiv-four")
        folder = "build/routed_pareto/four-b/four"
        sram = "/workspace/" + qualify.eq.SRAM_BB.relative_to(ROOT).as_posix()
        src = "/workspace/" + folder + "/src/"
        rtl = " ".join(src + name for name in qualify.RTL)
        gate = src + "runs/routed/final/" + price.FINAL["nl_v"]
        for name, target in (("routed", gate), ("mutant", "/workspace/build/equiv-four/mutant.v")):
            reads = (sram, rtl, sram, "/workspace/build/equiv-four/cells.v", target)
            script = "\n".join("read_verilog -sv " + f for f in reads)
            self.assertEqual(price.proof_sources(script, folder, work, name), [])
            for bad in (script.replace(src, "/workspace/src/"), script.replace(target, sram)):
                with self.assertRaisesRegex(ValueError, "sources"):
                    price.proof_sources(bad, folder, work, name)

    def test_equivalence_requires_the_same_netlist_and_a_caught_mutant(self):
        data = replay_fixture("four", self.production)
        shared = dict(equiv_cells_total=2, alias_dffs_paired=1)
        actual = dict(**shared, name="routed", expect_pass=True, rc=0, status="PROVEN_EQUIVALENT",
                      equiv_cells_proven=2, equiv_cells_unproven=0, netlist_sha256="a"*64)
        control = dict(**shared, name="mutant", expect_pass=False, rc=1, status="MUTANT_CAUGHT_UNPROVEN",
                       equiv_cells_proven=1, equiv_cells_unproven=1, netlist_sha256="b"*64)
        data["equivalence"] = dict(variant="four", actual=actual, control=control, engine_sha256=data["engine"],
                                   mutation="sg13cmos5l_inv_1 -> sg13cmos5l_buf_1")
        data["aliases"] = {k: ["equiv_add reg_gold reg_gate"] for k in ("routed", "mutant")}
        head = "Found 2 $equiv cells in equiv:\n  Of those cells "
        data["solver"] = dict(routed=head+"2 are proven and 0 are unproven.\nEquivalence successfully proven!",
                              mutant=head+"1 are proven and 1 are unproven.\n"
                                          "ERROR: Found 1 unproven $equiv cells in 'equiv_status -assert'.")
        self.assertEqual(price.logic(data, self.production)["mutant_unproven"], 1)
        for name, field, value in (("actual", "netlist_sha256", "c"*64), ("control", "netlist_sha256", "a"*64),
                                   ("control", "equiv_cells_unproven", 0), ("actual", "rc", 1)):
            bad = deepcopy(data)
            bad["equivalence"][name][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                price.logic(bad, self.production)
        bad = deepcopy(data)
        bad["aliases"]["mutant"][0] = "equiv_add reg_gold other_gate"
        with self.assertRaisesRegex(ValueError, "pairings"):
            price.logic(bad, self.production)
        data["solver"]["routed"] = "PASS"
        with self.assertRaisesRegex(ValueError, "tally"):
            price.logic(data, self.production)

    def test_every_plan_including_failures(self):
        rows = [("four", "plain", "a"), ("split5", "plain", "b"), ("four", "repair", "c")]
        with patch.dict(route.REPAIRS, {("four", "repair"): ("# fixture", 1)}, clear=True):
            self.assertEqual(set(price.attempts(rows)), {"four-plain", "split5-plain", "four-repair"})
            for bad in (rows[:-1], rows[1:], rows + [rows[0]], rows + [("four", "../bad", "d")]):
                with self.assertRaises(ValueError):
                    price.attempts(bad)
        with self.assertRaisesRegex(ValueError, "capture format"):
            price.replay_audit(E92)

    def test_timing_and_sram_stage_requirements(self):
        for key in qualify.KEYS:
            settings = price.closures.settings(key)
            data = dict(variant=key, plan="plain", resolved=dict(settings, CLOCK_PERIOD=21))
            with self.assertRaisesRegex(ValueError, "constraints"):
                price.physical(data)
            data.update(resolved=settings, steps=[1, 2], native=dict(status="not verified"))
            with self.assertRaisesRegex(ValueError, "native"):
                price.physical(data)

    def test_native_checkpoints_and_actual_buffer_loads(self):
        native = dict(status="PASS_NINE_NATIVE_BUFFERS_COLLAPSE_TO_ORIGINAL_CONNECTIVITY",
                      before_odb_sha256="a"*64, after_odb_sha256="b"*64, added_buffers=9,
                      connections=[dict(pin=p) for p in price.closures.NATIVE_PINS])
        log = ["RELIEF 0 213.59 436.05 4 {store.program_memory/A_ADDR[7]}"]
        price.check_stage(native, [38, 39, 40], log, "address")
        price.check_stage(native, [38, 39], [], "plain")
        for patch_ in (dict(before_odb_sha256=""), dict(after_odb_sha256="a"*64),
                       dict(after_odb_sha256="b"*63), dict(added_buffers=8)):
            with self.subTest(change=patch_), self.assertRaisesRegex(ValueError, "native"):
                price.check_stage(dict(native, **patch_), [38, 39, 40], log, "address")
        for steps, lines in (([-1, 0, 1], log), ([38, 39, 40], ["RELIEF 0 wrong"]),
                             ([38, 39, 40], [log[0].replace("[7]", "[6]")])):
            with self.assertRaises(ValueError):
                price.check_stage(native, steps, lines, "address")
        data = {"four-"+k: dict(variant="four", native=deepcopy(native)) for k in ("plain", "address")}
        price.verify_starting_point(data)
        data["four-address"]["native"]["before_odb_sha256"] = "c"*64
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            price.verify_starting_point(data)

    def test_preserve_matching_memory_and_signed_cost_deltas(self):
        _, baseline = price.provenance(self.production, False)
        selected = dict(zip(qualify.KEYS, (baseline[k] for k in ARCHIVED)))
        result = price.comparison(baseline, selected)
        self.assertEqual(result["costs"]["submitted"]["active_um2"], 110782.6)
        self.assertEqual(result["deltas"]["split5_minus_four"]["cells_um2"], 6762.2)
        self.assertEqual(result["deltas"]["four_minus_submitted"]["wire_um"], -27730)
        for key in ("die_um2", "macro_um2"):
            bad = deepcopy(selected)
            bad["four"][key] = baseline[REFERENCE][key] + 1
            with self.assertRaisesRegex(ValueError, "unmatched"):
                price.comparison(baseline, bad)


if __name__ == "__main__":
    unittest.main()
