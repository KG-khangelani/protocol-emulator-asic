# SPDX-License-Identifier: Apache-2.0
"""Host cross-checks for the E0116 seven-op public serial comparison."""
from __future__ import annotations

from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.seven_serial import cases, firmware, hdl, judge, run, timing
from tools.od128_sim import Od128Chip


def execute(case):
    """A second implementation of the seven common operations, under the public plan."""
    chip = Od128Chip()
    rows = []
    for flags, ui, _, _, _, pins in zip(*[iter(cases.vector(case))]*6, strict=True):
        outputs = chip.tick(ui_in=ui, uio_in=pins, ena=flags & 1, rst_n=flags >> 1 & 1)
        if flags & 4:
            rows.append(((chip.state << 6) | (chip.program_ready << 5) | (chip.pc & 31),
                         outputs["uio_out"], outputs["uio_oe"], chip.rx_result, chip.rx_valid,
                         chip.pc, outputs["uo_out"]))
    return rows


class SevenSerial(unittest.TestCase):
    def test_original_and_replacement_tx(self):
        old = next(c for c in cases.tx_cases() if c.image == "legacy")
        mismatch = judge.tx(old, execute(old))
        self.assertEqual(mismatch["mismatch_edges"], [2, 5645, 7381, 8249])
        self.assertEqual(mismatch["halt"], 8684)
        for p in (2, 434):
            c = next(c for c in cases.tx_cases() if c.image == f"tx{p}")
            rows = execute(c)
            self.assertEqual(judge.tx(c, rows)["first_valid"], 4+8*p)
            self.assertEqual(rows[-1][0], 0xa7)
            changed = list(rows)
            wrong = list(rows[1])
            wrong[1] ^= 1
            changed[1] = tuple(wrong)
            with self.assertRaises(ValueError):
                judge.tx(c, changed)

    def test_dummy_and_strobe_are_distinct(self):
        for kind in ("center", "pin"):
            ref = cases.receive("sampling", 4, (0, 0), kind=kind, fast=True)
            rows = execute(ref)
            self.assertEqual(judge.rx(ref, rows)["dummy"], 12 if kind == "center" else 13)
            for i in range(16):
                for offset in (0, 1):
                    modified = cases.receive("stress", 4, (0, 0), kind=kind, event="stress",
                                             pulse=(i, offset))
                    samples = execute(modified)
                    first = samples[40][3]
                    second = samples[80][3]
                    changed = offset == int(i == 0 and kind == "pin")
                    self.assertEqual(first | (second << 8), (1 << i) if changed else 0)
                    self.assertEqual(judge.rx(modified, samples)["changed"], changed)

    def test_host_errors_and_reset(self):
        for event in (*judge.FAULTS, "disable", "good"):
            c = cases.receive("errors", 4, (0x93, 0x6e), event=event)
            record = judge.rx(c, execute(c))
            if event == "good":
                self.assertEqual((record["first_copy"], record["last_raw"]), (80, 0x6e))
            if event in ("stop0", "stop1", "missing1"):
                self.assertEqual(record["valid"], 1)
                self.assertEqual(record["status"] >> 6, 3)

    def test_bit21_neighbors(self):
        catalog = firmware.catalog()
        self.assertEqual(firmware.decoder()["legal_bursts"], 2 * 8 * 7 * 65534)
        for name, offset in (("drive_trap", 1), ("sample_trap", 2)):
            a = int(catalog[name]["words"][offset], 16)
            b = int(catalog["plain"]["words"][offset], 16)
            self.assertEqual((a & ~(1 << 21), a ^ b), (b, 1 << 21))

    def test_word_schedule(self):
        records = timing.check()
        self.assertEqual(records["tx"]["434"]["commits"], [3476, 7816])
        self.assertEqual(records["rx"]["center434"]["data_offsets"], [0]*16)
        self.assertEqual(records["rx"]["pin434"]["data_offsets"], [1]+[0]*15)
        for image in ("pin4", "pin434", "center4", "center434", "tx2", "tx434"):
            self.assertEqual(len(firmware.catalog()[image]["words"]), 40)

    def test_spi_original_and_mutant(self):
        trial = next(cases.spi_cases())
        rows = execute(trial)
        self.assertEqual(judge.spi(trial, rows, 0)["kinds"], [])
        # This is only a PC-independent waiting/active status change. It
        # evades the wire oracle, but must fail the archived full trace hash.
        status, *tail = rows[15]
        rows[15] = (status ^ 64, *tail)
        with self.assertRaisesRegex(ValueError, "SPI reference mismatch"):
            judge.spi(trial, rows, 0)

    def test_replay_and_forged_receipts(self):
        retained = run.EVIDENCE
        result = run.replay_audit(retained)
        self.assertEqual(result, json.loads((retained / "result.json").read_bytes()))
        scores = result["scores"]
        self.assertEqual(scores["trials"]["spi"], 1052)
        receipt = json.loads((retained / "receipt.json").read_bytes())
        vectors = hdl.vectors()
        for field, bad in (("gates", "observations"), ("pin4", "lines"), ("verilator", "edges"),
                           ("center4", "stimulus"), ("icarus", "exit")):
            fake = deepcopy(receipt)
            fake["runs"][field][bad] = None
            with self.assertRaisesRegex(ValueError, "changed simulator"):
                run.verify_receipt(fake, vectors, result["observations_sha256"], scores["sweep_loads"])
        raw = gzip.decompress((retained / "pins.bin.gz").read_bytes())
        with self.assertRaisesRegex(ValueError, "truncated"):
            judge.inspect(raw[:100])
        with self.assertRaisesRegex(ValueError, "loader"):
            judge.inspect(bytes([raw[0] ^ 1]) + raw[1:])


if __name__ == "__main__":
    unittest.main()
