# SPDX-License-Identifier: Apache-2.0
"""A3 proof coverage, drive and receipt checks independent of the solvers."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.choice_formal import cases, directed, run, stage, witness
from tools.assembler import json_bytes


class ChoiceFormal(unittest.TestCase):
    def test_full_state_and_original_storage(self):
        a2, a3 = stage.a2.sources("seven"), stage.a3.sources()
        self.assertEqual({k for k in a2 if a2[k] != a3[k]}, {stage.ENGINE, stage.TOP})
        self.assertEqual(a2[stage.TOP].replace(b"8'ha2", b"8'ha3"), a3[stage.TOP])
        for files in (a2, a3):
            raw = files[stage.ENGINE]
            wrapped = stage.instruments(raw)
            self.assertIn(b"output wire [127:0] f_q, f_d", wrapped)
            self.assertIn(b"output wire [135:0] f_ports", wrapped)
            with self.assertRaises(ValueError):
                stage.instruments(raw.replace(b"pc <= pc_next;", b"pc <= 0;"))
        top = stage.integrated().files
        for key, data in stage.dense.vendor().items():
            self.assertEqual(top[key], data)
        self.assertEqual(top[stage.dense.STORE], a3[stage.dense.STORE])
        self.assertIn(b"memory[F_ADDR]", stage.integrated(True).files[stage.dense.CORE])

    def test_public_upload_and_expiry(self):
        t = cases.public()
        blob, bank = bytearray(1024), 0
        for edge in t.drives:
            ui, data = (edge >> 8) & 255, edge & 255
            if ui == 0xe5:
                bank = data
            elif 0xc0 <= ui <= 0xdf:
                blob[bank*32 + ui-0xc0] = data
            elif ui == 0xe0:
                break
        self.assertEqual(data, 23)
        words = [int.from_bytes(blob[4*q:4*q+4], "little") for q in range(data)]
        self.assertEqual(words, cases.PROGRAM)
        start, last = (t.labels[key] for key in ("live", "expiry"))
        word = words[20]
        self.assertEqual((word >> 24, word & 255), (0xff, 255))
        enabled = [i for i in range(start, last+1) if t.drives[i] & (1 << 16)]
        self.assertEqual(len(enabled), 2*((word & 255)+1))
        self.assertEqual(enabled[-1] - enabled[-2], 3)
        for age, tick in enumerate(enabled[1:], 1):
            self.assertEqual(t.checks[tick]["wait_left"], 512-age)
            self.assertEqual(t.checks[tick]["sampled_inputs"], t.drives[tick-2] & 255)
            self.assertEqual(t.checks[tick]["prefetch_pc"], 22 if tick == last else 20)
        self.assertEqual([t.drives[j-2] & 128 for j in enabled].count(128), 2)
        self.assertEqual((words[22] & 255, (words[22] >> 16) & 255), (0, 255))
        self.assertEqual(t.labels["guard"], last+3)

    def test_deadline_wrap(self):
        # The longest interval remains shorter than the monitor modulus.
        for d in range(256):
            count = 2*(d+1)
            for first in (0, 777, 1023):
                deadline = (first + count - 1) % 1024
                for age in range(1, count):
                    now = (first + age) % 1024
                    self.assertEqual((deadline - now + 1) % 1024, count-age)
                    self.assertEqual(now == deadline, age == count-1)

    def test_faults_keep_stimulus(self):
        for name, change in directed.MUTATIONS.items():
            reference = cases.public() if change.public else cases.independent()
            prefix = directed.trial(name)
            tick = reference.labels[change.label]
            self.assertEqual(prefix.drives, reference.drives[:tick+1])
            self.assertEqual(prefix.checks[tick], reference.checks[tick])
            self.assertNotEqual(directed.directed(name).files[stage.ENGINE],
                                directed.directed("public" if change.public else "engine").files[stage.ENGINE])
            self.assertEqual(witness.projection(name)["fault"]["tick"], tick)

    def test_selected_unknown_is_an_error(self):
        t = cases.independent()
        rows = []
        for tick, stimulus in enumerate(t.drives):
            mask, expected = directed.pack(t.widths, t.checks.get(tick, {}))
            rows.append(dict(tick=f"{tick:b}", drive=f"{stimulus:b}", mask=f"{mask:b}",
                             expected=f"{expected:b}", observed=f"{expected:b}", matched="1"))
        self.assertEqual(witness.projection("engine", rows), witness.projection("engine"))
        for key, value in (("drive", "0"), ("mask", "0"), ("observed", "0"), ("matched", "0")):
            broken = deepcopy(rows)
            broken[4][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                witness.projection("engine", broken)
        with self.assertRaises(ValueError):
            witness.decode("10x1", 2)
        self.assertEqual(witness.decode("10x1", 9), 9)

    def test_compact_audit(self):
        result = run.replay_audit()
        self.assertEqual(result["status"], run.STATUS)
        self.assertEqual(len(result["tasks"]), 13)
        self.assertEqual(result["tasks"]["cover-public"]["steps"]["expiry"], 648)
        self.assertEqual(json.loads(json.dumps(result)), result)
        (ROOT / "build").mkdir(exist_ok=True)
        with TemporaryDirectory(dir=ROOT / "build") as tmp:
            path = Path(tmp) / "formal.json"
            for key, section, name, value in (
                ("solver_artifacts_sha256", "top", "model/design_smt2.smt2", "0"*64),
                ("tasks", "projection", "induction", "UNKNOWN"),
                ("tasks", "mutant-live-bus", "status", "PASS"),
                ("tasks", "cover-public", "depth", 677),
                ("inputs", "a3_sha256", stage.ENGINE, "0"*64),
            ):
                changed = deepcopy(result)
                changed[key][section][name] = value
                path.write_bytes(json_bytes(changed))
                with self.subTest(section=section), self.assertRaises(ValueError):
                    run.replay_audit(path.parent)


if __name__ == "__main__":
    unittest.main()
