"""Resimulate the worst recorded schedules from both command folds."""
import argparse
import gzip
import json
from pathlib import Path

from rank_schedules import EVIDENCE, HERE, ROOT, load_frozen
from verify import fresh_directory, run


def replay(out, pdk, verilator):
    selection = json.loads((ROOT / "evidence/E0069-spi-test-selection/result.json").read_bytes())
    names = sorted({name for fold in selection["folds"].values()
                    for result in fold["results"].values() for name in result["worst_cases"]})
    checksums = json.loads((EVIDENCE / "manifest.json").read_bytes())["retained_sha256"]
    schedules = load_frozen("stress-cases.json.gz", checksums)
    cases = {name: schedules[name] for name in names}
    if not cases or not run(out, HERE / "target.asm", cases, pdk, 1, verilator):
        raise ValueError("Worst-case replay failed")
    backend = json.loads((out / "result.json").read_bytes())["backend"]
    runs = load_frozen("runs.json", checksums)
    original, = (r for r in runs if r["variant"] == "selected" and r["suite"] == "stress"
                 and r["report"]["backend"] == backend)
    frozen = load_frozen(original["pins"], checksums)
    fresh = json.loads(gzip.decompress((out / "pins.json.gz").read_bytes()))
    if fresh != {name: frozen[name] for name in names}:
        raise ValueError(f"{backend} public pin trace differs from E0056")
    print(f"{backend}: reproduced {len(names)} complete public pin traces")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verilator", action="store_true")
    mode.add_argument("--pdk", type=Path, help="directory containing the E0056 pinned cell models")
    args = parser.parse_args()
    replay(fresh_directory(args.out), args.pdk, args.verilator)
