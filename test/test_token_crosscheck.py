# SPDX-License-Identifier: Apache-2.0
"""Mutation controls for the independent packed token and load reader."""
from io import BytesIO
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments import token_crosscheck as audit
from experiments.resident_io.traces import Trace
from experiments.token_reply.stimulus import image


def boot(payload):
    t = Trace()
    t.load("test", image(payload))
    return [bytes(t.records[i:i+6]) for i in range(0, len(t.records), 6)]


class TokenCrosscheckTests(unittest.TestCase):
    def test_time_order_crc_and_stuffing_boundaries(self):
        out = audit.unpack(37, "209555a6a9555995999")
        incoming = audit.unpack(37, "209555a65556a595999")
        self.assertEqual(audit.decode(out, audit.OUT), (0xFCBF, 1343, True, (19, 33)))
        self.assertEqual(audit.decode(incoming, audit.IN), (0xFCBF, 1343, True, (22, 33)))
        bad_crc = audit.unpack(35, "00206666666655995999")
        self.assertEqual(audit.decode(bad_crc, audit.OUT), (0, 0, False, ()))
        for index in (19, 33):
            with self.assertRaisesRegex(ValueError, "stuffed"):
                audit.decode(out[:index] + [out[index-1]] + out[index+1:], audit.OUT)
        with self.assertRaisesRegex(ValueError, "final stuffed"):
            audit.decode(out[:33] + out[34:], audit.OUT)
        with self.assertRaisesRegex(ValueError, "PID"):
            audit.decode(incoming, audit.OUT)
        with self.assertRaisesRegex(ValueError, "EOP"):
            audit.decode(out[:-1], audit.OUT)
        with self.assertRaisesRegex(ValueError, "width"):
            audit.unpack(35, "209555a65556a595999")

    def test_truncation_and_false_verdict(self):
        with self.assertRaisesRegex(ValueError, "incomplete OUT"):
            audit.monitor_sweep(BytesIO(b"35 00206666666655995999 0000 0\n"))
        with self.assertRaisesRegex(ValueError, "OUT field or verdict"):
            audit.monitor_sweep(BytesIO(b"35 00206666666655995999 0000 1\n"))
        first = b"1018 35 0020aa5999996a595999 200 0 0\n"
        load = b"".join(row.hex().encode("ascii")+b"\n" for row in boot(0))
        with self.assertRaisesRegex(ValueError, "incomplete IN"):
            audit.endpoint_sweep(BytesIO(first+load))
        with self.assertRaisesRegex(ValueError, "IN verdict"):
            audit.endpoint_sweep(BytesIO(first[:-2]+b"1\n"+load))
        with self.assertRaisesRegex(ValueError, "loader length"):
            audit.endpoint_sweep(BytesIO(first+load[:-13]))

    def test_image_identity_and_relock(self):
        for payload, delay in ((0, 766), (63, 800), (1343, 833)):
            data = audit.program_bytes(boot(payload))
            token, offset = audit.matcher(data)
            self.assertTrue(token.valid)
            self.assertEqual((token.payload, offset), (payload, delay))
        bad = bytearray(data)
        bad[4*35] ^= 1
        with self.assertRaisesRegex(ValueError, "relock"):
            audit.matcher(bad)

    def test_loader_bank_readback_and_direction(self):
        for i, j in ((2, 2), (3, 5), (507, 4), (-1, 2)):
            records = boot(0)
            changed = bytearray(records[i])
            changed[j] ^= 1
            records[i] = bytes(changed)
            with self.assertRaises(ValueError):
                audit.program_bytes(records)

    def test_sampled_eop_guard_and_retry(self):
        controls = audit.challenge(boot(1343), audit.unpack(37, "209555a65556a595999"))["cases"]
        self.assertEqual(controls["K_1150_1184"], controls["clean"])
        self.assertEqual(controls["SE0_1184"], dict(drive_ticks=0, halt_tick=1188, next_drive_ticks=0))
        self.assertEqual(controls["before_drive_SE1"]["drive_ticks"], 633)
        self.assertEqual(controls["K_at_drive_minus_4"]["drive_ticks"], 0)
        self.assertEqual(controls["K_at_drive_minus_3"]["drive_ticks"], 633)


if __name__ == "__main__":
    unittest.main()
