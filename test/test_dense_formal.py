# SPDX-License-Identifier: Apache-2.0
"""Host checks for the formal witness, negative controls and compact audit."""
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.dense_formal import reach, run, stage, witness
from tools.assembler import json_bytes


class DenseFormal(unittest.TestCase):
    def test_observer_preserves_array_and_width(self):
        files = stage.observe()
        self.assertIn(b"assign F_WORD = memory[F_ADDR];", files[stage.CORE])
        self.assertIn(b".F_ADDR(f_index)", files[stage.STORE])
        self.assertEqual(files[stage.STORE].count(b"assume ("), 1)
        self.assertIn(b"(* anyconst *) reg [7:0] f_index;", files[stage.STORE])
        for kind in ("full", "seven"):
            public = stage.integrated(kind)
            for name, raw in stage.vendor().items():
                self.assertEqual(public[name], raw)
            self.assertEqual(public[stage.STORE], stage.sources()[stage.STORE])
            self.assertEqual(public["project.v"].count(b"assume ("), 1)
            self.assertNotIn(b"assume (", public["m1_engine.v"])
        for mutation in reach.MUTANTS:
            with self.subTest(mutation):
                changed = reach.directed(mutant=mutation).files
                self.assertEqual([n for n, v in stage.sources().items() if v != changed[n]],
                                 [stage.STORE])

    def test_directed_bytes_with_poisoned_sram(self):
        # Independent byte-level walk. All physical bytes start dirty.
        ram = bytearray([0xA6] * 1024)
        reached = []
        seq = reach.sequence()
        previous = None
        for tick, sample in enumerate(seq):
            ui, value = sample.ui, sample.data
            if not sample.rst:
                count = bank = length = error = 0
                continue
            i = 8 * bank + (ui % 32) // 4
            if sample.check and ui >= 128:
                if ui < 160:
                    self.assertEqual(ui, previous)
                    got = ram[i*4 + ui%4] if i < count else 0
                else:
                    got = {0xA0: length, 0xA5: bank, 0xA8: count, 0xA9: error}[ui]
                self.assertEqual(got, sample.want, sample.check)
            if sample.check == "entry":
                self.assertEqual((bank, length, count, error), (0, 255, 255, 0))
                self.assertEqual(ram[:4], bytes.fromhex("0000fec5"))
                self.assertEqual(ram[1016:1020], bytes.fromhex("00006a00"))
                self.assertEqual(seq[tick-2].data % 2, 0)
            previous = ui
            if not sample.ena or ui < 192 or error:
                continue
            if ui == 0xE5 and value < 32:
                bank, length = value, 0
            elif ui == 0xE0 and 1 <= value <= count:
                bank, length = 0, value
            elif ui < 224 and i <= count and i < 255:
                if i == count:
                    count += 1
                    reached.append(i)
                    ram[4*i:4*i + 4] = bytes(4)
                ram[4*i + ui%4] = value
            else:
                error, bank, length = 1, 0, 0
        self.assertEqual(reached, [0, *range(255)])
        self.assertEqual(ram[1020:], bytes([0xA6] * 4))

    def test_vcd_projection_rejects_wrong_or_missing_pins(self):
        rows = []
        for tick, s in enumerate(reach.schedule("stale")):
            rows.append(dict(tick=tick, rst_n=s.rst, ena=s.ena, ui_in=s.ui, uio_in=s.data,
                             item=s.pack(), expected=s.want, matched=int(tick != 5),
                             uio_oe=0 if s.ui & 64 else 255, uio_out=90, observed=90))
        self.assertEqual(witness.probe("stale", rows)["checks"], [[5, "warm-low", 0, 90]])
        for tick, key, bad in ((5, "uio_out", 0), (5, "observed", None), (5, "uio_oe", 0),
                               (2, "rst_n", 1), (1, "uio_in", 0), (1, "matched", 0)):
            broken = deepcopy(rows)
            broken[tick][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                witness.probe("stale", broken)
        with self.assertRaises(ValueError):
            witness.probe("stale", rows[:-1])

    def test_replay_audit(self):
        result = run.replay_audit()
        self.assertEqual(result["status"], run.STATUS)
        self.assertEqual(result["public"]["execution"], [
            [322, 0, 0, 0xC5FE0000, 1], [323, 254, 0, 0x006A0000, 1],
            [324, 254, 0, 0x006A0000, 1], [325, 255, 0, 0, 0],
            [326, 255, 3, 0, 0], [327, 255, 3, 0, 0]])
        self.assertEqual(len(result["public"]["checks"]), 38)
        self.assertEqual([result["tasks"]["mutant-" + m]["discrepancy"] for m in reach.MUTANTS],
                         [[5, "warm-low", 0, 90], [309, "low-after-high", 0, 153],
                          [330, "no-wrap", 255, 0], [325, "fallthrough", 255, 254]])
        scratch = ROOT / "build"
        scratch.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=scratch) as tmp:
            path = Path(tmp) / "formal.json"
            for task, field, change in (("store", "induction", "UNKNOWN"),
                                        ("prefetch-seven", "staged_sha256", "f" * 64),
                                        ("reach-full", "step", 357),
                                        ("mutant-guard", "status", "PASS")):
                bad = deepcopy(result)
                bad["tasks"][task][field] = change
                path.write_bytes(json_bytes(bad))
                with self.subTest(task=task), self.assertRaises(ValueError):
                    run.replay_audit(path.parent)


if __name__ == "__main__":
    unittest.main()
