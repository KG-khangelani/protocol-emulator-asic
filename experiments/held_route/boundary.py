# SPDX-License-Identifier: Apache-2.0
"""Independent public-pin expectations at the edges of the reduced decoder."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.traces import Trace, check
from experiments.routed_pareto.audit_routes import sha
from tools.assembler import SCHEMA, TARGET, json_bytes
from tools.production_sram import verify
from . import qualify, route

STEP, HALT = 0xb6400000, 0x80000000
TX = (0x96, 0x63)
PINS = 2  # RX stays high. WAIT_PIN on bit zero always misses a high target.


def rejected():
    # Every single reserved bit in STEP, including DRIVE, SAMPLE and the burst flag.
    serial = [STEP | (1 << i) for i in range(2, 22)]
    # Legal bursts on E0072. Period 16384 overlaps a phase selector.
    serial += [STEP | (1 << 21) | (period << 5) for period in (2, 16384, 32768, 65535)]
    return serial + [STEP | (1 << 23), 0x01000000, 0x40000002, 0x60000001,
                     0x61000101, HALT | 1, 0xc0010000]


def drive(word, index):
    # Unroll the wire contract directly from the payload. No engine model after load.
    bit = (TX[(word >> 1) & 1] >> (7-index if word & (1 << 28) else index)) & 1
    return (0, 0 if bit else 8) if word & 1 else (bit*8, 8)


def vectors():
    trace = Trace()

    def start(name, words):
        raw = b"".join(w.to_bytes(4, "little") for w in words)
        image = dict(schema=SCHEMA, target=TARGET, interface_id=0x22, idle_inputs=PINS,
                     words=[f"{w:08x}" for w in words], binary_sha256=sha(raw),
                     payloads=dict(TX0=TX[0], TX1=TX[1]))
        trace.load(name, image)

    def edge(status, gpio, ui=0):
        trace.records.extend((3, ui, PINS, status, *gpio))

    def terminal(pc, gpio, good):
        status = (0xa0 if good else 0xe0) | pc
        edge(status, gpio)
        edge(status, gpio)
        for ui, value in ((0x66, pc), (0x63, int(good)), (0x62, 255 if good else 0),
                          (0x61, TX[0]), (0x64, TX[1])):
            edge(value, gpio, ui)
        edge(status, gpio)

    # Reject both at the first issue and on the potential RX commit edge.
    for word in rejected():
        for n in (0, 7):
            start(f"reject-{n}-{word:08x}", [STEP]*n+[word, HALT])
            for i in range(n):
                edge(0x21+i, drive(STEP, i))
            terminal(n, drive(STEP, n-1) if n else (0, 0), False)

    # A genuine STEP must still work on either payload, order and output mode.
    for order in (0, 1):
        for flags in range(4):
            word = (STEP ^ (order << 28)) | flags
            start(f"manual-{word:08x}", [word]*8+[HALT])
            for i in range(8):
                edge(0x21+i, drive(word, i))
            terminal(8, drive(word, 7), True)

    # Change only bit 25 in a loop exit. Seven remaining steps are sufficient
    # exactly when the first step survives. The ordinary jump must fault at HALT.
    for timeout in (0, 2):
        for keep in (False, True):
            wait = 0xc5030000 | (int(keep) << 25) | timeout
            start(f"jump-{wait:08x}", [STEP, 0x61000002, wait]+[STEP]*7+[HALT])
            edge(0x21, drive(STEP, 0))
            edge(0x22, drive(STEP, 0))
            for _ in range(timeout):
                edge(0x62, drive(STEP, 0))
            edge(0x23, drive(STEP, 0))
            for i in range(7):
                edge(0x24+i, drive(STEP, i+int(keep)))
            terminal(10, drive(STEP, 6+int(keep)), keep)
    return trace


def expected(data, production):
    trace = vectors().summary()
    return dict(status="PASS_HELD_BOUNDARY", variant=route.NAME, engine_sha256=data["engine"],
                netlist_sha256=data["files"]["nl_v"], production_profile=production["profile_sha256"],
                rejected_words=[f"{w:08x}" for w in rejected()], traces={"boundary": trace},
                backends={b: {"boundary": trace["edges"]} for b in qualify.BACKENDS})


def run(folder, pdk, destination):
    production = verify()
    folder, gate, data = qualify.design(folder)
    result = expected(data, production)
    out = fresh_output(qualify.base.literal(destination))
    path = out / "boundary.hex"
    vectors().write(path)
    qualify.compile_design(folder, gate, out, pdk, production, qualify.references(production)["cell_sha256"])
    for name in qualify.BACKENDS:
        rows = qualify.base.split_replay(out, name, {"boundary": path}, result["traces"])
        check(rows == result["backends"][name], "incomplete public decoder probe")
    qualify.check_vectors(path, result["traces"]["boundary"])
    check(verify() == production and qualify.design(folder)[2] == data, "changed decoder probe")
    (out / "boundary.json").write_bytes(json_bytes(result))
    print(result["status"], result["traces"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--pdk-root", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    run(args.folder, args.pdk_root, args.out)
