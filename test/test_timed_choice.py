# SPDX-License-Identifier: Apache-2.0
"""A3 host isolation, observable timing and decisions including malformed images."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.byte_reply import firmware as aligned, sweep
from experiments.dense_store import assembler as dense
from experiments.timed_choice import assembler, firmware, model, paths, proof, rtl, workloads
from tools import assembler as v1


def branch(clocks=2, **replacements):
    keys = dict(pin=7, level=1, match=2, miss=1, clocks=clocks)
    return ".target dense255-a3\nBRANCH_AT "+" ".join(
        f"{k}={v}" for k, v in {**keys, **replacements}.items())+"\nHALT\nSET mask=3 value=2 oe=3\nHALT\n"


class Choice(unittest.TestCase):
    def test_duration_encoding_and_relocation(self):
        for wait in range(2, 513, 2):
            image = assembler.assemble(branch(wait))
            with self.subTest(wait=wait):
                self.assertEqual(int(image["words"][0], 16), 0xff010200 | (wait//2-1))
                self.assertEqual(image["instructions"][0]["spacing_edges"], {"min": wait, "max": wait})
                self.assertEqual(image["schedule"]["status"], "INPUT_DEPENDENT")
        program = assembler.assemble(branch("T", match="done", miss="done").replace(
            "BRANCH_AT", ".const T 512\nBRANCH_AT").replace("\nHALT", "\ndone: HALT", 1))
        self.assertEqual(program["words"][0], "ff0101ff")

    def test_constraints_are_enforced_before_loading(self):
        bad = [branch(c) for c in (0, 1, 3, 511, 513, 514, -2)]
        bad += [branch(pin=8), branch(level=2), branch(foo=1), branch(match=4), branch(miss=-1),
                branch().replace("pin=7 ", ""), branch().replace("level=1", "level=1 pin=1"),
                branch().replace("dense255-a3", "dense255-a2"),
                ".target dense255-a3\nSHIFT_STEP tx=0 rx=1 order=lsb\nHALT"]
        for source in bad:
            with self.subTest(source=source), self.assertRaises(ValueError):
                assembler.assemble(source)
        image = assembler.assemble(branch())
        for field, value in (("interface_id", 0xa2), ("target", "dense255-a2"), ("schema", dense.SCHEMA)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                assembler.load_plan({**image, field: value})
        image["words"][0] = "ff01ff00"
        data = b"".join(int(v, 16).to_bytes(4, "little") for v in image["words"])
        image["binary_sha256"] = sha256(data).hexdigest()
        with self.assertRaisesRegex(ValueError, "outside image"):
            assembler.load_plan(image)

    def test_original_targets_stay_isolated(self):
        for kind in dense.IDS:
            old = aligned.assemble(aligned.pressure(), kind=kind)
            with self.assertRaises(ValueError):
                assembler.load_plan(old.image)
            with self.assertRaises(ValueError):
                dense.assemble(branch().replace(rtl.TARGET, dense.TARGETS[kind]), kind)
        with self.assertRaises(ValueError):
            v1.assemble(branch().replace(rtl.TARGET, v1.TARGET))
        with self.assertRaises(ValueError):
            dense.load_plan(assembler.assemble(branch()))
        self.assertNotIn("BRANCH_AT", v1.FIELDS)
        self.assertNotIn("BRANCH_AT", v1.RESERVED)
        self.assertEqual(v1.CAPACITY, 128)

    def test_pause_and_expiry_follow_two_stage_input(self):
        tr = model.Trace()
        tr.load("probe", assembler.assemble(branch(4)))
        for pin in (0, 128, 0):
            self.assertEqual(tr.edge(pin).status, 0x60)
        # The previous high is due on this disabled decision edge. It must pass by.
        self.assertEqual(tr.edge(0, enable=False).status, 0x60)
        self.assertEqual(tr.edge(0).pc, 1)
        self.assertEqual(tr.edge().status, 0xa1)
        tr.load("success", assembler.assemble(branch(4)))
        for i in range(3):
            self.assertEqual(tr.edge(128 if i == 1 else 0).status, 0x60)
        self.assertEqual(tr.edge(0).pc, 2)
        result = tr.edge(0)
        self.assertEqual((result.value, result.oe), (2, 3))
        tr.load("cancel", assembler.assemble(branch(4)))
        tr.run([128]*3)
        self.assertEqual(tr.edge(0, ui=0xa7, enable=False).value, 0xa3)
        self.assertIsNone(tr.chip.pending)
        self.assertEqual(tr.edge().pc, 0)
        self.assertEqual(tr.edge(reset=True).status, 0)
        self.assertEqual(tr.edge(0, ui=0x67).status, 0xa3)

    def test_every_pin_and_both_polarities(self):
        for pin in range(8):
            for level in (0, 1):
                tr = model.Trace()
                tr.load("match", assembler.assemble(branch(512, pin=pin, level=level)))
                tr.run([((1-level) << pin)]*509 + [level << pin, (1-level) << pin])
                self.assertEqual(tr.edge((1-level) << pin).pc, 2)

    def test_width_witness_constant_and_irregular(self):
        rng = random.Random(31049)
        report = paths.bounds()
        self.assertEqual([v["decisions"] for v in report.values()], [83, 147, 275])
        for bits, peak in ((8, 173), (9, 237)):
            for p in (8, 16, 434, 512):
                data = firmware.assemble(firmware.pressure(bits), period=p)
                self.assertEqual(paths.evaluate(data)["words"], peak)
                for table in ((0,)*(1 << bits), (1,)*(1 << bits),
                              tuple(rng.getrandbits(1) for _ in range(1 << bits))):
                    prg = firmware.assemble(table, period=p, yes=255, no=0)
                    info = paths.evaluate(prg)
                    with self.subTest(bits=bits, period=p, high=sum(table)):
                        self.assertEqual(info["ready_step"], (bits+1)*p+p//2+2)
                        self.assertEqual(info["halves"][1], sum(table))
                        self.assertEqual(info["rom_sha256"], prg.image["binary_sha256"])
                        self.assertEqual(info["rejected"], 1 << bits)
                        self.assertLessEqual(info["words"], peak)

    def test_constraints_and_mutations(self):
        table = firmware.pressure()
        for data in ((), table[:128], table[:-1], table*2, table[:-1]+(True,), table[:-1]+(-1,)):
            with self.assertRaises(ValueError):
                firmware.assemble(data)
        for options in (dict(period=6), dict(period=13), dict(period=514), dict(yes=256), dict(no=False)):
            with self.assertRaises(ValueError):
                firmware.assemble(table, **options)
        with self.assertRaises(ValueError):
            firmware.observe(table, [(3, 16)]*8)
        with self.assertRaises(ValueError):
            firmware.observe(table, [(4, 16)]*9)
        prg = firmware.assemble(table)
        for pc, i in ((3, 27), (3, 16), (3, 0), (150, 8), (191, 16), (196, 1)):
            bad = deepcopy(prg)
            bad.image["words"][pc] = f"{int(bad.image['words'][pc], 16) ^ (1 << i):08x}"
            with self.subTest(pc=pc, bit=i), self.assertRaises(ValueError):
                paths.evaluate(bad)
        with self.assertRaisesRegex(ValueError, "center"):
            paths.evaluate(prg._replace(image=proof.rom(prg, 193)))

    def test_sweep_and_public_counterexamples(self):
        programs = workloads.suite()
        p = programs["eight"]
        result = sweep.analyze(p, paths.predict(p))
        self.assertEqual(result["off_center"], {"on_time_same": 30720})
        self.assertEqual(result["center"], {"on_time_same": 984, "on_time_changed": 1064})
        self.assertEqual(result["maximum_ready_delay"], 0)
        record = workloads.controls(workloads.Wire(), programs)
        self.assertEqual(record["replies"], [0xa5, 0x3c])
        self.assertEqual(record["levels"], [16, 32])

    def test_periodic_uneven_inputs(self):
        data = workloads.probes(workloads.Wire(), workloads.suite()["coincidence"])
        self.assertEqual((data["accepted"], data["rejected"]), (16, 496))
        self.assertEqual(data["marker"], 626)
        self.assertEqual(data["period"], 630)
        self.assertEqual(data["raw_observations"], [1, 3, 13, 25, 73, 585, 617, 621, 623])


if __name__ == "__main__":
    unittest.main()
