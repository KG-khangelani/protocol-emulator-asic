# SPDX-License-Identifier: Apache-2.0
"""Deterministic offline tests for tools/check_upstream_drift.py."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/check_upstream_drift.py"
LOCK = ROOT / "tools/workbench/toolchain.lock.json"


class UpstreamCanaryTest(unittest.TestCase):
    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_defaults_to_active_8x4_and_reports_current(self):
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        expected = lock["official_cmos5l_8x4"]["outer_action_commit"]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "result.json"
            proc = self._run("--output", str(out), "--observed-commit", expected)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            result = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(result["lock_key"], "official_cmos5l_8x4")
            self.assertEqual(result["upstream_ref"], "tags/ttihp27a")
            self.assertEqual(result["state"], "CURRENT")
            self.assertFalse(result["acceptance_environment_changed"])

    def test_reports_drift_without_mutating_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "result.json"
            drifted = "a" * 40
            proc = self._run("--output", str(out), "--observed-commit", drifted)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            result = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(result["state"], "DRIFT")
            self.assertEqual(result["observed_commit"], drifted)
            self.assertFalse(result["acceptance_environment_changed"])

    def test_rejects_malformed_observed_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "result.json"
            proc = self._run("--output", str(out), "--observed-commit", "not-a-sha")
            self.assertEqual(proc.returncode, 2)
            result = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(result["state"], "ERROR")


if __name__ == "__main__":
    unittest.main()
