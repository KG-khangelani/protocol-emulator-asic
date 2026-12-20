# SPDX-License-Identifier: Apache-2.0
"""Capture or independently audit E0116. All retained checks use the Python stdlib."""
from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output, require
from tools.assembler import json_bytes
from . import hdl, judge, timing
from .firmware import catalog

EVIDENCE = ROOT / "evidence/E0116-seven-serial"
FAILURES = ("first-sweep.sv.gz", "first-sweep.json", "first-sweep.txt")
TEST = ROOT / "test/test_seven_serial.py"


def history(folder):
    """Bind the actual first failure, including the bad expected value in the bench."""
    log = folder / "first-sweep.txt"
    record = json.loads((folder / "first-sweep.json").read_bytes())
    with gzip.open(folder / "first-sweep.sv.gz", "rb") as f:
        bench = f.read(65537)
    require(sha256(bench).hexdigest() == "79a20d4e04174012f2b7ae143bf96c9d5754bf1890e65e389607aa22b95c9e45"
            and record["returncode"] == 1 and record["status"] == "FAILED"
            and record["command"][-1] == "+sweep=2" and record["log_sha256"] == digest(log)
            and "RX pair 00 02 edge 1" in log.read_text(encoding="ascii"), "wrong initial failure")
    return {name: digest(folder / name) for name in FAILURES}


def version_lock():
    tools = json.loads((ROOT / "tools/workbench/toolchain.lock.json").read_bytes())["developer_workbench"]["tools"]
    return {key: tools[key]["expected_output"] for key in ("iverilog", "vvp", "verilator")}


def verify_receipt(receipt, vectors, observation, load_hashes):
    """Require the exact submitted stimulus, backend set, completions and observed pins."""
    standard = hdl.inputs()[0]
    runs = {}
    for key in (*hdl.BACKENDS, *hdl.SWEEPS):
        swept = key in hdl.SWEEPS
        wave = vectors[key if swept else "public"]
        edges = len(wave)//6
        lines = [f"PUBLIC edges={edges}"]
        if swept:
            if key != "tx2":
                lines.append("RETAINED before=0001 after=0002 raw=01")
            lines.append(f"SWEEP profile={1+hdl.SWEEPS.index(key)} pairs=65536")
        runs[key] = dict(backend="verilator" if swept else key, exit=0, edges=edges,
                         stimulus=sha256(wave).hexdigest(), lines=lines,
                         observations=load_hashes[key] if swept else observation)
    expected = dict(**standard, versions=version_lock(), runs=runs)
    require(json_bytes(receipt) == json_bytes(expected), "changed simulator, gate identity, probes or source")
    return expected


def reconstruct(folder):
    folder = Path(folder)
    failure = history(folder)
    vectors = hdl.vectors()
    size = len(vectors["public"])//6 * judge.ROW.size
    with gzip.open(folder / "pins.bin.gz", "rb") as stream:
        raw = stream.read(size+1)
    require(len(raw) == size, "wrong capture size")
    actual = sha256(raw).hexdigest()
    receipt = json.loads((folder / "receipt.json").read_bytes())
    require(all(receipt["runs"][n]["observations"] == actual for n in hdl.BACKENDS),
            "simulator observations changed")
    scores = judge.inspect(raw)
    replay = verify_receipt(receipt, vectors, actual, scores["sweep_loads"])
    analysis = [hdl.HERE / name for name in ("judge.py", "timing.py", "run.py")] + [TEST]
    return dict(schema="seven-serial-v1", status="MEASURED_SEVEN_SERIAL_WITH_UART_DIFFERENCES",
                receipt_sha256=digest(folder / "receipt.json"), observations_sha256=actual,
                analysis_sha256={p.relative_to(ROOT).as_posix(): digest(p) for p in analysis},
                initial_failure=failure, hardware=replay["hardware"], versions=replay["versions"],
                programs={name: dict(words=len(image["words"]), sha256=image["binary_sha256"])
                          for name, image in catalog().items()},
                scores=scores, timing=timing.check(), exhaustive_verilator_pairs={
                    image: 65536 for image in hdl.SWEEPS})


def replay_audit(folder=EVIDENCE):
    result = reconstruct(folder)
    require(json_bytes(result) == (Path(folder) / "result.json").read_bytes(),
            "changed E0116 evidence")
    return result


def compact(source, destination, compare):
    """Check original tool receipts and all raw files before retaining a single shared capture."""
    out = fresh_output(destination)
    common = (source / "capture.bin").read_bytes()
    receipt = json.loads((source / "receipt.json").read_bytes())
    for key in hdl.BACKENDS:
        entry = json.loads((source / f"build-{key}.json").read_bytes())
        require(entry["returncode"] == 0 and entry["status"] == "PASS_COMMAND" and
                entry["log_sha256"] == digest(source / f"build-{key}.log"), "bad build "+key)
    for key in (*hdl.BACKENDS, *hdl.SWEEPS):
        entry = json.loads((source / f"test-{key}.json").read_bytes())
        log = source / f"test-{key}.log"
        run = receipt["runs"][key]
        raw = bytes.fromhex((source / (key+".hex")).read_text(encoding="ascii"))
        vectors = source / ((key if key in hdl.SWEEPS else "public")+".in")
        require(entry["returncode"] == 0 and entry["status"] == "PASS_COMMAND" and
                entry["log_sha256"] == digest(log) and
                [s for s in log.read_text(encoding="ascii").splitlines()
                 if s.startswith(("PUBLIC ", "SWEEP ", "RETAINED "))] == run["lines"] and
                sha256(bytes.fromhex(vectors.read_text(encoding="ascii"))).hexdigest() == run["stimulus"] and
                sha256(raw).hexdigest() == run["observations"] and
                (key in hdl.SWEEPS or raw == common), "bad simulation "+key)
    for name in FAILURES:
        (out / name).write_bytes((EVIDENCE / name).read_bytes())
    (out / "receipt.json").write_bytes(json_bytes(receipt))
    (out / "pins.bin.gz").write_bytes(gzip.compress(common, mtime=0))
    result = reconstruct(out)
    (out / "result.json").write_bytes(json_bytes(result))
    if compare:
        require((out / "result.json").read_bytes() == (EVIDENCE / "result.json").read_bytes(),
                "measured results differ")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    if args.capture and args.out:
        result = compact(args.capture, args.out, args.compare)
    else:
        require(not (args.capture or args.out or args.compare), "capture and out must be supplied together")
        result = replay_audit()
    print(result["status"], result["scores"]["edges"], "public edges per backend")


if __name__ == "__main__":
    main()
