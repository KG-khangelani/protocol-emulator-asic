# SPDX-License-Identifier: Apache-2.0
"""Cross-interface, first-touch and guard controls for the isolated 255-word store."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.dense_store import assembler as a, controls, firmware, model, rtl, run, workloads
from experiments.uart_training.firmware import compile_train
from tools import assembler as old
from tools.od128_sim import Od128Chip
from tools.production_sram import verify


class DenseStore(unittest.TestCase):
    def test_no_implicit_upgrade_or_program_write(self):
        v1 = compile_train("split", 6)
        for kind in rtl.IDS:
            with self.assertRaises(ValueError):
                a.assemble(v1.source, kind)
            src = v1.source.replace(old.TARGET, a.TARGETS[kind])
            image = a.assemble(src, kind)
            self.assertEqual(a.binary(image), old.program_bytes(v1.image))
            with self.assertRaises(ValueError):
                old.assemble(src)
            with self.assertRaises(ValueError):
                old.load_plan(image)
            with self.assertRaises(ValueError):
                a.load_plan(v1.image)
            for device in (Od128Chip(), model.Device("seven" if kind == "full" else "full")):
                log = []

                def record(**kw):
                    log.append(kw["ui_in"])
                    return device.tick(**kw)

                with self.assertRaisesRegex(ValueError, "identify"):
                    model.execute(record, a.load_plan(image))
                self.assertEqual(log, [0, 0x67])
        self.assertEqual((old.CAPACITY, old.TARGET), (128, "od128-sram-v1"))
        self.assertEqual(old.assemble(v1.source), v1.image)

    def test_first_touch_and_reset(self):
        for kind in rtl.IDS:
            dev = model.Device(kind)
            for lane in range(4):
                dev.tick(rst_n=0)
                for j in range(4):
                    dev.tick(ui_in=0xc0+j, uio_in=0xf7)
                dev.tick(rst_n=0, ena=lane % 2, ui_in=0xc0, uio_in=0xa5)
                dev.tick(ui_in=0xc0+lane, uio_in=0x85)
                self.assertEqual([dev.tick(ui_in=0x80+j, ena=0)["uio_out"] for j in range(4)],
                                 [0x85 if j == lane else 0 for j in range(4)])
                dev.tick(ui_in=0xe0, uio_in=1)
                self.assertTrue(dev.program_ready)
                dev.tick(ui_in=0xe5, uio_in=16)
                self.assertFalse(dev.program_ready)
                self.assertEqual(dev.tick(ui_in=0x80)["uio_out"], 0)
                dev.tick(ui_in=0xc3, uio_in=1)
                self.assertEqual((dev.error, dev.program_bank, dev.program_ready), (1, 0, 0))
                dev.tick(ui_in=0xe0, uio_in=1)
                self.assertFalse(dev.program_ready)
                self.assertEqual(dev.read_runtime_register(8), 1)
                self.assertEqual(dev.read_runtime_register(9), 1)

    def test_generate_over_capacity_and_reserved_isa(self):
        single = firmware.source("full", ["SHIFT_STEP tx=0 rx=1 order=lsb", "HALT"])
        image = a.assemble(single, "full")
        with self.assertRaisesRegex(ValueError, "A2 excludes"):
            a.assemble(single.replace("dense255-a1", "dense255-a2"), "seven")
        masked = deepcopy(image)
        masked.update(target="dense255-a2", interface_id=0xa2, instructions=[])
        with self.assertRaisesRegex(ValueError, "A2 excludes"):
            a.binary(masked)
        for kind in rtl.IDS:
            with self.assertRaisesRegex(ValueError, "exceeds 255"):
                a.assemble(firmware.source(kind, ["HALT"]*256), kind)
            with self.assertRaisesRegex(ValueError, "exceeds 255"):
                a.assemble(firmware.train(kind, 11) if kind == "seven" else
                           firmware.staircase(kind)+"HALT\n", kind)
            with self.assertRaises(ValueError):
                a.assemble(firmware.source(kind, ["WAIT_PIN pin=1 level=0 timeout=0 on_timeout=255"]
                                           + ["HALT"]*254), kind)

    def test_compaction_writes_even_all_zero_words(self):
        for kind in rtl.IDS:
            src = firmware.source(kind, ["SET mask=0 oe=0 value=0"]*254+["HALT"])
            image = a.assemble(src, kind)
            plan = a.load_plan(image)
            writes = [s for s in plan["steps"] if s["action"] == "write_byte"]
            self.assertEqual(len(writes), 255)
            self.assertEqual(writes[-1]["ui_in"], 0xdb)
            self.assertEqual(writes[-1]["uio_in"], 0x80)
            self.assertEqual(len([s for s in plan["steps"] if s["action"] == "read_byte_after_edge"]), 1020)
            self.assertEqual(len(a.load_plan(image, compact=False)["steps"])-len(plan["steps"]), 765)
            dev = model.Device(kind)
            dev.load_program(image)
            self.assertEqual(dev.program, a.binary(image))
            for _ in range(255):
                last = dev.tick()
            self.assertEqual((last["uo_out"], dev.read_runtime_register(6)), (190, 254))

    def test_readback_failure_prevents_execution(self):
        img = a.assemble(firmware.staircase("full"), "full")
        plan = a.load_plan(img)
        dev = model.Device("full")
        for s in plan["steps"]:
            if s["action"] == "read_byte_after_edge":
                s["expected"]["uio_out"] ^= 1
                break
        with self.assertRaisesRegex(ValueError, "read_byte_after_edge"):
            model.execute(dev.tick, plan)
        self.assertFalse(dev.program_ready)
        self.assertEqual(dev.tick()["uio_oe"], 0)

    def test_bad_metadata_cannot_be_loaded(self):
        for field, value in (("byte_order", "big"), ("word_bytes", 3), ("capacity_words", 128),
                             ("binary_sha256", "0"*64), ("schema", old.SCHEMA), ("target", old.TARGET),
                             ("words", []), ("words", ["z"*8]), ("words", ["00"])):
            image = a.assemble(firmware.source("full", ["HALT"]), "full")
            image[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                a.load_plan(image)
        for key in ("TX0", "TX1", "TX2"):
            image = a.assemble(firmware.source("full", ["HALT"]), "full")
            image["payloads"][key] = 256
            with self.assertRaises(ValueError):
                a.load_plan(image)

    def test_two_cores_and_immutable_sources(self):
        before = verify()
        full, seven = (rtl.sources(k) for k in rtl.IDS)
        self.assertEqual({n for n, v in full.items() if v != seven[n]}, {"m1_engine.v", "project.v"})
        self.assertEqual(set(n for n, v in full.items() if sha256(v).hexdigest() != before["source_sha256"][n]),
                         {"m1_program_store.v", "project.v"})
        with self.assertRaises(ValueError):
            rtl.sources("v1")
        self.assertEqual(verify(), before)

    def test_lower_and_upper_halves(self):
        for kind in rtl.IDS:
            tr = model.Trace(kind)
            self.assertEqual(workloads.stairs(tr, workloads.targets(kind)["stairs"])["words_executed"], 255)
            faults = workloads.boundaries(tr)
            self.assertEqual(faults["fall"], {"pc": 255, "state": 3})
            self.assertEqual(faults["bad_skip"], {"pc": 254, "state": 3})
            self.assertEqual(faults["last_jump"], {"pc": 1, "state": 2})
            self.assertEqual(faults["manual"]["state"], 0 if kind == "full" else 3)
            self.assertEqual(faults["burst"]["state"], 1 if kind == "full" else 3)

    def test_all_mutation_signatures(self):
        cases = {"stale": (7, 51), "alias": (146, 128), "unlock": (3, 32), "shadow": (51, 4)}
        self.assertEqual(set(cases), set(controls.CHANGES))
        for name, values in cases.items():
            tr, receipt = controls.experiment(name)
            self.assertEqual((receipt["offset"], receipt["wrong"]), values)
            self.assertNotEqual(receipt["expected"], receipt["got"])
            self.assertEqual(tr.records[-8:].hex(), receipt["expected"])

    def test_replay_public_records(self):
        record = run.replay_audit()
        for kind, row in record["model"].items():
            self.assertEqual(row["trace"]["edges"], run.EDGES[kind])
            self.assertEqual(row["invalid"]["total"], 735)
            self.assertEqual(row["memory"]["first_touch_positions"], 1020)
            self.assertEqual(row["legacy"]["edges"], 35350)
            for backend in ("icarus", "verilator"):
                self.assertEqual(record["digital"][kind]["backends"][backend]["store"], run.EDGES[kind])
        self.assertEqual(record["foundations"]["sharp_13"]["required"], 273)
        self.assertEqual(record, json.loads((run.EVIDENCE / "result.json").read_bytes()))


if __name__ == "__main__":
    unittest.main()
