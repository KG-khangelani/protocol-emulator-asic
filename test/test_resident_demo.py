# SPDX-License-Identifier: Apache-2.0
"""Offline replay should fail on changed pins, loader artifacts or missing rows."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io import build, events
from experiments.resident_io.traces import Trace
from tools import demo_replay as player, resident_demo as pack
from tools.assembler import artifacts


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = Trace()
        programs = build.examples()
        events.run_events(t, {k: p.image for k, p in programs.items()})
        program = programs["detector"]
        cls.files = {
            "records/E0091.json": (ROOT / "evidence/E0091-resident-io/result.json").read_bytes(),
            "records/E0091-events.pins": bytes(t.records),
            "firmware/E0091-detector/program.asm": program.source.encode("ascii"),
            **{"firmware/E0091-detector/"+name: data for name, data in artifacts(program.image).items()},
        }

    def test_no_repository_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {**self.files, "__main__.py": Path(player.__file__).read_bytes(),
                     "tools/__init__.py": b"", "tools/od128_sim.py": (ROOT / "tools/od128_sim.py").read_bytes(),
                     "tools/assembler.py": (ROOT / "tools/assembler.py").read_bytes()}
            bundle = root / "demo with spaces.zip"
            bundle.write_bytes(pack.archive(files))
            self.assertEqual(bundle.read_bytes(), pack.archive(dict(reversed(list(files.items())))))
            cmd = [sys.executable, "-I", "-B", bundle.name, "--case", "detector", "--vcd", "a.vcd"]
            result = subprocess.run(cmd, cwd=root, text=True, capture_output=True, check=True, timeout=30)
            record, tail = result.stdout.splitlines()
            self.assertEqual(tail, "PASS_PUBLIC_MODEL 1 cases")
            self.assertEqual(json.loads(record), dict(case="detector", evidence="E0091", edges=7352, words=17,
                                                      acknowledged=200, alarms=100, exposures=300))
            vcd = (root / "a.vcd").read_bytes()
            self.assertEqual(vcd.count(b"\n1!\n"), 72)
            self.assertIn(b"Original edge 95184", vcd)
            self.assertIn(b"s_expose expose", vcd)
            with self.assertRaises(FileExistsError):
                player.replay(self.files.__getitem__, "detector", root / "a.vcd")
            self.assertEqual((root / "a.vcd").read_bytes(), vcd)

    def test_every_packaged_input_is_checked(self):
        for key, content in self.files.items():
            damaged = dict(self.files)
            damaged[key] = content[:-1]+bytes([content[-1] ^ 1])
            with self.subTest(file=key), self.assertRaises(ValueError):
                player.validated(damaged.__getitem__, player.TRIALS["detector"])

    def test_changing_any_output_at_one_edge_fails(self):
        trial = player.TRIALS["detector"]
        data, _ = player.validated(self.files.__getitem__, trial)
        for offset in (3, 4, 5):
            raw = bytearray(data)
            raw[6*154+offset] ^= 1
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "edge 95186"):
                player.simulate(raw, trial.first)

    def test_intervals_account_for_every_claimed_edge(self):
        self.assertEqual(sum(t.stop-t.first for t in player.TRIALS.values()), 1068186)
        self.assertEqual(player.TRIALS["text"].first, player.TRIALS["bridge"].stop)
        for t in player.TRIALS.values():
            self.assertTrue(t.first <= t.clip < t.clip+t.length <= t.stop)


if __name__ == "__main__":
    unittest.main()
