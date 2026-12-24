# SPDX-License-Identifier: Apache-2.0
"""Adverse controls for the checked-reply timing and ROM certificates."""
from hashlib import sha256
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.checked_reply.certificate import certify, compare_image, windows
from experiments.checked_reply.proof import REPRESENTATIVES, concrete, specialize
from experiments.token_reply import proof as baseline
from experiments.token_reply.certificate import IN, verify_image
from experiments.token_stream.peer import encode, field


class GuardProofTests(unittest.TestCase):
    def test_relocated_windows_and_response(self):
        expected = {
            35: ([583, 618], [649, 762], 2, 32, (120, 146)),
            36: ([616, 651], [683, 796], 1, 33, (120, 147)),
            37: ([649, 684], [716, 829], 0, 33, (119, 147)),
        }
        for length, payload in REPRESENTATIVES.items():
            with self.subTest(length=length):
                image, old = concrete(payload), baseline.concrete(payload)
                cells = encode(field(payload), pid=IN)[0]
                self.assertEqual(len(cells), length)
                self.assertEqual(specialize(image, cells), image["words"])
                se0, idle, margin, gap, response = expected[length]
                self.assertEqual(verify_image(old, cells)[1:3], response)
                self.assertEqual(compare_image(image, old, length), dict(
                    se0=se0, j=idle, se0_margin=1, j_pair_margin=margin,
                    between_windows_same_bit_gap=gap))

    def test_both_ticks_must_fit(self):
        # At length 37 the first J bit check at 717 would fit by itself.
        # Its partner at 718 can already be outside the final cell.
        for zero, idle in ((645, 716), (651, 716), (649, 713), (649, 717)):
            with self.subTest(first=zero, final=idle), self.assertRaisesRegex(ValueError, "cell"):
                windows(37, zero, idle)

    def test_resigned_changes_to_every_instruction(self):
        payload = REPRESENTATIVES[37]
        image, old = concrete(payload), baseline.concrete(payload)
        for pc, raw in enumerate(image["words"]):
            word = int(raw, 16)
            # All instruction slots, plus pin, polarity and destination of every wait.
            masks = (1, 1 << 16, 1 << 26, 1 << 27) if word >> 30 == 3 else (1,)
            for mask in masks:
                with self.subTest(pc=pc, mask=mask):
                    words = image["words"].copy()
                    words[pc] = f"{word ^ mask:08x}"
                    data = b"".join(int(w, 16).to_bytes(4, "little") for w in words)
                    mutant = dict(image, words=words, binary_sha256=sha256(data).hexdigest())
                    with self.assertRaises(ValueError):
                        compare_image(mutant, old, 37)

    def test_incomplete_and_wrong_field_streams(self):
        with self.assertRaisesRegex(ValueError, "incomplete address space"):
            certify([concrete(0)])
        with self.assertRaisesRegex(ValueError, "template mismatch"):
            certify([concrete(1)])


if __name__ == "__main__":
    unittest.main()
