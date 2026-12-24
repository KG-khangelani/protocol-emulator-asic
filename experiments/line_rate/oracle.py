# SPDX-License-Identifier: Apache-2.0
"""Independent pulse, feedback and full-frame checks at public chip pins."""
from __future__ import annotations

import hashlib

from experiments.resident_io.traces import Trace, check
from tools.assembler import json_bytes
from .frame import compile_frame
from .pipeline import compile_byte


def crc_register(octets):
    """MSB polynomial remainder over the time-ordered bits, including received FCS."""
    q = 0xffffffff
    for octet in octets:
        for bit in range(8):
            feedback = (q >> 31) ^ ((octet >> bit) & 1)
            q = (q << 1) & 0xffffffff
            if feedback:
                q ^= 0x04c11db7
    return q


def decode(samples, half, *, ethernet=True):
    check(len(samples) and len(samples) % (2*half) == 0, "truncated symbol")
    bits = []
    for start in range(0, len(samples), 2*half):
        symbol = samples[start:start+2*half]
        first = symbol[0]
        check(first in (0, 1) and symbol == [first]*half + [first ^ 1]*half, "edge placement")
        bits.append(first ^ int(ethernet))
    return bits


def frame_oracle(samples, payload, *, source=bytes.fromhex("feffffffffff")):
    bits = decode(samples, 2)
    check(len(bits) == 576, "wrong frame length")
    octets = bytes(sum(v << i for i, v in enumerate(bits[k:k+8])) for k in range(0, 576, 8))
    check(octets[:8] == b"\x55"*7+b"\xd5", "prefix")
    check(octets[8:14] == b"\xff"*6 and octets[14:20] == source and octets[20:22] == b"\x88\xb5",
          "MAC or type")
    check(crc_register(octets[8:]) == 0xc704dd7b, "FCS residue")
    check(octets[22:-4] == payload, "wrong payload")
    return octets


def frame_pair(trace, key, program, payload):
    trace.load(key, program.image)
    trace.run([0]*6)
    frames = []
    for _ in range(2):
        block = trace.run([8] + [0]*2687)
        check(not any(r.halted for r in block), "unexpected stop")
        check(all(r.oe == 0 and r.value == 0 for r in block[:4] + block[2308:]), "gap")
        check(all(r.oe == 1 for r in block[4:2308]), "wrong output direction")
        samples = [r.value for r in block[4:2308]]
        frames.append(frame_oracle(samples, payload))
    check(frames[0] == frames[1], "handling a new trigger changed the frame")
    return frames[0]


def frame_campaign(out):
    traces = {"gpio": Trace(), "slots": Trace()}
    table, summary = [], {}
    for name, trace in traces.items():
        sizes, digest = [], hashlib.sha256()
        for fill in range(256):
            payload = bytes([fill])*46
            try:
                instance = compile_frame(payload, bursts=name == "slots")
            except ValueError as exc:
                if name != "gpio" or "frame needs " not in str(exc):
                    raise
                table.append(dict(fill=fill, mode=name, rejected=str(exc)))
                continue
            size = len(instance.image["words"])
            sizes.append(size)
            if name == "gpio":
                check(not any(i["opcode"] == "SHIFT_BURST" for i in instance.image["instructions"]),
                      "serial dependency")
            result = frame_pair(trace, f"{name}_{fill}", instance, payload)
            digest.update(result)
            table.append(dict(fill=fill, mode=name, words=size, fcs=result[-4:].hex(),
                              sha256=instance.image["binary_sha256"], bursts=instance.params["bursts"]))
            if fill in (0x55, 0x69):
                instance.write(out / f"{name}-{fill:02x}")
        trace.write(out / f"{name}.hex")
        summary[name] = dict(trace.summary(), frames=2*len(sizes), minimum=min(sizes),
                             maximum=max(sizes), frame_sequence_sha256=digest.hexdigest())
        print(name, summary[name], flush=True)
    check(len(table) == 512 and summary["slots"]["cases"] == 256, "population")
    data = json_bytes(table)
    (out / "fills.json").write_bytes(data)
    # Search all pairs of eight half-cell windows for a single reference payload.
    compact = compile_frame(b"\x55"*46, search=True)
    compact.write(out / "search-55")
    extra = Trace()
    frame_pair(extra, "compact", compact, b"\x55"*46)
    extra.write(out / "compact.hex")
    summary["compact"] = dict(extra.summary(), program=compact.summary(), slots=compact.params["slots"])
    try:
        compile_frame(bytes(range(46)), search=True)
    except ValueError as exc:
        check("frame needs " in str(exc), "unrelated rejection")
        summary["ramp_rejection"] = str(exc)
    else:
        raise ValueError("the unstructured control now fits")
    summary["survey_sha256"] = hashlib.sha256(data).hexdigest()
    return summary


def serve(trace, value, *, ethernet=False, feedback="direct"):
    """Update a resident TX0 on the public port. Record the closed-loop waveform."""
    check(trace.edge(value, ui=0xe1).oe == 0, "host turn")
    for _ in range(2):
        check(trace.edge(enable=False).oe == 0, "idle flush")
    start, release = (385, 433) if ethernet else (24, 75)
    bits = [(value >> (i if ethernet else 7-i)) & 1 for i in range(8)]
    prev, old, rows = 0, 0, []
    for tick in range(release+2):
        pad = dict(direct=prev, delayed=old, stuck=0)[feedback]
        row = trace.edge(pad)
        old, prev = prev, (row.oe & row.value & 2)
        rows.append(row)
        active = int(ethernet) <= tick < release
        prepared = start-5 <= tick < release
        check(row.oe == int(active) + 2*prepared, ("oe", value, tick, row))
        check(row.halted == (tick == release+1) and row.status & 32 and row.status >> 6 != 3,
              ("halt", value, tick))
        scratch = bits[min((tick-start+5)//6, 7)] if prepared else 0
        check((row.value & 254) == 2*scratch, ("scratch", value, tick))
        if not active:
            check(row.value == 0, "trailing line")
    samples = [row.value & 1 for row in rows]
    if ethernet:
        expected = [1, 0]*31 + [1, 1]
        check(decode(samples[1:start], 3) == expected, "Ethernet preamble or SFD")
    else:
        check(samples[:12] == [0]*12 and samples[72:75] == [0]*3 and
              decode(samples[12:start], 3, ethernet=False) == [1, 0], "Thomas preamble or idle")
    decoded = decode(samples[start:start+48], 3, ethernet=ethernet)
    if feedback == "direct":
        check(decoded == bits, ("byte", value))
    return sum(b << (i if ethernet else 7-i) for i, b in enumerate(decoded))


def byte_campaign(out):
    results = {}
    for mode in ("thomas", "ethernet", "delayed", "stuck"):
        trace = Trace()
        ethernet = mode == "ethernet"
        feedback = mode if mode in ("delayed", "stuck") else "direct"
        p = compile_byte(ethernet=ethernet)
        if feedback == "direct":
            p.write(out / mode)
        trace.load(mode, p.image)
        values = [serve(trace, i, ethernet=ethernet, feedback=feedback) for i in range(256)]
        check(values == ([i//2 for i in range(256)] if mode == "delayed" else
                         [0]*256 if mode == "stuck" else list(range(256))), ("feedback", mode))
        trace.write(out / f"{mode}.hex")
        results[mode] = dict(trace.summary(), bytes_tested=len(values), feedback=feedback,
                             program=p.summary(), correct=sum(a == b for a, b in enumerate(values)))
        print(mode, results[mode]["edges"], "edges", flush=True)
    return results
