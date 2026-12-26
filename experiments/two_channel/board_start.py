"""Record what Tiny Tapeout's own board software does to the pins when it selects this chip.

    python -m experiments.two_channel.board_start --sdk DIR --app DIR

DIR are checkouts of tt-micropython-firmware (with submodules) and tt-commander-app; see
experiments/startup_order/README.md. test/test_two_channel_start.py replays the record.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECORD = Path(__file__).with_name("board_start.json")
STARTS = {"select": "enable() after power-up", "select_again": "enable() a second time",
          "app_select": "Commander app, select", "app_reset": "Commander app, select and Reset (R)"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sdk", type=Path, required=True)
    p.add_argument("--app", type=Path, required=True)
    a = p.parse_args()
    head = lambda d: subprocess.check_output(["git", "-C", d, "rev-parse", "HEAD"], text=True).strip()
    record = {"tt-micropython-firmware": head(a.sdk), "tt-commander-app": head(a.app), "starts": {}}
    for name in STARTS:
        out = subprocess.run([sys.executable, "-B", ROOT / "experiments/startup_order/sdk_trace.py", name, "--sdk", a.sdk, "--app",
                              a.app, "--guide", ROOT / "docs/programming.md"], check=True, text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL).stdout
        record["starts"][name] = [row for row in out.splitlines() if row.split()[0] not in ("scenario", "read_uo_out", "free_clock")]
    RECORD.write_text(json.dumps(record, indent=1) + "\n")


if __name__ == "__main__":
    main()
