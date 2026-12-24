# SPDX-License-Identifier: Apache-2.0
"""G58: byte lifetimes, exact deadlines, broken programs and the retained receipt."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.payload_exchange import certificate, firmware, pairs, peer, run, workloads
from experiments.staged_rows import model
from experiments.timed_rows import assembler as b1

LATE = ("store_a: STAGE rx=0 bit=0 commit=0 pin=2", "store_a: TAKE rx=0 bit=0 commit=0 pin=2")
LOST = ("store_b: STAGE rx=0", "store_b: TAKE rx=0")
EAGER = ("turn: AT pin=2 clocks=1 yes=ready", "turn: STAGE rx=0 bit=0 commit=0 pin=2 yes=ready")


class Lifetimes(unittest.TestCase):
    def test_every_path(self):
        self.assertEqual({p["rows"] for p in certificate.programs().values()}, {102})

    def test_broken_programs_are_rejected(self):
        skipped = ("TAKE rx=7 bit=3 commit=0", "TAKE rx=7 bit=2 commit=0")
        foreign = ("read4: TAKE rx=1 bit=4", "read4: TAKE rx=7 bit=4")
        shortcut = ("level=1 clocks=65536 yes=listen no=high", "level=1 clocks=65536 yes=ready no=high")
        for change, reason in ((LATE, "foreign"), (LOST, "foreign"), (EAGER, "foreign"), (skipped, "partial"),
                               (foreign, "partial|foreign"), (shortcut, "foreign|old")):
            with self.subTest(change=change[0]), self.assertRaisesRegex(Exception, reason):
                certificate.image(workloads.edit(16, change))

    def test_b1_cannot_load_it(self):
        with self.assertRaises(ValueError):
            b1.binary(firmware.assemble().image)


class Exchange(unittest.TestCase):
    def test_model_campaigns(self):
        t = model.Trace()
        self.assertEqual(workloads.cuts(t, 16)["cuts"], 360)
        self.assertEqual(workloads.retries(t, 16, 8), {"rejected": 8})
        self.assertEqual(set(workloads.controls(t)), {"right", "template", "echo", "eager"})
        faults = workloads.faults(t, 16)
        self.assertEqual(faults["stuck_halves"], [20, 20])

    def test_peer_detects_one_clock(self):
        for text, late in ((("release: PORT oe=112 value=80", "release: AT clocks=1\nPORT oe=112 value=80"), "SPI"),
                           (("quiet: PORT oe=112 value=64", "quiet: AT clocks=1\nPORT oe=112 value=64"),
                            "turnaround")):
            t = model.Trace()
            workloads.fresh(t, "late", 16, workloads.edit(16, text))
            with self.subTest(late=late), self.assertRaisesRegex(Exception, late):
                workloads.service(t, 0x96, 0xa5, 16)

    def test_offer_limits(self):
        self.assertEqual(peer.limits(16), (152, 164, 235, 81))
        self.assertEqual(peer.limits(434), (4123, 4340, 4359, 234))
        with self.assertRaises(Exception):
            peer.offer(model.Trace(), 1, 16, 163)

    def test_pair_counts(self):
        self.assertEqual(pairs.count(16)["services"], 131072)
        self.assertEqual(pairs.count(434)["requests"], 131072)


class Receipt(unittest.TestCase):
    def test_archive(self):
        self.assertEqual(run.replay_audit()["status"], "PASS_PAYLOAD_EXCHANGE_RTL")


if __name__ == "__main__":
    unittest.main()
