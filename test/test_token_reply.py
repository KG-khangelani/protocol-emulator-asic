# SPDX-License-Identifier: Apache-2.0
"""Regression controls for the single-program IN-token recognizer and NAK."""
from fractions import Fraction as Q
import hashlib
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.traces import Trace
from experiments.token_reply.boundaries import count, loaded, raw, reply
from experiments.token_reply.certificate import IN, MAX, MIN, NAK, verify_image
from experiments.token_reply.firmware import compile_endpoint, wire
from experiments.token_reply.proof import REPRESENTATIVES, specialize
from experiments.token_reply.stimulus import TARGET, image, pack, selected, token
from experiments.token_stream.peer import encode, field


class TokenReplyTests(unittest.TestCase):
    def test_input_ranges(self):
        for bad in (True, -1, 128, 0.1):
            with self.assertRaises(ValueError):
                compile_endpoint(bad, 0)
        for bad in (False, -1, 16, 1.0):
            with self.assertRaises(ValueError):
                compile_endpoint(0, bad)

    def test_two_independent_encoders(self):
        self.assertEqual(wire(10), encode("", pid=NAK)[0])
        for number in range(2048):
            self.assertEqual(wire(9, number), token(number))
        self.assertEqual(encode(field(TARGET), pid=IN)[1], [22, 33])

    def test_specializations_and_aperture(self):
        for length, payload in REPRESENTATIVES.items():
            pattern = token(payload)
            binary = image(payload)
            self.assertEqual(len(pattern), length)
            self.assertEqual(len(binary["words"]), 122 + (length-35)*3)
            self.assertEqual(specialize(binary, pattern), binary["words"])
            self.assertEqual(verify_image(binary, pattern),
                             {35: (2, 120, 146, 3), 36: (1, 120, 147, 3), 37: (0, 119, 147, 3)}[length])
        self.assertEqual(specialize(image(0), token(1)), image(1)["words"])

    def test_resigned_wrong_pin_delay_branch_and_drive(self):
        for index, mask in ((40, 1 << 26), (1, 0x3f), (4, 1 << 16), (-3, 1 << 8)):
            binary = image(TARGET)
            words = binary["words"]
            words[index] = f"{int(words[index], 16) ^ mask:08x}"
            data = b"".join(int(w, 16).to_bytes(4, "little") for w in words)
            binary["binary_sha256"] = hashlib.sha256(data).hexdigest()
            with self.assertRaises(ValueError):
                verify_image(binary, token(TARGET))

    def test_reject_then_receive(self):
        for first in (True, False):
            trace = Trace()
            trace.load("trial", image(TARGET, original=first))
            trace.run([2]*6)
            self.assertEqual(count(trace.run(raw(0))), 0)
            self.assertEqual(trace.run([2]*260)[-1].halted, first)
            self.assertEqual(count(trace.run(raw(TARGET))), 0)
            self.assertEqual(count(reply(trace)), 0 if first else 633)

    def test_irregular_periods_at_both_quantization_limits(self):
        rng = random.Random(127)
        trace = loaded()
        for trial in range(20):
            time = Q(rng.randrange(100), 100)
            cells = token(TARGET if trial % 2 else 0)
            peer = []
            for value in cells:
                end = time + rng.choice((MIN, MAX))
                peer.extend([value]*(int(end)-int(time)))
                time = end
            self.assertEqual(count(trace.run(peer)), 0)
            self.assertEqual(count(reply(trace)), 633 if trial % 2 else 0)
            trace.run([2]*260)

    def test_exposed_guard_boundary(self):
        for kwargs, duration in (({"drop": 10}, 0), ({"collision": True}, 633)):
            t = loaded()
            self.assertEqual(count(t.run(raw(TARGET))), 0)
            self.assertEqual(count(reply(t, **kwargs)), duration)

    def test_campaign_shape(self):
        with TemporaryDirectory() as root:
            result = pack(Path(root) / "trial", selected())
        self.assertEqual((result["packets"], result["loads"], result["replies"],
                          result["edges"], result["halted_controls"]), (163, 6, 22, 264182, 2))


if __name__ == "__main__":
    unittest.main()
