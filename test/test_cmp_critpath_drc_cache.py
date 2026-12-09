# SPDX-License-Identifier: Apache-2.0
"""Check that foundry-signoff caches remain bound to their GDS inputs."""
import json
from pathlib import Path
import tempfile
import unittest

from experiments.foundry_signoff import run_cmp_critpath_drc as signoff


class FoundrySignoffCacheTests(unittest.TestCase):
    def test_cmp_cache_requires_matching_gds_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "cmp.json"
            original = {"schema": 1, "gds_sha256": "a" * 64}
            cache_path.write_text(json.dumps({"layers": []}), encoding="utf-8")
            self.assertIsNone(signoff._load_bound_json(cache_path, original))

            cache_path.write_text(
                json.dumps({"cache_identity": original, "layers": []}), encoding="utf-8"
            )

            self.assertIsNotNone(signoff._load_bound_json(cache_path, original))
            altered = {"schema": 1, "gds_sha256": "b" * 64}
            self.assertIsNone(signoff._load_bound_json(cache_path, altered))

    def test_drc_cache_requires_bound_report_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = Path(directory) / "report.lyrdb"
            report_path.write_bytes(b"clean report")
            identity = signoff._drc_cache_identity("a" * 64)
            self.assertIsNone(signoff._load_drc_cache(report_path, identity))

            metadata = {
                "cache_identity": identity,
                "report_sha256": signoff._sha256(report_path),
                "returncode": 0,
                "runtime_s": 1.0,
                "source": "focused-test",
            }
            signoff._drc_cache_metadata_path(report_path).write_text(
                json.dumps(metadata), encoding="utf-8"
            )

            self.assertEqual(signoff._load_drc_cache(report_path, identity), metadata)
            report_path.write_bytes(b"replaced report")
            self.assertIsNone(signoff._load_drc_cache(report_path, identity))

    def test_drc_cache_rejects_altered_gds_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = Path(directory) / "report.lyrdb"
            report_path.write_bytes(b"clean report")
            original = signoff._drc_cache_identity("a" * 64)
            metadata = {
                "cache_identity": original,
                "report_sha256": signoff._sha256(report_path),
                "returncode": 0,
                "runtime_s": 1.0,
                "source": "focused-test",
            }
            signoff._drc_cache_metadata_path(report_path).write_text(
                json.dumps(metadata), encoding="utf-8"
            )

            altered = signoff._drc_cache_identity("b" * 64)
            self.assertIsNone(signoff._load_drc_cache(report_path, altered))


if __name__ == "__main__":
    unittest.main()
