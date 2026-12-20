# SPDX-License-Identifier: Apache-2.0
"""Independent checks of graph pricing, binary placement and center-only decisions."""
from __future__ import annotations

from collections import Counter
from itertools import permutations, product
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from experiments.byte_reply import firmware as aligned, paths
from experiments.center_layout import certificate as proof, firmware, run
from tools.assembler import AssemblyError


class Graph(unittest.TestCase):
    def test_every_four_vertex_graph(self):
        # Every subset of ordered edges, including both directions. Enumerate
        # all endpoint choices independently of matching and component counts.
        universe = list(permutations(range(4), 2))
        for mask in range(1 << len(universe)):
            edges = [e for i, e in enumerate(universe) if mask >> i & 1]
            best = max(len(set(choice)) for choice in product(*edges))
            selected = firmware.orient(edges)
            covered = {e[b] for e, b in zip(edges, selected, strict=True)}
            self.assertEqual(len(covered), best)
            self.assertEqual(sum(min(v, e) for v, e in proof.components(edges)), best)

    def test_tight_ceiling(self):
        row = proof.ceiling()
        self.assertEqual(row["by_depth"], [3, 6, 12, 24, 48, 69, 24, 4])
        self.assertEqual((row["decisions"], row["fixed"], row["total"]), (190, 91, 281))
        worst = proof.price(firmware.worst())
        self.assertEqual(worst["trees"], [1, 2, 4, 8, 16, 5, 0, 0])
        self.assertEqual(worst["complete"], row["total"])
        self.assertEqual(proof.price(aligned.pressure())["complete"], 276)
        self.assertEqual(proof.price(firmware.fits())["complete"], 255)

    def test_one_changed_table_entry(self):
        base = firmware.fits()
        neighbors = [base[:i]+(1-base[i],)+base[i+1:] for i in range(256)]
        prices = Counter(proof.price(t)["complete"] for t in neighbors)
        self.assertEqual(prices, {250: 3, 252: 29, 253: 14, 254: 32, 255: 68, 256: 20, 257: 36, 258: 54})
        table = neighbors[0x0b]
        self.assertEqual(proof.price(table)["complete"], 256)
        self.assertEqual(run.rejection(table, 16, 256)["rejected_word"], 256)
        rom = paths.words(firmware.assemble(table, markers=True))
        self.assertEqual(proof.decode(rom, table, 16, markers=True)["words"], 186)


def read(rom, command, flip):
    """Inject one pin-7 change, starting after the verified start midpoint.

    Read the actual timing and destinations including the two guards.
    The first DRIVE following READY supplies the reply slot.
    """
    pc, t = 3, 9
    for _ in range(22):
        w = rom[pc]
        if w == 0x00781010:
            return t+2, 1-(rom[pc+3] >> 1 & 1)
        pin, wanted, timeout = w >> 27 & 7, w >> 26 & 1, w & 65535
        if pin == 2:
            matched = bool(wanted)
            elapsed = 1 if matched else timeout+1
        else:
            if pin != 7:
                raise ValueError("unexpected probe")
            for elapsed in range(1, timeout+2):
                tick = t+elapsed-1
                cell = tick//16
                serial = (command >> (cell-1) & 1) if 1 <= cell <= 8 else int(cell >= 9)
                matched = serial ^ int(tick == flip) == wanted
                if matched:
                    break
        pc = pc+1 if matched else w >> 16 & 255
        t += elapsed
    raise ValueError("no offer")


class Binary(unittest.TestCase):
    def test_positions_and_capacity(self):
        for period in (8, 16, 434, 512):
            for table, markers in ((firmware.fits(), False), (firmware.worst(), True)):
                p = firmware.assemble(table, period=period, markers=markers)
                got = proof.decode(paths.words(p), table, period, markers=markers)
                self.assertEqual(got["words"], 211 if markers else 255)
                self.assertEqual(got["commands"], 256)
                self.assertEqual(got["first_254"], None if markers else 2)
            with self.assertRaisesRegex(AssemblyError, "exceeds 255 words"):
                firmware.assemble(firmware.worst(), period=period)
            self.assertEqual(run.rejection(firmware.worst(), period, 281)["rejected_word"], 256)

    def test_every_one_tick_data_flip(self):
        table = firmware.fits()
        rom = paths.words(firmware.assemble(table))
        changed = off = 0
        for command in range(256):
            for tick in range(16, 144):
                other = command
                if tick % 16 == 8:
                    other ^= 1 << (tick//16-1)
                else:
                    off += 1
                changed += table[other] != table[command]
                self.assertEqual(read(rom, command, tick), (156, table[other]))
        self.assertEqual(off, 30720)
        self.assertEqual(changed, 988)

    def test_mutated_words_rejected(self):
        t = firmware.fits()
        rom = paths.words(firmware.assemble(t))
        first = rom[3] >> 16 & 255
        drive = rom.index(0x00781010)+3
        for pc, mask in ((3, 1), (first, 1), (first, 1 << 26), (254, 1), (drive, 2)):
            bad = list(rom)
            bad[pc] ^= mask
            with self.subTest(pc=pc, mask=mask), self.assertRaises(ValueError):
                proof.decode(bad, t, 16)

    def test_insensitive_levels(self):
        for table in ((0,)*256, (1,)*256, tuple(x >> 7 for x in range(256)),
                      tuple(x.bit_count() & 1 for x in range(256))):
            p = firmware.assemble(table, period=512)
            info = proof.decode(paths.words(p), table, 512)
            self.assertEqual(info["words"], proof.price(table)["complete"])
        for invalid in (7, 15, 514, True):
            with self.assertRaises(ValueError):
                firmware.assemble((0,)*256, period=invalid)


if __name__ == "__main__":
    unittest.main()
