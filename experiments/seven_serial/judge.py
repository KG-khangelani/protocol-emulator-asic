# SPDX-License-Identifier: Apache-2.0
"""Judge stored public samples without any simulator, chip model or PDK."""
from __future__ import annotations

import ast
from collections import Counter
from functools import cache
import gzip
from hashlib import sha256
import json
import struct

from experiments.protocol_pack.run import ROOT, require
from tools.spi_four_mode_oracle import assess, timing
from tools.uart_rx_host_service import HostReader
from tools.uart_rx_oracle import expected_schedule
from .cases import trials
from .firmware import LEGACY, catalog, decoder
from .hdl import SPI

# Stored order: status, UIO out, UIO enable, raw RX, valid, full PC, held UO.
ROW = struct.Struct("7B")
STATES = ("RUN", "WAIT", "HALT", "FAULT")
FAULTS = {"missing0": 1, "missing1": 23, "false": 3, "stop0": 22, "stop1": 38}


@cache
def historical_function(file, name):
    """Use the pure functions from the original cocotb tests on a stdlib host."""
    tree = ast.parse(file.read_bytes())
    defs = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name]
    require(len(defs) == 1 and not defs[0].decorator_list, "missing independent oracle")
    env = {"__builtins__": {"len": len, "range": range, "list": list, "int": int}}
    exec(compile(ast.Module(body=defs, type_ignores=[]), str(file), "exec"), env)
    return env[name]


def check_load(case, rows):
    for step, row in zip(case.load(), rows, strict=True):
        pins = dict(zip(("uo_out", "uio_out", "uio_oe"), row))
        require(all(pins[k] == v for k, v in step["expected"].items()),
                f"{case.name} loader {step['action']}")
        require(row[0] == row[6] and row[3:6] == (0, 0, 0), "wrong loader record")
    require(rows[-1][:3] == (0x20, 0, 0), "unclean handoff")


@cache
def spi_archive():
    entries = [json.loads(line) for line in gzip.decompress(SPI.read_bytes()).splitlines()]
    records = [e for e in entries if "trace_sha256" in e]
    require(len(records) == 1052 and sum(r["accepted"] for r in records) == 1048,
            "unexpected SPI reference")
    return records


def spi(case, rows, index):
    p = case.params
    schedule = timing(p["mode"], 2 if p["mode"] & 1 else 3)
    trace = [dict(edge=0, out=0, oe=0, miso=1, rx=0, rx_valid=0, state="RUN")]
    for n, (status, out, oe, raw, valid, _, _) in enumerate(rows, 1):
        trace.append(dict(edge=n, out=out, oe=oe, miso=case.wave[6*n-1] >> 1,
                          state=STATES[status >> 6], rx=raw, rx_valid=valid))
    errors = assess(trace, schedule, p["tx"], p["rx"], p["order"],
                    [s+24 for s in schedule["sample"]])
    kinds = sorted({e["kind"] for e in errors})
    if case.role == "spi":
        original = spi_archive()[index]
        contract = [{k: v for k, v in row.items() if k != "state"} for row in trace]
        body = json.dumps(trace, separators=(",", ":")) + "\n"
        record = dict(name=case.name, **p, words=len(catalog()[case.image]["words"]),
                      accepted=not errors, error_kinds=kinds,
                      reference_equal=sha256(body.encode()).hexdigest() == original["trace_sha256"],
                      trace_sha256=sha256(body.encode()).hexdigest(),
                      contract_trace_sha256=sha256(json.dumps(contract, separators=(",", ":")).encode()).hexdigest())
        require(record == original, f"SPI reference mismatch {case.name}")
    expected = ["received_byte"] if p["profile"] == "edge_only" else ["pins"] if case.role == "stress" else []
    require(kinds == expected, f"{case.name} {kinds} vs {expected}")
    return dict(kinds=kinds, first_edge=errors[0]["edge"] if errors else None, raw=rows[-1][3])


def tx(case, rows):
    p = case.params["period"]
    first, second = case.payloads
    level = historical_function(ROOT / "test/test.py", "uart_tx_level")
    old = case.image == "legacy"
    dips = []
    d7, d17 = 3+8*p, 3+18*p
    first_valid = d7 + (p-1 if old else 1)
    for n, (status, out, oe, data, valid, pc, _) in enumerate(rows, 1):
        if level(n, p, first, second) != out:
            dips.append(n)
        require(oe == 1 and out in (0, 1), f"TX ownership {case.name} {n}")
        require(data == (255 if n > d17 and case.params.get("sentinel") else 0)
                and valid == int(n >= first_valid), f"TX dummy register {n}")
        if n == len(rows):
            require((status, pc) == ((0xaf, 15) if old else (0xa7, 39)), "TX status "+case.name)
        else:
            require(status >> 6 < 2, "premature TX terminal")
    require(len(rows) == 3 + 20*p + int(old), "TX halt timing")
    require(bool(dips) == old, f"TX wire mismatch {case.name} {dips[:2]}")
    if old:
        decode = historical_function(LEGACY, "decode_uart_8n1")
        require(dips[0] == 2 and decode([r[1] for r in rows], p) == [first, second],
                "historical timing sensitivity")
    require(rows[d7-1][3:5] == (0, 0) and rows[d17-1][3:5] == (0, 1),
            "changed eighth-launch probe")
    return dict(mismatch_edges=dips, halt=len(rows), status=rows[-1][0],
                eighth_launch=d7, first_valid=first_valid, decoded=[first, second])


def rx(case, rows):
    p = case.params
    event = p["event"]
    period = p["period"]
    schedule = expected_schedule(period=period, start_quarter=p["phase"])
    c1, c2 = schedule["raw_capture"]
    dummy = schedule["first_data"][0] - int(case.image.startswith("center"))
    gap, latency = p["gap"], p["latency"]
    reader = HostReader(period, gap, latency, (c1-1) % gap or gap)
    pair = list(p["pair"])
    changed = False
    if event == "stress":
        bit, offset = p["pulse"]
        if offset == int(bit == 0 and case.image.startswith("pin")):
            pair[bit//8] ^= 1 << (bit % 8)
            changed = True
    count = {"missing0": 0, "false": 0, "missing1": 1, "stop0": 1, "disable": 1}.get(event, 2)
    fail_at = dict(missing0=2+2*period, missing1=schedule["checked_stop"][0]+1+2*period,
                   false=schedule["checked_start"][0], stop0=schedule["checked_stop"][0],
                   stop1=schedule["checked_stop"][1])
    if event == "disable":
        require(rows[-5:-1] == [rows[-5]]*4 and rows[-1] == (0,)*7, "freeze/reset mismatch")
        rows = rows[:-4]
    for n, (status, out, oe, raw, valid, pc, held) in enumerate(rows, 1):
        active = int(count > 0 and n >= dummy)
        expected = (pair[1], 1) if count == 2 and n >= c2 else (
            (pair[0], 1) if count and n >= c1 else (0, 0))
        require((out, oe, held) == (active, active, 255), f"RX direction/selector {case.name} {n}")
        require((raw, valid) == expected, f"RX lifetime {case.name} {n}")
        if event in FAULTS and n == len(rows):
            require(n == fail_at[event] and pc == FAULTS[event] and status >> 6 == 3,
                    f"{event} wrong fault op or edge")
        elif n >= schedule["halt"]:
            require((status, pc) == (0xa7, 39), f"RX terminal {case.name}")
        else:
            require(status >> 6 < 2, f"early RX terminal {case.name}")
        requests = reader.requests(n)
        if requests:
            copy = any(r != "poll" for r in requests)
            reader.observe(n, requests, status, valid, raw if copy else None)
    if event == "good":
        require(reader.accepted == tuple(pair), f"host rejected {case.name}")
        require(reader.events[0][0] == c1+gap-1+latency < c2 and
                reader.events[-1][0] <= schedule["halt"]+gap-1+latency, "service deadline")
    elif event == "disable":
        require(reader.first == pair[0] and reader.accepted is None, "lost tentative first byte")
        reader.interrupt("disable")
    if event in FAULTS or event == "disable":
        require(reader.rejected and reader.first is None and reader.accepted is None,
                "invalid pair escaped quarantine")
    result = dict(captures=[c1, c2][:count], dummy=dummy if count else None, status=rows[-1][0],
                  edge=len(rows), last_raw=rows[-1][3], valid=rows[-1][4], changed=changed)
    if event == "good":
        result.update(first_copy=reader.events[0][0], accepted=reader.events[-1][0],
                      last_safe=reader.events[0][0] == c2-1)
    if case.name.startswith("late-copy"):
        # Deliberately copy one tick too late. Read only status and valid at
        # the earlier polls, just as an inadmissible host would.
        result["late_reads"] = [[n, rows[n-1][0], rows[n-1][4],
                                 rows[n-1][3] if n >= c2 else None]
                                for n in (c1-1, c2-2, c2, schedule["halt"])]
    return result


def encoding(case, rows):
    if case.image == "plain":
        require(rows[-1] == (0xa3, 1, 1, 255, 1, 3, 0xa3) and
                all(r[0] >> 6 < 2 for r in rows[:-1]), "ordinary split transfer")
    else:
        fault = {"drive_trap": 1, "sample_trap": 2}.get(case.image, 0)
        status = 0xe0 | fault
        high = int(fault == 2)
        require(all(r[0] >> 6 < 2 for r in rows[:fault]) and
                all(r == (status, high, high, 0, 0, fault, status) for r in rows[fault:]),
                f"removed encoding executed as another op {case.name}")
    return dict(status=rows[-1][0], pc=rows[-1][5], raw_valid=rows[-1][4])


def inspect(raw):
    """Re-evaluate every public record. No unconsumed suffix or truncated trace is valid."""
    counts, by_mode, events = Counter(), Counter(), Counter()
    controls, faults, encodings, rx_points = {}, {}, {}, {}
    tx_witness, host, stress = {}, {}, Counter()
    bounds, late = [], []
    offset = load_count = 0
    for case in trials():
        load = len(case.load())
        finish = offset + (load + len(case.wave)//6)*ROW.size
        require(finish <= len(raw), "truncated capture at "+case.name)
        rows = list(ROW.iter_unpack(raw[offset:finish]))
        check_load(case, rows[:load])
        rows = rows[load:]
        offset, load_count = finish, load_count+load
        for n, (status, _, _, _, valid, pc, held) in enumerate(rows, 1):
            if case.wave[n*6-6] & 2:
                require((status & 63) == (32 | (pc & 31)) and
                        pc < len(catalog()[case.image]["words"]) and valid <= 1,
                        "runtime selector "+case.name)
                if case.role != "rx":
                    require(status == held, "mismatched status")
        if case.image in ("tx2", "pin4", "center4") and not any(k == case.image for k, _ in bounds):
            a = offset-len(rows)*ROW.size
            bounds.append((case.image, sha256(raw[a-load*ROW.size:a]).hexdigest()))
        role = case.role
        if role in ("spi", "stress"):
            result = spi(case, rows, counts["spi"])
            if role == "spi":
                by_mode[f'mode{case.params["mode"]}_'+("rejected" if result["kinds"] else "accepted")] += 1
            if result["kinds"]:
                controls[case.name] = result
        elif role == "tx":
            result = tx(case, rows)
            if case.name in ("tx-00", "tx-434-55", "old-16", "tx-rx-overwrite"):
                tx_witness[case.name] = result
        elif role == "rx":
            result = rx(case, rows)
            event = case.params["event"]
            events[event] += 1
            if event == "stress":
                bit, delta = case.params["pulse"]
                key = case.image+"-"+("changed" if result["changed"] else "held")
                stress[key] += 1
                if result["changed"] and case.params["period"] == 4:
                    rx_points.setdefault(case.image, []).append([bit, delta])
            elif event != "good":
                faults[case.name] = result
            elif "late_reads" in result:
                late.append(result["late_reads"])
            elif case.name in ("host-434-1", "center-434-1", "fresh", "rx-96"):
                host[case.name] = result
        else:
            require(role == "encoding", "unknown trial")
            encodings[case.name] = encoding(case, rows)
        counts[role] += 1
    require(offset == len(raw) and len(late) == 2 and late[0] == late[1], "extent or unsafe reader")
    require(counts == dict(spi=1052, stress=6, tx=264, rx=392, encoding=7), "incomplete trials")
    require(by_mode == dict(mode0_accepted=6, mode1_accepted=518, mode1_rejected=2,
                            mode2_accepted=6, mode3_accepted=518, mode3_rejected=2), "SPI coverage")
    return dict(trials=dict(counts), edges=offset//ROW.size, loader_edges=load_count,
                sweep_loads=dict(bounds), spi=dict(original=dict(by_mode), controls=controls),
                tx=dict(exact_wire_and_halt=counts["tx"]-1, first_dummy_valid_lag=1,
                        original_eighth_bit_probe_rejections=counts["tx"]-1, cases=tx_witness),
                rx=dict(events=dict(events), controls=faults, host=host, overwritten=late[0],
                        strobe_tests=dict(stress), observed_offsets=rx_points),
                decoder=dict(**decoder(), trials=encodings))
