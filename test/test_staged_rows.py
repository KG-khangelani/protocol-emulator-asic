# SPDX-License-Identifier: Apache-2.0
"""B2 is a strict extension of the generated row encoding on a separately identified device."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from random import Random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.staged_rows import assembler, controls, model, proof, rtl, workloads
from experiments.timed_rows import assembler as b1, model as old
from tools.assembler import AssemblyError


class Staging(unittest.TestCase):
    def test_encoding_and_cross_load(self):
        p = workloads.image("LITERAL value=84", "STAGE rx=0 bit=0 commit=1",
                            "SEND out=3 bit=0 slot=0 od=0", "HALT", idle=1)
        self.assertEqual(p["words"], ["01011d54", "02021b03", "03031a60", "03031e00"])
        self.assertEqual((p["target"], p["interface_id"]), ("rows255-b2", 178))
        self.assertEqual(assembler.load_plan(p)["steps"][1]["expected"]["uo_out"], 178)
        self.assertEqual(assembler.binary(p)[4:8], bytes((3, 27, 2, 2)))
        with self.assertRaises(ValueError):
            b1.binary(p)
        with self.assertRaises(AssemblyError):
            b1.assemble(".target rows255-b1\nSTAGE rx=2 bit=1 commit=1\nHALT\n")
        with self.assertRaises(ValueError):
            old.Device().load_program(p)
        with self.assertRaises(ValueError):
            model.Device().load_program(workloads.base.image("HALT"))
        for text in ("STAGE rx=8 bit=0 commit=1", "STAGE rx=0 bit=8 commit=0",
                     "STAGE rx=0 bit=1 commit=2", "STAGE rx=1 commit=0", "STAGE slot=0 bit=0 commit=0"):
            with self.subTest(text=text), self.assertRaises(AssemblyError):
                workloads.image(text, "HALT")

    def test_arbitrary_words_and_controls(self):
        rng = Random(0xb250)
        count = 0
        for low in range(65536):
            s = model.State(rng.randrange(255), rng.randrange(4), rng.randrange(65536), 155,
                            223, rng.randrange(256))
            word = (rng.getrandbits(16) << 16) | low
            pins, tx = rng.randrange(256), (rng.randrange(256), rng.randrange(256))
            flags = dict(valid=rng.randrange(4) > 0, enable=rng.randrange(4) > 0, reset=rng.randrange(8) == 0)
            staged = assembler.valid(word) and not b1.valid(word)
            count += staged
            ref = old.transition(s, word & ~int(staged), pins, tx, **flags)
            future, rx, payload = model.transition(s, word, pins, tx, **flags)
            self.assertEqual((future, rx), ref)
            copied = s.mode < 2 and staged and flags["enable"] and flags["valid"] and not flags["reset"]
            self.assertEqual(payload, s.scratch if copied else None)
        self.assertEqual(count, 1024)

    def test_old_and_new_data_lifetimes(self):
        t = model.Trace()
        self.assertEqual(workloads.lanes(t), 128)
        self.assertEqual(workloads.pipeline(t)["stages"], 512)
        cases = workloads.precedence(t)
        self.assertEqual(cases["run"], [2, 84, 105, 85, 1])
        self.assertEqual(cases["override"], [0, 42, 105, 0, 0])
        self.assertEqual(cases["off"], [1, 150, 105, 0, 0])
        for name in controls.CHANGES:
            d = controls.run(name)
            self.assertNotEqual(d["got"], d["expected"])
            self.assertNotEqual(d["altered_sha256"], rtl.identities()[d["altered_file"]])

    def test_raw_stage_outside_range(self):
        p = workloads.image("STAGE rx=0 bit=0 commit=1", "HALT")
        for i in (2, 255):
            bad = deepcopy(p)
            bad["words"][0] = f"{i:02x}011b03"
            data = b"".join(int(v, 16).to_bytes(4, "little") for v in bad["words"])
            bad["binary_sha256"] = sha256(data).hexdigest()
            with self.assertRaisesRegex(ValueError, "destination"):
                assembler.binary(bad)

    def test_proofs_and_files(self):
        stages = proof.tasks()
        self.assertEqual({t.name for t in stages}, {"top", "memory", "compatible"})
        self.assertEqual(sum(proof.audit(t)["assertions"] for t in stages), 151)
        orig = rtl.base.identities()
        new = rtl.identities()
        self.assertEqual({k for k in orig if orig[k] != new[k]}, {"m1_engine.v", "project.v", "m1_data_store.v"})
        for task in stages:
            self.assertEqual(task.files["m1_engine.v"], rtl.sources()["m1_engine.v"])
            if task.name != "compatible":
                self.assertEqual(task.files["m1_data_store.v"], rtl.sources()["m1_data_store.v"])
                self.assertTrue(task.files["project.v"].startswith(rtl.sources()["project.v"].split(b"endmodule")[0]))


if __name__ == "__main__":
    unittest.main()
