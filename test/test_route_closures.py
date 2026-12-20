# SPDX-License-Identifier: Apache-2.0
"""Reject mismatched physical, logical and dynamic records before accepting a repair."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.routed_pareto import closures as audit


def physical_fixture():
    """Exercise the new reader with a real failing E0092 report in memory."""
    data = audit.unpack(audit.E92 / f"{audit.SEVEN}.json.gz")
    original = dict(status="PASS_NINE_NATIVE_BUFFERS_COLLAPSE_TO_ORIGINAL_CONNECTIVITY",
                    added_buffers=9, after_odb_sha256="a"*64,
                    connections=[dict(pin=name) for name in audit.NATIVE_PINS])
    antennas = {"global": ["[INFO GRT-0012] Found 0 antenna violations."],
                "detailed": ["[INFO ANT-0002] Found 1 net violations.", "[INFO GRT-0015] Inserted 1 diodes.",
                             "[INFO ANT-0002] Found 0 net violations."]}
    return dict(data, expected_buffers=1, resolved=audit.settings(audit.SEVEN), native=original, antennas=antennas,
                steps=[38, 39, 40], diodes=1, buffers=["RELIEF 0 124.0 469.0 4 _5561_/A"],
                repair={"pin_buffers.tcl": audit.sha(audit.script("seven").encode()),
                        "pin_repair.py": audit.sha(audit.plugin().encode())})


def logic_fixture(key, resident, rate):
    """Two synthetic proof points, bound to recorded workload sizes. Never written to disk."""
    label = audit.LABELS[key][1]
    build = resident["hardware"]["build"]
    engine = build["variants"][label]["engine_sha256"]
    comparison = resident["hardware"]["comparison"][label]
    shared = dict(equiv_cells_total=2, alias_dffs_paired=1)
    actual = dict(**shared, name="routed", expect_pass=True, rc=0, status="PROVEN_EQUIVALENT",
                  equiv_cells_proven=2, equiv_cells_unproven=0, netlist_sha256="a"*64)
    mutant = dict(**shared, name="mutant", expect_pass=False, rc=1, status="MUTANT_CAUGHT_UNPROVEN",
                  equiv_cells_proven=1, equiv_cells_unproven=1, netlist_sha256="b"*64)
    proof = dict(actual=actual, control=mutant, engine_sha256=engine,
                 mutation="sg13cmos5l_inv_1 -> sg13cmos5l_buf_1")
    head = "Found 2 $equiv cells in equiv:\n  Of those cells "
    solver = dict(routed=head+"2 are proven and 0 are unproven.\nEquivalence successfully proven!",
                  mutant=head+"1 are proven and 1 are unproven.\n"
                              "ERROR: Found 1 unproven $equiv cells in 'equiv_status -assert'.")
    observation = dict(size=3*comparison["edges"], sha256=comparison["observations_sha256"])
    checked = {group: {k: r["edges"] for k, r in rows.items()}
               for group, rows in audit.jobs(key, resident, rate).items()}
    replay = dict(status="PASS_REPAIRED_GATE_REPLAY", engine=engine, netlist="a"*64,
                  cell_sha256=build["cell_sha256"], rate_result=audit.digest(audit.E95),
                  comparison=comparison, checked=checked)
    logs = {"record-"+k: [f"PIN_EDGES={comparison['edges']}"] for k in comparison["backends"]}
    logs.update({k: [f"PIN_EDGES={n}"] for k, n in checked["resident"].items()})
    logs.update({k: [f"PIN_EDGES {n}"] for k, n in checked["rate"].items()})
    return dict(engine=engine, files={"nl_v": "a"*64}, equivalence=proof, replay=replay,
                solver=solver, logs=logs, aliases={"routed": ["pair"], "mutant": ["pair"]},
                observations={k: observation for k in comparison["backends"]})


class RepairAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs, cls.production, cls.resident, cls.rate = audit.provenance()

    def test_production_and_past_measurements_bound(self):
        self.assertEqual(len(self.production["files_sha256"]), 20)
        for path in (audit.E91, audit.E92 / "result.json", audit.E95, Path(audit.__file__)):
            self.assertEqual(self.inputs[path.relative_to(ROOT).as_posix()], audit.digest(path))

    def test_actual_failure_survives_reassessment(self):
        row = audit.assess_physical("seven", physical_fixture())
        self.assertEqual(row["quality"]["status"], "FAIL_MEASURED_CHECKS")
        self.assertEqual(row["diodes_in_fanout"], {"_5557_": 1})
        self.assertEqual(row["quality"]["worst"]["fanout"], 1)
        self.assertEqual(row["ff"], 337)
        self.assertEqual(row["diode_insertions"], {"global": 0, "detailed": 1})
        self.assertFalse(row["matched_native_stage"])  # Fixture has no archived ODB.

    def test_collection_stays_in_the_experimental_tree(self):
        with self.assertRaisesRegex(ValueError, "work directory"):
            audit.read_physical("seven", ROOT / "src", 1)
        with self.assertRaisesRegex(ValueError, "each plan"):
            audit.collect(ROOT / "build/not-required", {}, ROOT / "build")

    def test_physical_constraints_and_power(self):
        for path, value in ((("config", "CLOCK_PERIOD"), 25), (("resolved", "RUN_LVS"), 1),
                            (("resolved", "MAX_FANOUT_CONSTRAINT"), 9), (("resolved", "RUN_LINTER"), True),
                            (("resolved", "PDK"), "other"), (("native", "added_buffers"), 8),
                            (("native", "connections"), []), (("repair", "pin_buffers.tcl"), "x"),
                            (("files", "sdc"), "2"*64), (("steps",), [38, 39, 41]),
                            (("expected_buffers",), True), (("buffers",), []), (("diodes",), 0),
                            (("diodes",), 2), (("antennas", "global"), [])):
            data = physical_fixture()
            item = data
            for key in path[:-1]:
                item = item[key]
            item[path[-1]] = value
            with self.subTest(field=path), self.assertRaises(ValueError):
                audit.assess_physical("seven", data)
        data = physical_fixture()
        data["power"]["openroad-irdropreport"].append("[ERROR PSM-0069] disconnected")
        with self.assertRaisesRegex(ValueError, "rail"):
            audit.assess_physical("seven", data)

    def test_pin_report_cannot_be_replaced_by_aggregate_zeros(self):
        data = physical_fixture()
        raw = json.loads(data["metrics"])
        for name in raw:
            if name.startswith("design__max_fanout_violation__count"):
                raw[name] = 0
        data["metrics"] = json.dumps(raw)
        with self.assertRaisesRegex(ValueError, "report and metrics"):
            audit.assess_physical("seven", data)
        data = physical_fixture()
        data["fanout"]["wrong"] = data["fanout"].pop("_5557_")
        with self.assertRaisesRegex(ValueError, "fanout"):
            audit.assess_physical("seven", data)

    def test_missing_attempts_are_fatal(self):
        with self.assertRaisesRegex(ValueError, "route attempts"):
            audit.replay_audit(audit.E92)

    def test_spi_windows_and_only_the_applicable_rate_jobs(self):
        for key, expected_widths, rate_edges in ((audit.SEVEN, [15, 16], 388788),
                                                 (audit.EXTENDED, list(range(7, 67)), 1996414)):
            data = logic_fixture(key, self.resident, self.rate)
            row = audit.verify_logic(key, data, self.resident, self.rate)
            self.assertEqual(row["spi_comparison"]["fixed_ticks_delivered"], expected_widths)
            self.assertEqual(row["gate_edges"], {"resident": 865356, "rate": rate_edges})

    def test_reject_missing_and_mixed_proof_or_replay(self):
        good = logic_fixture(audit.EXTENDED, self.resident, self.rate)
        for path, value in ((("equivalence", "actual", "netlist_sha256"), "c"*64),
                            (("equivalence", "control", "netlist_sha256"), "a"*64),
                            (("equivalence", "control", "equiv_cells_unproven"), 0),
                            (("equivalence", "mutation"), "untouched"),
                            (("aliases", "mutant"), ["other"]), (("solver", "routed"), "PASS"),
                            (("solver", "mutant"), "ERROR"), (("observations", "council_gates"), {}),
                            (("replay", "engine"), "x"), (("replay", "netlist"), "c"*64),
                            (("replay", "rate_result"), "x"), (("replay", "cell_sha256"), {}),
                            (("replay", "comparison", "cases"), 330),
                            (("replay", "checked", "rate", "slots"), 0),
                            (("replay", "checked", "resident", "spi"), 487881),
                            (("logs", "spi"), ["PIN_EDGES=487882"]*2), (("logs", "delayed"), [])):
            data = deepcopy(good)
            item = data
            for key in path[:-1]:
                item = item[key]
            item[path[-1]] = value
            with self.subTest(field=path), self.assertRaises(ValueError):
                audit.verify_logic(audit.EXTENDED, data, self.resident, self.rate)


if __name__ == "__main__":
    unittest.main()
