# SPDX-License-Identifier: Apache-2.0
"""Fast adversarial checks for the resident firmware compilers and oracles."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from itertools import combinations
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io import build, compare, spi, uart
from experiments.resident_io.certificates import restriction, verify_binary, verify_cost
from experiments.resident_io.firmware import event_profile, event_source, spi_source
from experiments.resident_io.run import audit, boundaries
from experiments.resident_io.serial import layers, layout, majority_table, parity_table, serial_program
from experiments.resident_io.traces import Pins, Trace, check_pulses
from tools.assembler import assemble, load_plan, program_bytes


def corrupt(image, index, xor):
    """Mutate an actual word and renew its checksum to challenge the decoder."""
    image = deepcopy(image)
    words = image["words"]
    words[index] = f"{int(words[index], 16) ^ xor:08x}"
    raw = b"".join(int(x, 16).to_bytes(4, "little") for x in words)
    image["binary_sha256"] = sha256(raw).hexdigest()
    return image


class EventTests(unittest.TestCase):
    def test_active_low_rearms_and_holds(self):
        profile = event_profile("detector")
        profile["body"]["await"]["level"] = 0
        program = build.event(profile)
        self.assertEqual(program.image["idle_inputs"], 1)
        trace = Trace()
        trace.load("inverted", program.image)
        stimulus = [1]*9 + [0]*52 + [1]*2 + [0]*5 + [1]*30
        check_pulses(trace.run(stimulus), [(12, 7, 16), (26, 3, 64),
                                           (66, 7, 16), (80, 3, 64)])

    def test_refuse_to_discard_a_miss_response(self):
        with self.assertRaisesRegex(ValueError, "empty miss"):
            event_source(json.loads((ROOT / "experiments/event_program/feed_fixture.json").read_bytes()))
        profile = event_profile("detector")
        profile["body"]["pulses"] = []
        with self.assertRaisesRegex(ValueError, "one await"):
            event_source(profile)

    def test_capacity_checked_after_tail_expansion(self):
        profile = event_profile("detector")
        profile["body"]["await"]["match"] = {"pulses": [{"drive": {"latch": 1}, "ticks": 1}]*62}
        self.assertEqual(len(assemble(event_source(profile))["words"]), 128)
        profile["body"]["await"]["match"]["pulses"][0]["ticks"] = 2
        with self.assertRaisesRegex(ValueError, "128"):
            event_source(profile)

    def test_pin_oracle_rejects_hidden_drive_and_early_halt(self):
        quiet = Pins(32, 0, 0)
        for bad in (Pins(32, 0, 8), Pins(32, 16, 16), Pins(160, 0, 0)):
            with self.assertRaises(ValueError):
                check_pulses([quiet, bad], [])
        with self.assertRaises(ValueError):
            check_pulses([quiet]*3, [(0, 1, 16)])


class SerialTests(unittest.TestCase):
    def test_every_three_bit_function_and_independent_width(self):
        for mask in range(256):
            table = tuple((mask >> x) & 1 for x in range(8))
            _, image, cert = serial_program(table, 8)
            verify_binary(table, 8, image, cert)
            prefix = []
            for level, copies in zip(layers(table), cert["direct"]["copies"]):
                prefix.extend(level)
                # Brute force larger incomparable sets, independent of matching.
                for subset in combinations(prefix, copies+1):
                    self.assertTrue(any(restriction(a, b) for a, b in combinations(subset, 2)))

    def test_wrap_at_shortest_period(self):
        # Non-symmetric function. Reversing the wire bit order changes its result.
        table = (0, 1, 0, 1, 0, 0, 0, 0)
        program = build.serial(table, 8)
        trace = Trace()
        trace.load("bits", program.image)
        data = [b for x in range(8) for b in uart.frame(x, 3, 8)]
        check_pulses(trace.run(data + [2]*4), [(40*i+39, 1, 16 if table[i] else 32) for i in range(8)])

    def test_direct_certificate_and_tail_sharing(self):
        table = build.population(9, [0, 1, 5, 7, 8, 9])
        with self.assertRaisesRegex(ValueError, "144 words"):
            serial_program(table, 16, share=False)
        _, image, cert = serial_program(table, 16)
        self.assertEqual(verify_cost(table, cert["direct"]), 144)
        self.assertEqual(len(image["words"]), 121)
        verify_binary(table, 16, image, cert)
        self.assertEqual(boundaries()["direct_bound"], 406)

    def test_invalid_cost_witness(self):
        table = majority_table()
        cert = layout(table)[1]
        for replacement in ([0, 1], [1, 1], [1, 1000], [0, -1]):
            invalid = deepcopy(cert)
            invalid["incomparable_ids"][1] = replacement
            with self.assertRaises(ValueError):
                verify_cost(table, invalid)

    def test_different_word_same_valid_file_type(self):
        table = majority_table()
        _, image, cert = serial_program(table, 16)
        mutations = [(0, 1), (1, 1), (3, 1), (4, 1 << 27), (-2, 1), (-1, 1)]
        for i, word in enumerate(image["words"]):
            if word in ("00701010", "00702020"):
                mutations.append((i, 0x3030))
            if int(word, 16) >> 29 == 3:
                mutations.append((i, 1))
        for index, xor in mutations:
            with self.subTest(index=index), self.assertRaises(ValueError):
                verify_binary(table, 16, corrupt(image, index, xor), cert)

    def test_bad_tables_and_timing(self):
        for table in ((), (1,), (1, 0, 1), (True, 1), (0.0, 1), (0, 2), (0,)*1024):
            with self.assertRaises(ValueError):
                build.serial(table)
        for ticks in (6, 13, 65538, 8.0, None):
            with self.assertRaises(ValueError):
                build.serial(parity_table(), ticks)
        self.assertEqual(len(build.serial(parity_table(), 65536).image["words"]), 54)

    def test_integer_sender_bounds(self):
        for bits in range(1, 10):
            for period in (8, 16, 34, 434):
                lo, hi = uart.period_bounds(bits, period)
                for peer in range(lo-1, hi+2):
                    ok = all(i*peer <= i*period+period//2 < (i+1)*peer for i in range(bits+2))
                    ok &= (bits+1)*period+period//2+3 < (bits+2)*peer
                    self.assertEqual(lo <= peer <= hi, ok)


class SpiTests(unittest.TestCase):
    def test_generator_limits(self):
        for half, slack in ((6, 1), (15, 4), (15, -1), (91, 3), (7, False), (7.5, 1)):
            with self.assertRaises(ValueError):
                spi_source(half, slack)
        for half, slack in ((7, 0), (7, 3), (12, 1), (15, 1), (20, 0), (21, 3), (24, 2), (90, 3)):
            image = assemble(spi_source(half, slack))
            for widths in ((half,)*16, (half+slack,)*16, (half+slack, half)*8):
                t = Trace()
                spi.select(t, image, "duplex", 0x81)
                spi.check_transfer(t.run(spi.frame(0xee, widths)), 0x81, widths)
                spi.registers(t, 0xee, 0x81)

    def test_wrong_data_or_unseen_drive_fails(self):
        t = Trace()
        spi.select(t, build.spi().image, "pair", compare.TX)
        rows = t.run(spi.frame(compare.RX))

        def judge(data, valid):
            return compare.judge(rows, spi.NORMAL, compare.RX, data, valid)

        self.assertEqual(judge(compare.RX, 1), "delivered")
        self.assertEqual(judge(compare.RX ^ 1, 1), "wrong_rx")
        self.assertEqual(judge(compare.RX, 0), "wrong_rx")
        with self.assertRaises(ValueError):
            spi.check_transfer(rows, compare.TX ^ 1, spi.NORMAL)
        rows[13] = rows[13]._replace(oe=48)
        self.assertEqual(judge(compare.RX, 1), "miso_aperture")
        with self.assertRaises(ValueError):
            spi.check_transfer(rows, compare.TX, spi.NORMAL)

    def test_resident_tx_update_is_not_a_new_program(self):
        p, q = build.spi(reply=0x5a), build.spi(reply=0xa5)
        self.assertEqual(program_bytes(p.image), program_bytes(q.image))
        self.assertNotEqual(load_plan(p.image), load_plan(q.image))
        with self.assertRaises(ValueError):
            build.spi(reply=256)


class InterfaceTests(unittest.TestCase):
    def test_assembler_round_trip_and_write_protection(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            path = Path(tmp) / "out"
            args = ["serial", "--bits", "8", "--ones", "5", "6", "7", "8", "--out", str(path)]
            build.main(args)
            img = assemble((path / "program.asm").read_text(encoding="utf-8"))
            self.assertEqual((path / "program.bin").read_bytes(), program_bytes(img))
            self.assertEqual(json.loads((path / "load-plan.json").read_bytes()), load_plan(img))
            self.assertEqual(img, build.serial(majority_table()).image)
            with self.assertRaises(SystemExit):
                build.main(args)

    def test_bad_input_creates_no_files(self):
        with TemporaryDirectory() as tmp, redirect_stderr(StringIO()):
            invalid = Path(tmp) / "input.json"
            invalid.write_text('{"schema":1,"schema":2}', encoding="ascii")
            path = Path(tmp) / "out"
            for args in (["event", str(invalid)], ["serial", "--table", str(invalid)],
                         ["serial", "--bits", "3", "--ones", "4"], ["spi", "--min-half", "5"]):
                with self.assertRaises(SystemExit):
                    build.main([*args, "--out", str(path)])
                self.assertFalse(path.exists())

    def test_replay_drift(self):
        expected = dict(inputs={"one": 1}, model={"two": 2}, production={"three": 3})
        for key in expected:
            changed = deepcopy(expected)
            changed[key].clear()
            with self.assertRaises(ValueError):
                audit(changed, expected)


if __name__ == "__main__":
    unittest.main()
