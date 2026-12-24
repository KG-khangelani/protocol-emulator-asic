# SPDX-License-Identifier: Apache-2.0
"""Load, interrupt and retry a variable-clock SPI exchange in software on v1."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

PACKED = Path(__file__).name == "__main__.py"
ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not PACKED:
    sys.path.insert(0, str(ROOT))

from experiments.resident_io.traces import Trace, check
from experiments.spi_window import peer
from experiments.spi_window.graph import Graph
from tools.assembler import artifacts, assemble, json_bytes
from tools.demo_replay import Trial, waveform

# Independent choices on the low and high halves. The lower endpoint is 15.
PROFILES = {"exact": 16, "compact": 21, "four": 22, "adaptive": 23}
REFERENCE = "721e711c28c81638a1c1dc9139f210607f80efe9fac579ce7cd58245b69cfe57"
DEFAULT = (15, 22, 21, 16, 17, 20, 19, 18)*2


def library():
    if PACKED:
        with ZipFile(Path(__file__).parent) as archive:
            raw = archive.read("result.json")
            sources = {k: archive.read("firmware/"+k+".asm").decode("ascii") for k in PROFILES}
    else:
        from experiments.spi_window import run
        from tools.verify_resident_research import digital
        from tools.production_sram import verify
        digital(112, run.EVIDENCE, verify())
        raw = run.EVIDENCE.read_bytes()
        sources = {"exact": run.spi().source, "compact": run.firmware.seven().source,
                   "four": run.firmware.four().source, "adaptive": run.firmware.production().source}
    check(sha256(raw).hexdigest() == REFERENCE, "changed E0112 record")
    return raw, sources


def choose(profile, widths):
    check(len(widths) in (1, 2, 16) and all(type(w) is int for w in widths),
          "use one width, a repeated low/high pair, or all sixteen widths")
    widths = tuple(widths)*(16//len(widths))
    check(profile == "auto" or profile in PROFILES, "unknown profile")
    # Prefer the exact waveform first, then four classes. Compact is an
    # explicit option for a caller who wants the most remaining words.
    keys = ("exact", "four", "adaptive") if profile == "auto" else (profile,)
    for name in keys:
        if 15 <= min(widths) and max(widths) <= PROFILES[name]:
            return name, widths
    raise ValueError("outside the selected profile's measured interval")


def program(name, tx, records, templates):
    check(type(tx) is int and 0 <= tx <= 255, "reply must be a byte")
    source = templates[name]
    check(source.count(".data TX0 0xa5") == 1, "unexpected payload declaration")
    source = source.replace(".data TX0 0xa5", f".data TX0 {tx:#04x}")
    image = assemble(source)
    row = records[name]
    check(image["binary_sha256"] == row["binary_sha256"] and image["idle_inputs"] == 4 and
          image["payloads"] == {"TX0": tx, "TX1": 0} and row["implementation"] == "v1",
          "unverified program")
    g = Graph(image)
    limits = (15, PROFILES[name])
    timing = peer.transfer(g, limits, limits, exact=name == "exact")
    check(timing == row["success"] and peer.safety(g) == row["safety"] and
          all(row[k] == v for k, v in g.record().items()), "controller certificate mismatch")
    return source, image, timing


def wire(byte, widths):
    return [((byte >> (7-i//2) & 1) << 1) | i % 2 for i, n in enumerate(widths) for _ in range(n)]


def simulate(name, widths, image, request, cut):
    check(type(request) is int and 0 <= request <= 255, "request must be a byte")
    tx = image["payloads"]["TX0"]
    cut = sum(widths) if cut == "last" else cut
    check(type(cut) is int and (cut == 0 or 5 <= cut <= sum(widths)), "cut must be 0 or 5 through the last fall")
    trace = Trace()
    cost = trace.load(name, image)
    trace.run([4]*5)
    release = None
    if cut:
        old = wire(255-request, widths)[:cut]
        trace.run(old)
        gap = trace.run([4 | old[-1]]*4 + [4]*4)
        release = next((i+1 for i, p in enumerate(gap) if p.oe == 48), None)
        check(release and release <= 6 and all(not r.halted and not r.value & 48 for r in gap)
              and all(p.oe == 48 for p in gap[release-1:]), "failed abort or re-drive")
    rows = trace.run(wire(request, widths)+[0]*16+[4]*10)
    miso = 0
    for rise in list(accumulate(widths))[::2]:
        bit = rows[rise].value >> 3 & 1
        check(all(p.oe == 56 and p.value == 8*bit for p in rows[rise-3:rise+3]), "MISO aperture")
        miso = 2*miso + bit
    off = next((i for i, p in enumerate(rows[sum(widths):]) if p.oe == 48), None)
    check(miso == tx and off is not None and off <= 7 and all(p.oe == 48 for p in rows[sum(widths)+off:])
          and all(not p.halted and not p.value & 48 for p in rows[:sum(widths)+16])
          and rows[-1].value == 16 and rows[-1].halted, "bad SPI success")
    rx = trace.edge(4, ui=0x62).status
    check(rx == request and trace.edge(4, ui=0x63).status == 1, "stale RX on retry")
    return trace, dict(profile=name, words=len(image["words"]), low_high_pairs=list(zip(widths[::2], widths[1::2])),
                       cut=cut, release_samples=release, request=request, rx=rx, reply=tx, miso=miso,
                       final_release_offset=off, done=True, halted=True, load_edges=cost,
                       public_edges=len(trace.records)//6, program_sha256=image["binary_sha256"])


def example(lib, profile, widths, reply, request, cut, out=None):
    raw, templates = lib
    name, widths = choose(profile, widths)
    source, image, timing = program(name, reply, json.loads(raw)["model"], templates)
    trace, result = simulate(name, widths, image, request, cut)
    result.update(status="PASS_SPI_MODEL", contract=timing)
    if out is not None:
        out.mkdir(parents=True, exist_ok=False)
        for file, data in artifacts(image).items():
            (out / file).write_bytes(data)
        (out / "program.asm").write_bytes(source.encode("ascii"))
        (out / "result.json").write_bytes(json_bytes(result))
        trace.write(out / "public.hex")
        clip = result["load_edges"]
        end = result["public_edges"]
        waveform(out / "spi.vcd", "spi", trace.records, Trial("E0112", name, name, 0, end, clip, end-clip))
    return result


def describe(data):
    timing = data["contract"]
    lo, hi = timing["low"]
    interval = "exact" if timing["exact"] else "sampling window"
    lines = [f"{data['status']}   {data['profile']}   {data['words']}/128 words   "
             f"{lo}..{hi} ticks per half   {interval}"]
    if data["cut"]:
        lines.append(f"Interrupted 0x{255-data['request']:02X} at tick {data['cut']}. "
                     f"MISO released on public sample {data['release_samples']}.")
    lines.append(f"Request 0x{data['request']:02X}   RX 0x{data['rx']:02X}   "
                 f"Reply 0x{data['reply']:02X}   MISO 0x{data['miso']:02X}   DONE + HALT")
    lines.append(f"{data['load_edges']} load clocks, {data['public_edges']} total. "
                 f"Final release at fall +{data['final_release_offset']}.")
    return "\n".join(lines)


# Public pin slices from E0112, including TX0 setup, both requests and both status reads.
SLICES = {
    "legacy": "0516d1aa2211e4414edb63edb6eb7ac104c56f2f2b0d8db823448578755e9973",
    "wide": "8a5313ff96d2f61075767de267e92e7ead361ba48386544b87f0c0dfee22ceec",
}


def captured(raw):
    """Recover the shared failing case. No experimental words are exported."""
    if PACKED:
        with ZipFile(Path(__file__).parent) as archive:
            clips = {k: archive.read("traces/"+k+".bin") for k in SLICES}
    else:
        from experiments.spi_window import run
        images, graphs = run.collection()
        clips = {}
        for k in SLICES:
            trace, measured = run.public.probes(k, images[k], graphs[k], run.BOUNDS.get(k))
            reference = json.loads(raw)["model"][k]
            check(trace.summary() == reference["trace"] and measured == reference["public"],
                  "different public campaign")
            start = trace.offsets["cut-66-1056"]
            end = min((n for n in trace.offsets.values() if n > start), default=len(trace.records)//6)
            clips[k] = bytes(trace.records[6*start:6*end])
    check(all(len(v) == 6*1356 and sha256(v).hexdigest() == SLICES[k] for k, v in clips.items()),
          "changed pin capture")
    return clips


def compare_retry(clips, out=None):
    """Decode external observations only. t=0 is CS rising instead of the last fall."""
    result = {}
    cut = 8+1056
    common = None
    for name, data in clips.items():
        cmd, ui, pins, status, value, oe = (data[j::6] for j in range(6))
        if common is None:
            common = cmd, ui, pins
        check(common == (cmd, ui, pins) and set(cmd[8:]) == {3} and
              ui[-2:] == b"\x62\x63" and set(ui[8:-2]) == {0} and
              pins[8:cut] == bytes(wire(0x69, (66,)*16)) and pins[cut:cut+8] == bytes([7]*4+[4]*4) and
              pins[cut+8:cut+264] == bytes(wire(0x96, (16,)*16)), "changed interruption")
        release = next(i+1 for i, v in enumerate(oe[cut:cut+8]) if not v & 8)
        done = next(i for i, v in enumerate(value[cut:]) if v & 16)
        halt = next(i for i, v in enumerate(status[cut:-2]) if v >> 6 == 2)
        check((release, done, halt, status[-2], status[-1]) ==
              ((5, 6, 7, 0x69, 1) if name == "legacy" else (5, 283, 284, 0x96, 1)), "retry mismatch")
        result[name] = dict(release_sample=release, done_offset=done, halt_offset=halt,
                            rx=status[-2], valid=status[-1], fresh=status[-2] == 0x96)
    if out is not None:
        out.mkdir(parents=True, exist_ok=False)
        (out / "comparison.json").write_bytes(json_bytes(result))
        for name, data in clips.items():
            # Align both traces. Start eight clocks before the cut, leaving two status reads visible.
            waveform(out / (name+".vcd"), "spi", data,
                     Trial("E0112", name, name, 0, 1356, cut-8, 1356-cut+8))
    return result


def pack(folder, lib):
    from experiments.protocol_pack.run import fresh_output
    from tools.resident_demo import archive
    raw, sources = lib
    files = {"__main__.py": Path(__file__).read_bytes(), "result.json": raw,
             "README.md": (ROOT / "experiments/spi_window/LAB.md").read_bytes()}
    for k, clip in captured(raw).items():
        files["traces/"+k+".bin"] = clip
    for k, v in sources.items():
        files["firmware/"+k+".asm"] = v.encode("ascii")
    for name in ("tools", "experiments", "experiments/resident_io", "experiments/spi_window"):
        files[name+"/__init__.py"] = b"# SPDX-License-Identifier: Apache-2.0\n"
    for name in ("LICENSE", "tools/assembler.py", "tools/od128_sim.py", "tools/demo_replay.py",
                 "experiments/resident_io/traces.py", "experiments/spi_window/graph.py",
                 "experiments/spi_window/peer.py"):
        files[name] = (ROOT / name).read_bytes()
    package = fresh_output(folder) / "spi-window.zip"
    package.write_bytes(archive(files))
    result = subprocess.run([sys.executable, "-I", "-B", package.name, "--self-test"], cwd=package.parent,
                            check=True, capture_output=True, text=True, timeout=60)
    check(result.stdout.strip() == "PASS_SPI_WINDOW 4 profiles", "incomplete offline replay")
    print(package, sha256(package.read_bytes()).hexdigest())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--profile", choices=("auto", *PROFILES), default="auto")
    cli.add_argument("--widths", nargs="+", type=int, help="one, two or sixteen clock counts")
    cli.add_argument("--request", type=lambda s: int(s, 0), default=0x69)
    cli.add_argument("--reply", type=lambda s: int(s, 0), default=0xa5)
    cli.add_argument("--cut", type=int, default=None, help="cut a different request after N ticks, 0 disables")
    cli.add_argument("--json", action="store_true", help="print the full example and interval as JSON")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--self-test", action="store_true")
    mode.add_argument("--compare-retry", type=Path, help="export two fixed experimental pin traces for a lost retry")
    mode.add_argument("--out", type=Path, help="new folder for firmware, load plan, report and VCD")
    if not PACKED:
        mode.add_argument("--pack", type=Path, help="new build directory for the standalone ZIP")
    args = cli.parse_args()
    try:
        lib = library()
        if not PACKED and args.pack:
            pack(args.pack, lib)
        elif args.compare_retry:
            print(json.dumps(compare_retry(captured(lib[0]), args.compare_retry), indent=2))
        elif args.self_test:
            compare_retry(captured(lib[0]))
            for key, high in PROFILES.items():
                example(lib, key, (15, high), 0x96, 0x5e, "last")
            print("PASS_SPI_WINDOW 4 profiles")
        else:
            widths = args.widths or (DEFAULT if args.profile == "auto" else (15, PROFILES[args.profile]))
            data = example(lib, args.profile, widths, args.reply, args.request,
                           "last" if args.cut is None else args.cut, args.out)
            print(json.dumps(data, indent=2) if args.json else describe(data))
    except (ValueError, OSError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
