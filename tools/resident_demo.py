# SPDX-License-Identifier: Apache-2.0
"""Build and verify an offline Python ZIP from the E0091, E0103 and E0104 replay directories."""
from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from experiments.protocol_pack.run import digest, fresh_output
from tools.assembler import json_bytes
from tools.demo_replay import RECEIPTS, TRIALS, check, validated
from tools.production_sram import verify
from tools.verify_resident_research import EVIDENCE, digital


README = """# Resident firmware replay for interface 0x22

Run the ZIP directly with Python 3.11 or later. No installation, network,
driver, simulator package or external repository is required.

    python -I -B resident-demo.zip
    python -I -B resident-demo.zip --case spi --vcd spi.vcd
    python -I -B resident-demo.zip --case bridge --vcd bridge.vcd

The optional VCD is a small clip in the named case. Use a fresh file.
The waveform shows digital pin values at a nominal 20 ns clock period.
The first comment identifies the original zero-based rising edge.

| Case | What to inspect |
|---|---|
| detector | Seven-clock exposures, two-clock acknowledgements and three-clock alarms |
| serial | All 512 nine-bit symbols classified by parity |
| spi | 244 cuts and a fresh exchange. The waveform shows the last cut and retry. |
| bridge | One load, 1,024 serial decisions followed by externally clocked SPI replies |
| text | A different program selects replies according to printable ASCII |
| retry | Both serial decisions survive repeated deselection |

The player assembles the source, checks binary and load plan, then
compares all three public output bytes at every edge in the chosen
interval. It measures the responses from the matched pins. The SPI
case includes early-bit and malformed input probes. Failing firmware
variants are separate. The counts shown concern its retry section.
The text fixture sends the same value over serial and SPI. See the
assembly for the decision path. Every other case begins at
its own reset and ends before the next independent load.

This is a software replay of measured digital vectors. The original
RTL and functional gate receipts are in records/. E0091, E0103 and
E0104 describe those runs. The ZIP does not contain a netlist or PDK.
It cannot evaluate timing on a physical device. It sends no traffic.

For inspection, open the archive as a ZIP. Each firmware directory
contains the assembly, binary, listing and public loader plan. Each
record stream has six bytes per rising edge in the original order.
The first is 2*rst_n+ena. Then come ui_in, uio_in, expected uo_out,
expected uio_out and expected uio_oe. Refer to TRIALS in __main__.py
for the exact half-open intervals and the clip positions. Expected
outputs are checked only after the model has received its inputs.
The included SHA-256 checks detect changes relative to these records.
They do not authenticate the distributor.

See LICENSE for the Apache 2.0 license.
"""


def payload(campaigns):
    """Pack only explicit names. Never include arbitrary files from a build directory."""
    production = verify()
    files = {"__main__.py": (ROOT / "tools/demo_replay.py").read_bytes(),
             "tools/__init__.py": b"# SPDX-License-Identifier: Apache-2.0\n",
             "README.md": README.encode("ascii")}
    for name in ("LICENSE", "tools/assembler.py", "tools/od128_sim.py"):
        files[name] = (ROOT / name).read_bytes()
    for label in RECEIPTS:
        path, = EVIDENCE.glob(label+"-*/result.json")
        digital(int(label[1:]), path, production)
        files[f"records/{label}.json"] = path.read_bytes()
    for t in TRIALS.values():
        folder = campaigns / t.receipt
        key = f"records/{t.receipt}-{t.stream}.pins"
        if key not in files:
            files[key] = bytes.fromhex((folder / (t.stream+".hex")).read_text(encoding="ascii"))
        for name in ("program.asm", "program.bin", "program.lst", "program.json", "load-plan.json"):
            rel = f"firmware/{t.receipt}-{t.image}/{name}"
            files[rel] = (folder / "firmware" / t.image / name).read_bytes()
        validated(files.__getitem__, t)
    check(production == verify(), "changed production lock")
    return files


def archive(files):
    data = BytesIO()
    with ZipFile(data, "w") as zipped:
        for name, content in sorted(files.items()):
            info = ZipInfo(name, (2026, 12, 20, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zipped.writestr(info, content, compress_type=ZIP_DEFLATED, compresslevel=9)
    return data.getvalue()


def build(campaigns, folder):
    raw = archive(payload(campaigns))
    dest = fresh_output(folder)
    package = dest / "resident-demo.zip"
    with package.open("xb") as f:
        f.write(raw)
    result = subprocess.run([sys.executable, "-I", "-B", package.name], cwd=dest, text=True,
                            stdout=subprocess.PIPE, check=True, timeout=180)
    lines = result.stdout.splitlines()
    check(len(lines) == len(TRIALS)+1 and lines[-1] == f"PASS_PUBLIC_MODEL {len(TRIALS)} cases",
          "incomplete portable replay")
    rows = [json.loads(s) for s in lines[:-1]]
    check([r["case"] for r in rows] == list(TRIALS) and
          all(r["edges"] == TRIALS[r["case"]].stop-TRIALS[r["case"]].first for r in rows),
          "wrong replay coverage")
    report = dict(archive_sha256=digest(package), cases=rows, status="PASS_PORTABLE_REPLAY",
                  edges=sum(r["edges"] for r in rows))
    (dest / "result.json").write_bytes(json_bytes(report))
    print(result.stdout, end="")
    print(report["status"], report["edges"], "edges", package, report["archive_sha256"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--campaigns", type=Path, required=True, help="directory made by verify_resident_research --replay")
    cli.add_argument("--out", type=Path, required=True, help="fresh directory inside build/")
    args = cli.parse_args()
    build(args.campaigns, args.out)
