# SPDX-License-Identifier: Apache-2.0
"""Audit the isolated register edits and exercise both control failures in the model."""
from copy import deepcopy
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.four_op import route
from experiments.trimmed import engine, projection
from tools.assembler import assemble
from tools.od128_sim import FAULTED, Od128Chip


class Trimmed(unittest.TestCase):
    def test_only_target_declarations_and_clocked_assignments_change(self):
        targets = ("loop_active", "loop_start", "loop_end", "loop_remaining", "shift_period")
        for key in ("four", "split5"):
            ref = route.engine(key).decode("ascii").splitlines()
            rtl = engine.engine(key).decode("ascii").splitlines()
            for name in targets:
                size = 1 if name == "loop_active" else 16 if name == "shift_period" else 8
                decl = name if size == 1 else f"[{size-1}:0] {name}"
                ref.remove(f"    reg {decl};")
                ref.remove(f"        {name} <= {name}_next;")
                if key == "split5" and name == "shift_period":
                    rtl.remove("    reg delayed_sample;")
                    rtl.remove("    wire [15:0] shift_period = {15'd0, delayed_sample};")
                    rtl.remove("        delayed_sample <= shift_period_next[0];")
                else:
                    rtl.remove(f"    wire {decl} = {size}'d0;")
            self.assertEqual(ref, rtl)

    def test_reject_unknown_or_ambiguous_source(self):
        with self.assertRaises(ValueError):
            engine.engine("six")
        real = route.engine("four")
        for changed in (real.replace(b"    reg loop_active;", b""),
                        real + b"        loop_active <= loop_active_next;\n"):
            with patch.object(route, "engine", return_value=changed), self.assertRaises(ValueError):
                engine.engine("four")

    def test_monitor_compares_every_output_and_private_register(self):
        # Derive the names and widths from the actual engine interfaces.
        monitor = projection.PAIR.read_text(encoding="ascii")
        self.assertNotIn("assume", monitor)
        connected = dict(re.findall(r"\.(\w+)\((\w+(?:\[i\])?)\)", monitor))
        for key in ("four", "split5"):
            ref = route.engine(key).decode("ascii")
            outputs = {name: int(msb or 0)+1 for msb, name in re.findall(
                r"output (?:reg|wire) (?:\[(\d+):0\] )?(\w+)", ref)}
            registers = set(re.findall(r"\n +(\w+) <= \1_next;", ref))
            aliases = set(re.findall(r"assign \w+_status = (\w+);", ref))
            private = registers - aliases - outputs.keys()
            self.assertEqual(private, {part.split(":")[1] for part in projection.EXPOSE.split()})
            public = [connected[name] for name in outputs if name != "prefetch_pc"]
            internal = [connected[name] for name in private]
            self.assertEqual(connected["prefetch_pc"], "prefetch[i]")
            self.assertEqual(sum(outputs.values()), 136)
            self.assertEqual(len(set(public)), 26)
            for group, signals in (("status", public), ("hidden", internal)):
                body = re.search(rf"assign {group}\[i\] = {{([^}}]+)}}", monitor)[1]
                self.assertCountEqual(re.findall(r"\w+", body), signals)
            for group, width in (("status", 128), ("hidden", 11), ("prefetch", 8)):
                self.assertIn(f"wire [{width-1}:0] {group} [0:1];", monitor)
                self.assertIn(f"assert ({group}[0] == {group}[1]);", monitor)

    def test_removing_one_more_bit_changes_fetch(self):
        # Both short prefixes use legal instructions common to the model and
        # their respective reference. Zero the chosen bit after every edge.
        wait = "WAIT_PIN pin=0 level=1 timeout=1 on_timeout=skip\nHALT\n"
        split = ("DRIVE tx=3 rx=1 order=msb mask=0 value=0\n"
                 "SAMPLE tx=3 rx=1 order=msb delay=1\n") * 8
        for key, body, bit, pcs in (
            ("four", wait, "wait_timeout_skip", [(0, 0), (2, 0)]),
            ("split5", split, "shift_period", [(1, 1), (1, 1), (2, 2), (3, 2)]),
        ):
            image = assemble(".target od128-sram-v1\n.idle 4\n.data TX0 0x96\n" + body + "HALT\n")
            ref = Od128Chip()
            ref.load_program(image)
            changed = deepcopy(ref)
            for expected in pcs:
                ref.tick(uio_in=4)
                changed.tick(uio_in=4)
                setattr(changed, bit, 0)
                self.assertEqual((ref.pc, changed.pc), expected)
            self.assertEqual(changed.state, FAULTED)
            self.assertNotEqual(ref.state, FAULTED)
            name, _, step = projection.CONTROLS[key]
            self.assertEqual(step, 1+len(pcs))
            rtl = engine.engine(key)
            control = projection.mutant(key, rtl)
            self.assertEqual([b for a, b in zip(rtl.splitlines(), control.splitlines()) if a != b],
                             [f"        {name} <= 1'b0;".encode()])


if __name__ == "__main__":
    unittest.main()
