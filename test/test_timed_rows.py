# SPDX-License-Identifier: Apache-2.0
"""Independent B1 encoding, host, pin and transition checks."""
from hashlib import sha256
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.dense_store import assembler as dense
from experiments.timed_choice import assembler as choice
from experiments.timed_rows import assembler, controls, model, proof, rtl, synthesis, workloads
from tools import assembler as old


class TimedRows(unittest.TestCase):
    def test_direct_encoding(self):
        p = workloads.image("AT clocks=65536 pin=6 yes=last no=0",
                            "UNTIL pin=3 level=1 clocks=512",
                            "WATCH pin=7 level=1 veto=2 block=0 mode=dwell clocks=128 no=0",
                            "PORT oe=254 value=84", "last: HALT")
        self.assertEqual(p["words"], ["0400c3ff", "02026dff", "0300f55f", "04fe1f54", "04041e00"])
        self.assertEqual(p["schedule"]["reachable_superset"], [0, 4])
        self.assertEqual(p["instructions"][0]["spacing_edges"], {"min": 65536, "max": 65536})
        self.assertIn("unreachable", p["warnings"][-1])
        self.assertEqual(assembler.binary(p)[:4], bytes.fromhex("ffc30004"))

    def test_loader_isolation_and_rejected_encodings(self):
        p = workloads.image("MARK mask=24", "HALT")
        for target in (0x22, 0xa1, 0xa2, 0xa3):
            with self.assertRaises(ValueError):
                assembler.load_plan({**p, "interface_id": target})
        for other in (dense.binary, choice.binary):
            with self.assertRaises(ValueError):
                other(p)
        with self.assertRaises(ValueError):
            old.assemble(".target rows255-b1\nHALT\n")
        for low in (0x0400, 0x1903, 0x1910, 0x1b01, 0x1e80, 0x3f01, 0xff000000, 0x02 << 16):
            words = [f"{low:08x}", p["words"][-1]]
            binary = b"".join(int(w, 16).to_bytes(4, "little") for w in words)
            with self.subTest(word=words[0]), self.assertRaises(ValueError):
                assembler.load_plan({**p, "words": words, "binary_sha256": sha256(binary).hexdigest()})

    def test_errors_and_final_branch(self):
        for code in ("AT clocks=0", "AT clocks=65535", "UNTIL level=0 clocks=513", "AT clocks=1 pin=8",
                     "AT clocks=2 no=2", "AT clocks=1 yes=1 to=0", "HALT pin=1", "PIN out=0 mode=open",
                     "WATCH level=0 veto=1 block=1 mode=dwell clocks=17", "REPEAT count=257", "REPEAT count=0",
                     "PORT value=1 oe=0", "PORT value=0 oe=255 no=1", "TAKE rx=1 bit=5 commit=2",
                     "SEND out=7 bit=8 slot=1 od=1", "REPEAT count=2 pin=1", "LITERAL value=-1"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                workloads.image(code, "HALT")
        with self.assertRaises(ValueError):
            workloads.image("AT clocks=1")
        with self.assertRaises(ValueError):
            workloads.image(*(["HALT"]*256))
        self.assertEqual(workloads.image("PORT value=0 oe=255 to=0")["words"], ["00ff1f00"])

    def test_countdown_translation(self):
        for short, limit, scale in ((True, 16, 8), (False, 512, 128)):
            for c in range(1, limit*scale+2):
                if c <= limit or c % scale == 0:
                    raw = assembler.duration(c, short)
                    self.assertEqual(raw, c-1 if c <= limit else limit+c//scale-1)
                else:
                    with self.assertRaises(ValueError):
                        assembler.duration(c, short)
            for c in (0, -1, True, False, 1.0, "2"):
                with self.assertRaises(ValueError):
                    assembler.duration(c, short)

    def test_watch_priority_at_all_positions(self):
        for dwell in (False, True):
            raw = 0x06079000 | int(dwell)*1024 | 2 << 7 | 0x60 | 15
            for first in range(1, 17):
                for last in (0, 4, 16, 20):
                    s = model.State()
                    for i in range(1, first+1):
                        pins = last if i == first else 16*int(dwell)
                        s, w = model.transition(s, raw, pins, (0, 0))
                        self.assertIsNone(w)
                    fail = (last & 4) or (dwell and not last & 16)
                    success = bool(last & 16) and (not dwell or first == 16)
                    expect = 7 if fail else 6 if success else 7 if first == 16 else 0
                    self.assertEqual((s.pc, s.left), (expect, 0 if expect else 16-first))

    def test_arbitrary_order_capture_keeps_unwritten_bits(self):
        rng = random.Random(52)
        for value in range(256):
            s = model.State(scratch=value ^ 255)
            order = list(range(8))
            rng.shuffle(order)
            for i, bit in enumerate(order):
                pin = rng.randrange(8)
                raw = 0x01011b00 | pin << 5 | bit << 2 | 2*int(i == 7)
                pins = (value >> bit & 1) << pin
                self.assertEqual(model.transition(s, raw, pins, (0, 0), enable=False), (s, None))
                s, w = model.transition(s, raw, pins, (0, 0))
                self.assertEqual(w, value if i == 7 else None)
            self.assertEqual(s.scratch, value)

    def test_fault_and_halt_priority(self):
        original = model.State(230, 1, 1, 17, 51, 191)
        for valid, raw in ((True, 0x1e01), (True, 0x1b01), (False, 0x1b02)):
            state, write = model.transition(original, raw, 255, (0, 0), valid=valid)
            self.assertEqual((state, write), (model.State(230, 3, scratch=191), None))
        for code in (2, 3):
            s = original._replace(mode=code)
            self.assertEqual(model.transition(s, 0x1b02, 255, (0, 0)), (s, None))
            self.assertEqual(model.transition(s, 0x1b02, 255, (0, 0), enable=False, reset=True),
                             (model.State(), None))

    def test_distinct_synthesis_and_mutants(self):
        generated = rtl.sources()
        self.assertEqual(len(generated), 5)
        self.assertNotIn(b"loop_active_status", generated["project.v"])
        self.assertNotEqual(synthesis.first(), generated["m1_engine.v"])
        self.assertEqual(set(proof.run()), {"transition", "top", "memory"})
        seen = set()
        for name in controls.CHANGES:
            row = controls.run(name)
            self.assertNotEqual(row["expected"], row["got"])
            seen.add(row["altered_engine_sha256"])
        self.assertEqual(len(seen), 6)


if __name__ == "__main__":
    unittest.main()
