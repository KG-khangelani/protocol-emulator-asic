# SPDX-License-Identifier: Apache-2.0
"""All 65,536 independent pairs, two suffixes of the same prefix, then wider variable clocks."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from experiments.dense_store import hdl
from experiments.payload_bound import witness
from experiments.protocol_pack.run import digest, prepare_models, run_cmd
from experiments.resident_io.traces import check
from experiments.staged_rows import model, rtl
from tools.production_sram import verify
from . import firmware

TOP = "tt_um_khangelani_protocol_emulator"
PEER = Path(__file__).with_suffix(".cpp")


def count(period):
    check(period in (16, 434), "invalid period")
    n = 65536
    # Idle + serial frame and gap + accepted trailer and gap + reply.
    overhead = 16+10*period+4+21+period+10*period
    requests = 3 if period == 16 else 2
    if period == 16:
        overhead += 8
        clocks = requests*n*18*16
    else:
        hist = [[0]*10 for _ in range(18)]
        # Accumulate by residues rather than simulating the waveform.
        classes = [len(range(k, 256, 10)) for k in range(10)]
        for a, left in enumerate(classes):
            for b, right in enumerate(classes):
                for i in range(9):
                    for attempt in range(2):
                        hist[2*i][(a+3*b+i+attempt) % 10] += left*right
                        hist[2*i+1][(7*a+9*b+5*i+attempt) % 10] += left*right
        check(all(min(r) > 0 and sum(r) == n*requests for r in hist), "uncovered width")
        clocks = sum(value*(7+pos) for row in hist for pos, value in enumerate(row))
    services = (requests-1)*n
    return dict(pairs=n, services=services, requests=n*requests, retry=n, period=period,
                clocks=services*overhead+clocks+24*n+16)


def build(folder):
    data, lock = rtl.sources(), verify()
    for name, raw in data.items():
        (folder / name).write_bytes(raw)
    lib = prepare_models(folder, lock)
    exe = folder / "exchange"
    command = ["verilator", "--cc", "--exe", "--build", "--timing", "-j", "2", "--top-module", TOP,
               "--Mdir", str(folder / "obj"), "-o", str(exe), "-Wno-TIMESCALEMOD", "-Wno-WIDTHEXPAND",
               "-Wno-WIDTHTRUNC", "-DFUNCTIONAL", "-DSYNTHESIS", f"-I{folder}",
               *(str(lib / n) for n in sorted(lock["model_sha256"])), *(str(folder / n) for n in sorted(data)),
               str(PEER)]
    run_cmd(command, folder, "build", 720)
    check(lock == verify() and all(digest(folder / n) == h for n, h in rtl.identities().items()), "drift")
    return exe


def compare(path=None):
    """Require actual incoming histories and both outgoing signatures of the B1 exclusion."""
    required = witness.certify()
    tails = [witness.continuation(True), witness.continuation(False)]
    left = [witness.serial(a) for a in range(256)]
    right = [witness.spi(b)+b"\x80"*5 for b in range(256)]
    UART = [witness.returning(b) for b in range(256)]
    MISO = [witness.reply(a) for a in range(256)]
    if path is not None:
        observed, prefixes = sha256(), sha256()
        with path.open("rb") as fh:
            for a in range(256):
                for b in range(256):
                    prefix = left[a]+right[b]
                    first = fh.read(len(prefix))
                    check(first == prefix and fh.read(len(tails[0])) == tails[0], ("ACK history", a, b))
                    sent_b = fh.read(160)
                    check(fh.read(len(prefix)) == first and fh.read(len(tails[1])) == tails[1],
                          ("retry history", a, b))
                    sent_a = fh.read(256)
                    check(sent_b == UART[b] and sent_a == MISO[a], ("wrong physical signature", a, b))
                    observed.update(sent_a+sent_b)
                    prefixes.update(first)
            check(not fh.read(1), "surplus pin data")
        check(prefixes.hexdigest() == required["prefix_sha256"] and
              observed.hexdigest() == required["required_sha256"], "G57 comparison")
    return dict(prefix_sha256=required["prefix_sha256"], emitted_sha256=required["required_sha256"],
                histories=65536, outputs_per_history=[256, 160],
                input_samples=65536*sum(len(t)+required["prefix_edges"] for t in tails))


def run(out=None):
    campaigns = {}
    if out:
        folder = out / "pairs"
        folder.mkdir()
        exe = build(folder)
    for period in (16, 434):
        t = model.Trace()
        program = firmware.assemble(period)
        t.load("pairs", program.image)
        row = count(period)
        name = f"p{period}"
        if out:
            load = folder / (name+".hex")
            t.save(load)
            hdl.inspect(load, t.summary())
            record = folder / "pins.bin"
            run_cmd([str(exe), str(load), str(t.summary()["edges"]), str(period), str(record)], folder, name, 3600)
            lines = (folder / (name+".log")).read_text(encoding="ascii").splitlines()
            expected = "PASS B2 pairs={pairs} services={services} period={period} clocks={clocks}".format(**row)
            check([s for s in lines if s.startswith("PASS B2")] == [expected], "wrong pair count")
            hdl.inspect(load, t.summary())
            print(expected, flush=True)
        campaigns[name] = dict(**row, load=t.summary(), binary_sha256=program.image["binary_sha256"])
    return dict(backend="verilator", inputs=rtl.identities(), peer_sha256=digest(PEER), campaigns=campaigns,
                separation=compare(record if out else None))
