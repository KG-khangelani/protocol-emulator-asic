"""The committed chip inputs: complete, equal to their sources, and consistent. Needs no simulator."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel.flow import official  # noqa: E402
from tools import use_0x22  # noqa: E402


@unittest.skipUnless((ROOT / "src/frame_unit.v").is_file(), "this copy holds the 0x22 chip")
class Entry(unittest.TestCase):
    def test_inputs_equal_their_sources(self):
        for name, raw in official.files().items():
            self.assertEqual((ROOT / name).read_bytes(), raw, name)

    def test_no_other_plugin_changes_the_layout(self):
        """LibreLane loads every librelane_plugin_* that it finds in the project root."""
        found = {p.name for p in ROOT.glob("librelane_plugin_*")}
        self.assertEqual(found, {"librelane_plugin_sram.py", "librelane_plugin_two_channel"})
        folder = ROOT / "librelane_plugin_two_channel"
        self.assertEqual({p.relative_to(ROOT).as_posix() for p in folder.rglob("*") if p.is_file() and p.suffix != ".pyc"},
                         {n for n in official.files() if n.startswith(folder.name)})

    def test_0x22_chip_is_unchanged(self):
        use_0x22.check_base()
        for name in official.files():               # tools/use_0x22.py replaces or removes each of them
            self.assertTrue(name.startswith(use_0x22.ADDED) or (use_0x22.BASE / name).is_file(), name)

    def test_metadata(self):
        info = yaml.safe_load((ROOT / "info.yaml").read_text())
        p = info["project"]
        self.assertEqual((info["yaml_version"], p["tiles"], p["clock_hz"]), (6, "8x4", 60_000_000))
        self.assertEqual({x.name for x in (ROOT / "src").glob("*.v")}, set(p["source_files"]))
        top = "".join((ROOT / "src" / n).read_text() for n in p["source_files"])
        self.assertEqual(len(re.findall(r"\bmodule\s+" + p["top_module"] + r"\b", top)), 1)
        self.assertIn("8'h24", top)
        self.assertEqual(set(info["pinout"]), {f"{g}[{i}]" for g in ("ui", "uo", "uio") for i in range(8)})

    def test_clock(self):
        """Signoff judges the real clock; placement and routing aim higher."""
        signoff = float(re.search(r"CLOCK_PERIOD\) ([\d.]+)", (ROOT / "src/signoff.sdc").read_text()).group(1))
        config = json.loads((ROOT / "src/config.json").read_text())
        self.assertLessEqual(signoff, 1e9 / 60_000_000)
        self.assertLess(config["CLOCK_PERIOD"], signoff)

    def test_workflows_for_the_0x22_chip_restore_it(self):
        # The old manual layout runs need the exact released commit: start them on the v1.0.0 tag.
        own = {"gds", "checks", "docs", "upstream-canary", "fpga", "gds-g1", "gds-g2", "gds-sram"}
        for path in (ROOT / ".github/workflows").glob("*.yaml"):
            t = path.read_text()
            want = 0 if path.stem in own else t.count("uses: actions/checkout@")
            self.assertEqual(t.count("tools/use_0x22.py --in-place"), want, path.name)
            for ref in re.findall(r"^\s*(?:-\s*)?uses:\s*([^\s#]+)", t, re.M):
                self.assertRegex(ref, r"@[0-9a-f]{40}$", path.name)

    def test_in_place_is_refused_outside_ci(self):
        import os
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
        r = subprocess.run([sys.executable, str(ROOT / "tools/use_0x22.py"), "--in-place"], env=env, capture_output=True)
        self.assertNotEqual(r.returncode, 0)

    @staticmethod
    def starts(name, pattern):
        """As GitHub reads a path filter: * stays inside one folder, ** does not."""
        return re.fullmatch(re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*"), name)

    INPUTS = """if 1:
        import os, sys
        seen = set()
        def note(event, args):
            if event == "open" and isinstance(args[0], (str, os.PathLike)): seen.add(os.path.abspath(args[0]))
        sys.addaudithook(note)
        from experiments.two_channel.flow import official
        made = official.files()
        seen |= {m.__file__ for n, m in list(sys.modules.items()) if n.split(".")[-1] in ("rtl", "official", "route")}
        print(" ".join(made))
        print(*(os.path.relpath(p).replace(os.sep, "/") for p in seen if p.startswith(os.getcwd() + os.sep)))"""

    def test_a_changed_input_starts_them(self):
        """The checks start on a change of every source of the chip, the official build on a change of every file
        that official.py writes."""
        run = subprocess.run([sys.executable, "-c", self.INPUTS], cwd=ROOT, check=True, capture_output=True, text=True)
        made, seen = map(str.split, run.stdout.splitlines())
        sources = [f for f in seen if f.endswith((".v", ".vh", ".sdc", ".tcl", ".json", ".yaml", ".md", "rtl.py", "official.py", "route.py"))
                   and not f.startswith("experiments/routed_pareto/")]         # local layouts only
        self.assertGreater(len(sources), 20)
        for name, files in (("checks", sources + made), ("gds", made)):
            text = (ROOT / f".github/workflows/{name}.yaml").read_text().split("permissions:")[0]
            filters = re.findall(r"- '([^'!]\S*)'", text)
            self.assertEqual([f for f in files if not any(self.starts(f, x) for x in filters)], [], name)


if __name__ == "__main__":
    unittest.main()
