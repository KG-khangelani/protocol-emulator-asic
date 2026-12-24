# SPDX-License-Identifier: Apache-2.0
"""Physical comparisons fail on absent, inconsistent and negative measurements."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.routed_pareto import audit_routes, quality, repair, write_report


def metrics():
    raw = dict.fromkeys(quality.COUNTS.values(), 0)
    raw["klayout__drc_error__count"] = 0
    for name in quality.CORNER_COUNTS.values():
        raw[name] = 0
        for corner in quality.CORNERS:
            raw[f"{name}__corner:{corner}"] = 0
    for kind in ("setup", "hold"):
        for corner in quality.CORNERS:
            raw[f"timing__{kind}__ws__corner:{corner}"] = 0.1
    return raw


class RoutedChecks(unittest.TestCase):
    def test_every_required_input_is_observed(self):
        raw = metrics()
        self.assertEqual(quality.quality(raw)["status"], "PASS_MEASURED_CHECKS")
        for key in raw:
            bad = dict(raw)
            del bad[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                quality.quality(bad)

    def test_invalid_counts_are_not_zero(self):
        for value in (None, -1, False, True, .25, "0", float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                quality.quality(dict(metrics(), route__drc_errors=value))

    def test_electrical_timing_and_layout_failures(self):
        for key in quality.CORNER_COUNTS.values():
            raw = dict(metrics(), **{key: 1})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "aggregate"):
                quality.quality(raw)
            raw[key + "__corner:" + quality.CORNERS[2]] = 1
            self.assertEqual(quality.quality(raw)["status"], "FAIL_MEASURED_CHECKS")
        for name in (*quality.COUNTS.values(), "klayout__drc_error__count", "magic__drc_error__count"):
            self.assertEqual(quality.quality(dict(metrics(), **{name: 1}))["status"], "FAIL_MEASURED_CHECKS")
        raw = metrics()
        raw["timing__hold__ws__corner:" + quality.CORNERS[0]] = -0.00001
        self.assertEqual(quality.quality(raw)["status"], "FAIL_MEASURED_CHECKS")

    def test_malformed_or_missing_pin_rows(self):
        required = dict(slew=0, cap=1, fanout=1)
        report = ("max fanout\nu/X 8 9 (VIOLATED)\nmax capacitance\n"
                  "sram/D 0.064000 0.065000 -0.001000 (VIOLATED)\n"
                  "max slew violation count 0\nmax cap violation count 1\nmax fanout violation count 1\n")
        self.assertEqual(len(quality.violations(report, required)), 2)
        for broken in (report.replace("max fanout\n", ""), report.replace("8 9", "9 8"),
                       report.replace("8 9", "8"), report.replace("0.065000", "0.077000"),
                       report.replace("max cap violation count 1", "max cap violation count 0"),
                       report.replace("(VIOLATED)", ""), report + report):
            with self.assertRaises(ValueError):
                quality.violations(broken, required)

    def test_historical_nulls_do_not_turn_into_passes(self):
        archive = json.loads(write_report.E75.read_bytes())
        report = write_report.render(archive, {})
        self.assertIn("? / ? / ?", report)
        self.assertIn("Unknown", report)
        self.assertIn("Unavailable", report)
        self.assertNotIn("PASS_MEASURED_CHECKS", report)

    def test_gate_evidence_bound_to_netlist(self):
        archive = json.loads(write_report.E75.read_bytes())
        gl = json.loads(write_report.GL.read_bytes())
        key = audit_routes.ARCHIVED[0]
        design = archive[key]
        self.assertIn("passed", write_report.describe_gl(key, design, gl))
        for name, value in (("cases_passed", 0), ("cases_passed", True), ("cases_passed", 999),
                            ("routed_netlist_sha256", "bad"), ("results", None)):
            tamper = deepcopy(gl)
            tamper["variants"][key][name] = value
            self.assertEqual(write_report.describe_gl(key, design, tamper), "Unverified")

    def test_pin_placement_is_variant_specific(self):
        self.assertIn("$index != 6", repair.pin_script())
        self.assertIn("$index != 11", repair.pin_script(wide=True))
        with self.assertRaisesRegex(ValueError, "specific"):
            repair.repair(Path("build/routed_pareto/must-not-be-created"),
                          audit_routes.ARCHIVED[0], wide=True)

    def test_retained_audit_and_mutation_rejection(self):
        data = audit_routes.E92
        current = audit_routes.replay_audit(data)
        self.assertEqual(current, json.loads((data / "result.json").read_bytes()))
        rows = current["routes"]
        self.assertEqual(rows["original"]["quality"]["worst"]["cap"], 5)
        self.assertEqual(rows["six"]["quality"]["worst"]["cap"], 1)
        self.assertEqual(rows["buffered"]["quality"]["status"], "PASS_MEASURED_CHECKS")
        self.assertEqual(rows[audit_routes.REFERENCE]["quality"]["status"], "PASS_MEASURED_CHECKS")
        self.assertEqual(rows["minimal_complete_7op"]["quality"]["worst"]["fanout"], 1)
        self.assertEqual(rows["council_non_abort_waitpin"]["quality"]["worst"]["slew"], 31)
        import gzip
        capture = json.loads(gzip.decompress((data / "buffered.json.gz").read_bytes()))
        original = json.loads(audit_routes.E91.read_bytes())["model"]["vectors"]
        for field in ("netlist_sha256", "vectors"):
            tamper = deepcopy(capture)
            tamper["replay"][field] = {}
            with self.assertRaises(ValueError):
                audit_routes.verify_logic(tamper, original)
        capture["equivalence"]["control"]["equiv_cells_unproven"] = 0
        with self.assertRaises(ValueError):
            audit_routes.verify_logic(capture, original)


if __name__ == "__main__":
    unittest.main()
