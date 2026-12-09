# SPDX-License-Identifier: Apache-2.0
"""Security-boundary tests for routed Pareto workspace handling."""
from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from experiments.routed_pareto import run_routed_pareto as routed
from experiments.silicon_characterization import analyze_v010


class RoutedParetoSecurityTests(unittest.TestCase):
    def test_documented_workspace_and_subdirectories_are_allowed(self):
        self.assertEqual(routed.resolve_work_root("build/routed_pareto"), routed.ROUTED_WORK_ROOT)
        nested = routed.ROUTED_WORK_ROOT / "comparison-2"
        self.assertEqual(routed.resolve_work_root(nested), nested)

    def test_workspace_traversal_and_absolute_escape_are_rejected(self):
        outside = routed.ROOT / "build/outside-routed-pareto"
        for candidate in ("build/routed_pareto/../../src", outside):
            with self.subTest(candidate=candidate):
                with self.assertRaisesRegex(ValueError, "work directory must be"):
                    routed.resolve_work_root(candidate)

    def test_symlinked_dedicated_root_is_rejected(self):
        with patch.object(routed, "ROUTED_WORK_ROOT", Path("/tmp") / ".." / "tmp"):
            with self.assertRaisesRegex(ValueError, "must not be a symlink"):
                routed.resolve_work_root("build/routed_pareto")

    def test_only_routed_variants_are_accepted(self):
        for variant in routed.ROUTED_VARIANTS:
            self.assertEqual(routed.validate_variant(variant), variant)
        for variant in ("../src", "/workspace", "unknown"):
            with self.subTest(variant=variant):
                with self.assertRaisesRegex(ValueError, "unknown routed variant"):
                    routed.validate_variant(variant)

    def test_variant_directory_must_match_allowlisted_name(self):
        with self.assertRaisesRegex(ValueError, "variant directory must end with"):
            routed.resolve_variant_dir(
                "minimal_complete_7op",
                routed.ROUTED_WORK_ROOT / "council_non_abort_waitpin",
            )

    def test_sta_workspace_paths_are_literal_tcl_words(self):
        directory = 'build/a b/[set injected 1]/$env(HOME)/}";\\\n'
        escaped = r'build/a b/\[set injected 1]/\$env(HOME)/}\";\\\n'
        corner, info = next(iter(analyze_v010.CORNERS.items()))
        script = analyze_v010.build_sta_tcl(
            directory + "nl", directory + "spef", directory + "sdc", corner, info,
        )
        for command, suffix in (("read_verilog", "nl"), ("read_spef", "spef"), ("read_sdc", "sdc")):
            self.assertIn(f'{command} "/workspace/{escaped}{suffix}"', script.splitlines())

    def test_sta_startup_filename_excludes_workspace(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(analyze_v010, "ROOT", Path(tmp).resolve()):
            work = Path(tmp) / "[set injected 1]"
            with patch.object(subprocess, "run", side_effect=OSError("stop before Docker")) as run:
                with self.assertRaisesRegex(OSError, "stop before Docker"):
                    analyze_v010.analyze_design("test", work, work, work, work, None, work, {})
            command = run.call_args.args[0]
            self.assertEqual(command[command.index("--workdir") + 1], f"/workspace/{work.name}")
            corner = next(iter(analyze_v010.CORNERS))
            self.assertEqual(command[-4:], ["sta", "-no_init", "-exit", f"sta_{corner}.tcl"])

    def test_container_commands_do_not_invoke_a_shell(self):
        completed = subprocess.CompletedProcess([], 0, stdout="ok", stderr="")
        untrusted_arg = "/workspace/build/routed_pareto/$(touch injected)/helper.py"
        with patch.object(analyze_v010.subprocess, "run", return_value=completed) as run:
            self.assertEqual(
                analyze_v010.docker_run_librelane(["python3", untrusted_arg]),
                "ok",
            )
        command = run.call_args.args[0]
        self.assertNotIn("bash", command)
        self.assertNotIn("-lc", command)
        self.assertEqual(command[-2:], ["python3", untrusted_arg])


if __name__ == "__main__":
    unittest.main()
