# SPDX-License-Identifier: Apache-2.0
"""Verify selection, public plans and offline validation of v1 SPI exports."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import spi_target as target
from tools.assembler import assemble, json_bytes, load_plan, program_bytes

STEP = frozenset(("HALT", "WAIT_PIN", "SET", "SHIFT_STEP"))
SPLIT = frozenset(("HALT", "WAIT_PIN", "SET", "DRIVE", "SAMPLE"))
OPS = sorted(STEP | SPLIT | {"WAIT", "LOOP", "SHIFT_BURST"})
# Independent expectations for the three dated sets of measured images.
# Entries hold the latest guaranteed input tick, stationary bound, words and classes.
IMAGES = {
    "step": (2, 20, 114, STEP),
    "split": (17, 20, 122, SPLIT),
    "guarded": (28, 20, 123, SPLIT),
    "last": (29, 33, 115, SPLIT),
    "tight": (29, 22, 128, SPLIT),
}
for first in (2, 17, 27, 28):
    base = (STEP if first == 2 else SPLIT) | {"LOOP"}
    IMAGES[f"loop{first}_wait"] = (first, 20, 34+(first == 28), base | {"WAIT"})
    IMAGES[f"loop{first}_set"] = (first, 20, 40+(first == 28), base)


def invoke(*args):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = target.main([str(x) for x in args])
    return status, out.getvalue(), err.getvalue()


def query(k=0, stationary=20, words=128, allowed=OPS, minimize="classes"):
    return dict(k=k, allowed=sorted(allowed), stationary=stationary, words=words, minimize=minimize)


def best_name(allowed, k, stationary, budget, objective):
    ranked = []
    for name, (last, bound, words, ops) in IMAGES.items():
        if k <= last and bound <= stationary and words <= budget and ops <= allowed:
            cost = (len(ops), words) if objective == "classes" else (words, len(ops))
            ranked.append((*cost, bound, last, name))
    return min(ranked)[-1] if ranked else None


class SpiTargetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = target.library()
        cls.profiles, cls.receipts = cls.library
        (ROOT / "build").mkdir(exist_ok=True)

    def test_every_alphabet_and_timing_threshold(self):
        self.assertEqual(set(self.profiles), set(IMAGES))
        self.assertEqual(tuple(OPS), target.catalog.OPS)
        for mask in range(512):
            allowed = frozenset(op for i, op in enumerate(OPS) if mask >> i & 1)
            for k in range(31):
                for bound in range(20, 34):
                    if k >= 30:
                        expected = "indistinguishable_requests"
                    elif k == 29 and bound < 22:
                        expected = "deadline_conflict"
                    elif SPLIT <= allowed or (k <= 2 and STEP <= allowed):
                        expected = "selected"
                    else:
                        expected = "insufficient_classes"
                    for objective in ("classes", "words"):
                        why, row = target.select(self.profiles, k=k, stationary=bound, allowed=allowed,
                                                 minimize=objective)
                        if why != expected or (row is None) != (expected != "selected"):
                            self.fail((mask, k, bound, objective, expected, why))
                        if row:
                            self.assertEqual(row.name, best_name(allowed, k, bound, 128, objective))

    def test_memory_boundaries_and_ordering(self):
        seen = set()
        for allowed, k, stationary in product((set(OPS), STEP | {"LOOP"}, SPLIT | {"LOOP"}),
                                             (0, 3, 18, 28, 29), (20, 22, 32, 33)):
            if (k == 29 and stationary < 22) or (k > 2 and not SPLIT <= allowed):
                continue
            for budget in range(1, 129):
                for objective in ("classes", "words"):
                    expected = best_name(allowed, k, stationary, budget, objective)
                    why, chosen = target.select(self.profiles, **query(k, stationary, budget, allowed, objective))
                    if expected:
                        self.assertEqual((why, chosen.name), ("selected", expected))
                        seen.add(chosen.name)
                    else:
                        self.assertEqual((why, chosen), ("no_tested_fit", None))
        self.assertEqual(seen, set(IMAGES))

    def test_all_thirteen_exported_images_and_public_retries(self):
        evidence = (target.aperture.EVIDENCE, target.catalog.EVIDENCE, target.deadline.EVIDENCE)
        self.assertEqual(self.receipts, {p.parent.name: sha256(p.read_bytes()).hexdigest() for p in evidence})
        for name, (k, bound, words, ops) in IMAGES.items():
            with self.subTest(name=name), patch.object(target, "library", return_value=self.library):
                request = query(k, bound, words, ops, "words")
                reply = 255 if name == "tight" else 0
                record, files = target.prepare(request, reply)
                image = assemble(files["program.asm"].decode())
                proof = record["program"]
                source = "E0103" if name == "tight" else "E0101" if name.startswith("loop") else "E0100"
                self.assertEqual((record["name"], proof["evidence"]), (name, source))
                self.assertEqual(record["evidence"], self.receipts)
                self.assertEqual((proof["first_valid_by"], proof["stationary"], proof["words"]), (k, bound, words))
                self.assertEqual({i["opcode"] for i in image["instructions"]}, ops)
                self.assertEqual(proof["source_sha256"], sha256(files["program.asm"]).hexdigest())
                self.assertEqual(files["program.bin"], program_bytes(self.profiles[name].program.image))
                self.assertEqual(json.loads(files["program.json"]), image)
                self.assertEqual(json.loads(files["load-plan.json"]), load_plan(image))
                self.assertEqual(record["files"], {n: sha256(b).hexdigest() for n, b in files.items()})
                model = record["model"]
                self.assertEqual((model["status"], model["rx"], model["tx0"], model["late_prefix"]),
                                 ("PASS_PUBLIC_MODEL", 0x69, reply, k))
                self.assertTrue(model["same_image_retry"] and model["release_ticks"] <= 6)
                self.assertEqual(record["public_bounds"], dict(cs_release=6, selected_stationary_release=bound+2,
                                 selected_stationary_halt=38 if name == "tight" else 95))

    def test_cli_refusal_codes_without_export(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
            folder = Path(tmp) / "unused"
            command = ["build", "--out", str(folder)]
            # Exercise the actual process exit once, then check all other reasons in process.
            result = subprocess.run([sys.executable, "-B", str(ROOT / "tools/spi_target.py"), *command,
                                     "--first-valid", "29", "--stationary", "21"],
                                    cwd=ROOT, text=True, capture_output=True, check=False)
            self.assertEqual((result.returncode, json.loads(result.stdout)["status"]), (2, "deadline_conflict"))
            with patch.object(target, "library", return_value=self.library):
                for args, expected in (
                    (("--first-valid", 29), "deadline_conflict"),
                    (("--first-valid", 29, "--stationary", 22, "--max-words", 127), "no_tested_fit"),
                    (("--first-valid", 28, "--max-words", 34), "no_tested_fit"),
                    (("--first-valid", 30), "indistinguishable_requests"),
                    (("--first-valid", 3, "--available", *sorted(STEP)), "insufficient_classes"),
                ):
                    with self.subTest(args=args):
                        status, text, error = invoke(*command, *args)
                        self.assertEqual((status, json.loads(text)["status"], error), (2, expected, ""))
                        self.assertFalse(folder.exists())
                for key, value in (("--first-valid", -1), ("--tx0", 256), ("--stationary", 34), ("--max-words", 0)):
                    self.assertEqual(invoke(*command, key, value)[0], 1)
                    self.assertFalse(folder.exists())

    def test_rebuild_checks_every_byte_and_rejects_rehashed_tampering(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp, \
                patch.object(target, "library", return_value=self.library):
            folder = Path(tmp) / "selected"
            args = ("build", "--out", folder, "--first-valid", 29, "--stationary", 22,
                    "--tx0", "0xe3", "--available", *sorted(SPLIT))
            self.assertEqual(invoke(*args)[0], 0)
            self.assertEqual(invoke(*args)[0], 1)
            receipt = folder / "selection.json"
            clean = receipt.read_bytes()
            record = json.loads(clean)
            self.assertEqual((record["name"], record["tx0"]), ("tight", 0xe3))
            self.assertEqual(invoke("check", folder)[0], 0)
            for name in record["files"]:
                path = folder / name
                original = path.read_bytes()
                path.write_bytes(original + b"!")
                with self.subTest(file=name):
                    with self.assertRaisesRegex(ValueError, "changed"):
                        target.validate(folder)
                path.write_bytes(original)
            plan = folder / "load-plan.json"
            plan.write_bytes(plan.read_bytes()+b"\n")
            record["files"][plan.name] = sha256(plan.read_bytes()).hexdigest()
            receipt.write_bytes(json_bytes(record))
            self.assertEqual(invoke("check", folder)[0], 1)
            record = json.loads(clean)
            record["query"]["allowed"].append("HALT")
            receipt.write_bytes(json_bytes(record))
            with self.assertRaisesRegex(ValueError, "invalid query"):
                target.validate(folder)

    def test_in_memory_receipt_changes(self):
        # All evidence paths on disk remain pristine. In particular, a valid
        # older catalogue cannot substitute for the 22-sample proof.
        current = target.deadline.EVIDENCE
        read = Path.read_bytes
        for evidence, keys, replacement in (
            (target.aperture.EVIDENCE, ("digital", "backends", "gates", "last"), 0),
            (target.aperture.EVIDENCE, ("digital", "witnesses", "last", "safety_cover", "reached_steps"), [8, 34]),
            (target.catalog.EVIDENCE, ("digital", "witnesses", "loop17_set", "stream_cover", "reached_steps"), []),
            (target.catalog.EVIDENCE, ("catalogue", "loop28_wait", "words"), 34),
            (current, ("inputs", "experiments/spi_deadline/firmware.py"), "0"*64),
            (current, ("lower", "unexcluded"), 1),
            (current, ("digital", "witnesses", "tight"), {}),
            (current, ("digital", "witnesses", "tight", "stream", "binary_sha256"), "0"*64),
            (current, ("digital", "witnesses", "tight", "safety_cover", "status"), "UNKNOWN"),
            (current, ("digital", "witnesses", "tight", "safety_cover", "reached_steps"), [8, 25]),
            (current, ("digital", "witnesses", "tight", "stream_cover", "reached_steps"), [21, 249]),
            (current, ("digital", "backends", "gates", "tight"), 1),
            (current, ("digital", "rules", "local", "mode"), "cover"),
            (current, ("digital", "rules", "examples", "reached_steps"), []),
            (current, ("digital", "rules", "increment", "status"), "PASS"),
            (current, ("digital", "rules", "payload", "counterexample_step"), 4),
            (current, ("digital", "control", "status"), "PASS"),
            (current, ("digital", "control", "binary_sha256"), "0"*64),
            (current, ("digital", "control", "counterexample_step"), 31),
        ):
            altered = json.loads(read(evidence))
            row = altered
            for field in keys[:-1]:
                row = row[field]
            self.assertNotEqual(row[keys[-1]], replacement)
            row[keys[-1]] = replacement
            payload = json_bytes(altered)
            with self.subTest(path=keys), patch.object(
                    Path, "read_bytes", lambda p: payload if p == evidence else read(p)):
                with self.assertRaises(ValueError):
                    target.library()

    def test_untested_metadata_cannot_drift_on_first_export(self):
        current = target.deadline.EVIDENCE
        read = Path.read_bytes
        altered = json.loads(read(current))
        altered["digital"]["build"]["versions"]["verilator"] = "unexpected simulator"
        with patch.object(Path, "read_bytes", lambda p: json_bytes(altered) if p == current else read(p)):
            with self.assertRaisesRegex(ValueError, "qualification receipt"):
                target.library()

    def test_tight_source_must_match_the_assembled_image(self):
        program = target.deadline.compile_tight()
        altered = program._replace(source=program.source + "\n")
        with patch.object(target.deadline, "compile_tight", return_value=altered):
            with self.assertRaisesRegex(ValueError, "source"):
                target.library()


if __name__ == "__main__":
    unittest.main()
