# SPDX-License-Identifier: Apache-2.0
"""Invert the packed E0093/E0094 inputs, then probe one image in the pin model.

This reads stimulus and loader records, not HDL output. No packet generator,
endpoint compiler, peer, monitor or certificate is imported.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
from itertools import islice
import json
from pathlib import Path
import struct
from typing import NamedTuple

from experiments.protocol_pack.run import ROOT, digest, fresh_output, require
from experiments.resident_io.traces import Trace
from tools.assembler import json_bytes
from tools.production_sram import verify

OUT, IN, NAK = 0xE1, 0x69, 0x5A
SE0, K, J, SE1 = range(4)
FIXED = 63 | (10 << 7)
MONITOR = "evidence/E0093-token-stream/result.json"
ENDPOINT = "evidence/E0094-token-reply/result.json"


class Token(NamedTuple):
    field: int       # Time order, first field bit at bit 15 of the sweep index.
    payload: int     # Address in bits 0..6, endpoint in bits 7..10.
    valid: bool
    stuffed: tuple[int, ...]


def unpack(n, packed):
    value = int(packed, 16)
    require(35 <= n <= 38 and 0 <= value < 1 << (2*n), "bad packed width")
    return [(value >> (2*i)) & 3 for i in range(n)]


def recover(cells, pid):
    """Decode NRZI first, remove stuffed *transitions* through the EOP boundary."""
    require(cells[-3:] == [SE0, SE0, J], "missing EOP")
    previous, ones, bits, skipped = J, 0, [], []
    for at, symbol in enumerate(cells[:-3]):
        require(symbol in (J, K), "invalid differential symbol")
        bit = int(symbol == previous)
        previous = symbol
        if ones == 6:
            require(bit == 0, "missing stuffed transition")
            skipped.append(at)
            ones = 0
        else:
            bits.append(bit)
            ones = ones+1 if bit else 0
    require(ones < 6, "missing final stuffed transition")
    require(len(bits) == (16 if pid == NAK else 32), "bad packet length")
    header = sum(bit << i for i, bit in enumerate(bits[:16]))
    require(header == (pid << 8 | 0x80), "wrong SYNC or PID")
    return bits[16:], tuple(skipped)


def decode(cells, pid):
    bits, skips = recover(cells, pid)
    # USB-IF crcdes.pdf pp. 2-5. Shift all 16 bits, including the received CRC,
    # through a left-shifting register. The good residue in this ordering is 01100.
    q, field = 31, 0
    for bit in bits:
        feedback = (q >> 4) ^ bit
        q = ((q << 1) & 31) ^ (5 if feedback else 0)
        field = (field << 1) | bit
    payload = sum(b << i for i, b in enumerate(bits[:11]))
    return Token(field, payload, q == 12, skips)


def monitor_sweep(rows):
    addresses, sizes = Counter(), Counter()
    across = final = count = 0
    for row in rows:
        n, wire, label, verdict = row.split()
        cells = unpack(int(n), wire)
        token = decode(cells, OUT)
        require(token.field == count == int(label, 16) and token.valid == int(verdict),
                f"OUT field or verdict mismatch at {count}")
        if token.valid:
            addresses[token.payload] += 1
            sizes[len(token.stuffed)] += 1
            # OUT ends in three ones. Three more force a transition in cell 19.
            across += 19 in token.stuffed
            final += len(cells)-4 in token.stuffed
        count += 1
    require(count == 65536 and addresses == Counter(range(2048)), "incomplete OUT sweep")
    return dict(fields=count, valid=len(addresses), valid_stuffed={str(k): v for k, v in sizes.items()},
                pid_boundary_stuffed=across, final_stuffed=final)


def program_bytes(boot):
    """Invert public byte writes, checking bank selection, readback and direction."""
    require(len(boot) in (1018, 1042, 1066), "bad loader length")
    size = (len(boot)-42)//8  # Two passes with 16 bank selects each, plus 10 control ticks.
    rows = iter(boot)

    def step(*expected):
        require(next(rows, None) == bytes(expected), "loader transaction mismatch")

    step(0, 0, 0, 0, 0, 0)
    step(2, 0x67, 0, 0x22, 0, 0)
    data = bytearray()
    for reading in (False, True):
        for i in range(4*size):
            bank, offset = divmod(i, 32)
            if offset == 0:
                step(3, 0xE5, bank, 0, bank, 0)
            if reading:
                step(2, 0x80+offset, 0, 0, data[i], 255)
            else:
                row = next(rows)
                require(len(row) == 6 and row == bytes((3, 0xC0+offset, row[2], 0, row[2], 0)),
                        "invalid byte write")
                data.append(row[2])
    for reg, value in ((0, size), (1, 0), (4, 0)):
        step(3, 0xE0+reg, value, 32, value, 0)
        step(2, 0xA0+reg, 0, 32, value, 255)
    for _ in range(2):
        step(2, 0, J, 32, 0, 0)
    return bytes(data)


def check_nak(wave):
    """Recover SYNC, NAK and EOP, then account for every transition and release."""
    require(len(wave) == 633, "NAK duration")
    cells = [wave[(i*100+50)//3] for i in range(19)]
    recover(cells, NAK)
    changes = [i for i in range(1, len(wave)) if wave[i] != wave[i-1]] + [len(wave)]
    expected = [i for i in range(1, 19) if cells[i] != cells[i-1]] + [19]
    require(len(changes) == len(expected) and all(abs(3*t-100*i) <= 3
            for t, i in zip(changes, expected)), "NAK transition or phase error")


def matcher(data):
    """Read paired WAIT_PINs as a packet. Derive first drive relative to cell 15."""
    words = struct.unpack(f"<{len(data)//4}I", data)
    require(len(words) in (122, 125, 128) and words[:3] == (0xC500FFFF, 0x4000000D, 0x66000003),
            "unexpected RX entry")
    drain = len(words)-26
    reply = drain+4
    require(words[reply:reply+2] == (0x64000003, 0x00030301), "unexpected TX entry")
    # The first two cells repeat three times. PC 35 reacquires a K edge.
    rx = iter(words[3:9]*3 + words[9:drain])
    elapsed, cells = 16, []
    for i in range(35+(len(words)-122)//3):
        low, high = next(rx), next(rx)
        level_mask = 1 << 26
        require((low & ~level_mask) == (0xC1000000 | drain << 16), "bad K pin check")
        elapsed += 2
        if high == (0xC9000070 | reply << 16):
            # The last high bit is checked by waiting for low and timing out.
            require(next(rx, None) is None, "early reply guard")
            cells.append(2 | (low >> 26 & 1))
            elapsed += 112
            break
        require((high & ~level_mask) == (0xC9000000 | drain << 16), "bad J pin check")
        cells.append((low >> 26 & 1) | (high >> 25 & 2))
        if i == 14:
            require(elapsed == 485 and next(rx) == (0xC500001E | drain << 16), "missing relock")
            elapsed = 1
        delay = next(rx)
        require(delay >> 16 == 0x4000, "missing RX delay")
        elapsed += 1 + (delay & 65535)
    else:
        raise ValueError("missing guard")
    # One TX LOOP instruction plus two synchronizer ticks.
    return decode(cells, IN), elapsed+3


# E0094 first sends one unrelated token, then 19 addressed timings per load.
TIMINGS = [(200, 0)] + [(num, phase) for num in (196, 197, 200, 203)
                        for phase in range(0, 6, 1 if num & 1 else 2)] + [(204, 0)]
GRID_END = 2048*len(TIMINGS)


def endpoint_sweep(rows):
    images, sizes = sha256(), Counter()
    loads = count = replies = edges = 0
    gaps = Counter()
    fixed_boot = clean = None
    for row in rows:
        load, n, wire, num, phase, verdict = row.split()
        load, n, num, phase = map(int, (load, n, num, phase))
        cells = unpack(n, wire)
        token = decode(cells, IN)
        if count < GRID_END:
            who, case = divmod(count, len(TIMINGS))
            require(token.valid and token.payload == (who ^ int(case == 0)), "IN timing grid payload")
            require((num, phase) == TIMINGS[case], "IN timing grid point")
        else:
            who, case = FIXED, count-GRID_END
            require((token.field, num, phase) == (case//3, 200, 2*(case % 3)), "IN fixed sweep")
        require(bool(load) == (case == 0), "unexpected program change")
        if load:
            require(load in (1018, 1042, 1066), "unexpected load size")
            boot = [bytes.fromhex(line.decode("ascii")) for line in islice(rows, load)]
            data = program_bytes(boot)
            expected, delay = matcher(data)
            require(expected.valid and expected.payload == who, f"wrong matcher at load {loads}")
            if count < GRID_END:
                images.update(sha256(data).digest())
                sizes[len(data)//4] += 1
                if who == FIXED:
                    fixed_boot = boot
            else:
                require(boot == fixed_boot, "fixed image differs from grid")
            edges += load+6
            loads += 1
        addressed = token.valid and token.payload == who
        require(int(verdict) == addressed == (expected.field == token.field), f"IN verdict {count}")
        if addressed:
            start = (15*num+phase)//6 + delay
            gaps[start - ((n-1)*num+phase)//6] += 1
            edges += start + 633
            replies += 1
            if count >= GRID_END and phase == 0:
                clean = cells
        else:
            edges += (n*num+phase)//6
        edges += 260
        count += 1
    require(count == 237568 and loads == 2049 and replies == 38915 and clean is not None,
            "incomplete IN sweep")
    return dict(packets=count, loads=loads, replies=replies, edges=edges, min_ticks=min(gaps),
                max_ticks=max(gaps), words={str(k): v for k, v in sizes.items()},
                image_sequence_sha256=images.hexdigest()), fixed_boot, clean


def trial(boot, request, retry, override=(), collision=False):
    """Replay the captured load, a perturbed transaction and a clean retry."""
    t = Trace()
    for flags, ui, pins, status, value, oe in boot:
        actual = t.edge(pins, ui=ui, reset=not (flags & 2), enable=flags & 1)
        require(actual == (status, value, oe), "model boot mismatch")
    t.run([J]*6)

    def transaction(host, force, conflict):
        received = t.run(host)
        require(not any(row.oe for row in received), "drive during request")
        tail = []
        for i in range(100+633+260):
            signal = J
            if i < len(force):
                signal = force[i]
            elif tail and tail[-1].oe:
                signal = SE1 if conflict else tail[-1].value
            row = t.edge(signal)
            require(row.status & 32 and row.status >> 6 != 3, "model fault")
            tail.append(row)
        ticks = sum(bool(r.oe) for r in tail)
        for i, row in enumerate(tail):
            if ticks and 100 <= i < 733:
                require(row.oe == 3, "late, interrupted or short drive")
            else:
                require(row.oe == row.value == 0, "unexpected drive")
        if ticks:
            check_nak([r.value for r in tail if r.oe])
        halted = next((i for i, row in enumerate(received+tail) if row.halted), None)
        return ticks, halted

    ticks, halt = transaction(request, override, collision)
    following, _ = transaction(retry, (), False)
    return dict(drive_ticks=ticks, halt_tick=halt, next_drive_ticks=following)


def challenge(boot, cells):
    """All perturbations here are outside the clean digital fixture."""
    token = decode(cells, IN)
    require(token.valid and token.payload == FIXED and len(cells) == 37, "wrong challenge target")
    wave = [v for i, v in enumerate(cells) for _ in range((i+1)*100//3 - i*100//3)]
    require(len(wave) == 1233 and wave[1133:1200] == [SE0]*67, "wrong EOP interval")
    cases = {}

    def probe(name, ticks, request=wave, *, force=(), collision=False, halt=None):
        result = trial(boot, request, wave, force, collision)
        require(result == dict(drive_ticks=ticks, halt_tick=halt, next_drive_ticks=633 if halt is None else 0),
                f"changed sensitivity for {name} {result}")
        cases[name] = result

    probe("clean", 633)
    for name, symbol in (("K", K), ("SE0", SE0), ("SE1", SE1)):
        probe("before_drive_"+name, 633 if symbol == SE1 else 0, force=[symbol]*100)
    for lead in range(1, 5):
        probe(f"K_at_drive_minus_{lead}", 633 if lead <= 3 else 0, force=[J]*(100-lead)+[K])
    probe("SE1_readback_while_driven", 633, collision=True)
    missing = wave[:1133] + [J]*100
    probe("no_EOP", 0, missing)
    for name, symbol in (("K", K), ("SE0", SE0)):
        for times in ((1150,), (1184,), (1150, 1184)):
            changed = missing.copy()
            for at in times:
                changed[at] = symbol
            probe(name+"_"+"_".join(map(str, times)), 633 if len(times) == 2 else 0, changed,
                  halt=1188 if times == (1184,) else None)
    return dict(payload=FIXED, period_ticks="100/3", phase=0, eop_interval=[1133, 1200],
                token_ticks=len(wave), drive_offset_from_token_end=100, cases=cases)


def run(monitor, endpoint, out, compare=None):
    production = verify()
    reports = [json.loads((ROOT / path).read_bytes()) for path in (MONITOR, ENDPOINT)]
    sources = [MONITOR, ENDPOINT, "experiments/token_crosscheck.py"]
    inputs = {name: digest(ROOT / name) for name in sources}
    for report in reports:
        require(report["production"] == production, "production identity changed")
        for name, expected in report["inputs"].items():
            require(digest(ROOT / name) == expected, f"changed input {name}")
    population, campaign = reports[0]["population"], reports[1]["exhaustive"]
    raw_out = (monitor / "sweep.txt").read_bytes()
    raw_in = (endpoint / "exhaustive.txt").read_bytes()
    require(sha256(raw_out).hexdigest() == population["inputs_sha256"], "changed E0093 input")
    require(sha256(raw_in).hexdigest() == campaign["stimulus_sha256"], "changed E0094 input")
    observed = monitor_sweep(BytesIO(raw_out))
    measured, boot, clean = endpoint_sweep(BytesIO(raw_in))
    require(all(population[k] == v for k, v in observed.items() if k != "pid_boundary_stuffed"),
            "E0093 population mismatch")
    reference = {**campaign, **reports[1]["certificate"]}
    require(all(reference[k] == v for k, v in measured.items()), "E0094 campaign mismatch")
    result = dict(schema="token-crosscheck-v1", status="PASS_TOKEN_CROSSCHECK_MODEL",
                  production_profile_sha256=production["profile_sha256"], inputs=inputs,
                  monitor=dict(observed, inputs_sha256=population["inputs_sha256"]),
                  endpoint=dict(measured, stimulus_sha256=campaign["stimulus_sha256"]),
                  challenge=challenge(boot, clean))
    require(production == verify() and all(digest(ROOT / k) == v for k, v in inputs.items())
            and all(digest(ROOT / k) == v for r in reports for k, v in r["inputs"].items()),
            "inputs changed during run")
    data = json_bytes(result)
    if compare:
        require(data == compare.read_bytes(), "crosscheck receipt mismatch")
    path = fresh_output(out) / "result.json"
    path.write_bytes(data)
    print(result["status"], path)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--monitor", type=Path, required=True, help="E0093 directory with sweep.txt")
    cli.add_argument("--endpoint", type=Path, required=True, help="E0094 directory with exhaustive.txt")
    cli.add_argument("--out", type=Path, required=True, help="new directory below build/")
    cli.add_argument("--compare", type=Path, help="match a retained crosscheck result.json")
    opts = cli.parse_args()
    run(opts.monitor, opts.endpoint, opts.out, opts.compare)
