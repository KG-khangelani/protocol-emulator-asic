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

from experiments.frame_unit import official  # noqa: E402
from tools import use_0x22  # noqa: E402


@unittest.skipUnless((ROOT / "src/frame_unit.v").is_file(), "this copy holds the 0x22 chip")
class Entry(unittest.TestCase):
    def test_inputs_equal_their_sources(self):
        for name, raw in official.files().items():
            self.assertEqual((ROOT / name).read_bytes(), raw, name)

    def test_0x22_chip_is_unchanged(self):
        use_0x22.check_base()

    def test_metadata(self):
        info = yaml.safe_load((ROOT / "info.yaml").read_text())
        p = info["project"]
        self.assertEqual((info["yaml_version"], p["tiles"], p["clock_hz"]), (6, "8x4", 60_000_000))
        self.assertEqual({x.name for x in (ROOT / "src").glob("*.v")}, set(p["source_files"]))
        top = "".join((ROOT / "src" / n).read_text() for n in p["source_files"])
        self.assertEqual(len(re.findall(r"\bmodule\s+" + p["top_module"] + r"\b", top)), 1)
        self.assertIn("8'h23", top)
        self.assertEqual(set(info["pinout"]), {f"{g}[{i}]" for g in ("ui", "uo", "uio") for i in range(8)})

    def test_clock(self):
        """Signoff judges the real clock; placement and routing aim higher."""
        signoff = float(re.search(r"CLOCK_PERIOD\) ([\d.]+)", (ROOT / "src/signoff.sdc").read_text()).group(1))
        config = json.loads((ROOT / "src/config.json").read_text())
        self.assertLessEqual(signoff, 1e9 / 60_000_000)
        self.assertLess(config["CLOCK_PERIOD"], signoff)

    def test_workflows_for_the_0x22_chip_restore_it(self):
        # The old manual layout runs need the exact released commit: start them on the v1.0.0 tag.
        own = {"gds", "docs", "publish", "upstream-canary", "fpga", "gds-g1", "gds-g2", "gds-sram"}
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


if __name__ == "__main__":
    unittest.main()
