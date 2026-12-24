# SPDX-License-Identifier: Apache-2.0
"""Reconstruct the measured histories and compare their decoded G2 transactions."""
from bisect import bisect_left
from collections import Counter, defaultdict
from hashlib import sha256
import json

from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from experiments.seven_i2c import run as seven
from tools.i2c_oracle import DEADLINE, assess, observation_edge
from . import cases, firmware, reference


def judged(rows):
    return [dict(r, t=r["t"]-4) for r in rows[1:]]


def measured(case, line):
    """An exact byte match fixes every public field, payload, binary and change time."""
    rows = reference.simulate(case)
    check(json.dumps(cases.pack(case, rows), separators=(",", ":")).encode() == line,
          ("different model and measured observations", case.name))
    trace = judged(rows)
    report = assess(trace, case.intent)
    errors = sorted({e["kind"] for e in report["errors"]})
    check(errors == list(case.errors), ("different G2 verdict", case.name, errors))
    check(trace[-1]["state"] == "HALT" and trace[-1]["t"] == report["halt"]+800,
          "missing terminal hold")
    return trace, report


def seven_events():
    info = json.loads(seven.EVIDENCE.read_bytes())
    folder = seven.EVIDENCE.parent
    check(info["artifacts"][seven.EVENTS] == digest(folder/seven.EVENTS), "E0115 archive drift")
    raw = seven.unpack(folder)
    check(info["backends"]["icarus"]["events_sha256"] == sha256(raw).hexdigest(),
          "different E0115 histories")
    return raw.splitlines()


def wire(report):
    return [{k: v for k, v in e.items() if k != "t"} for e in report["events"]]


def intervals(trace):
    """Discard timestamps and split the pin changes at each falling SCL edge."""
    segments = [[]]
    previous = None
    for row in trace:
        pins = tuple(row[k] for k in ("bus", "oe", "target_oe", "out", "target_out"))
        if previous == pins:
            continue
        if previous and previous[0] & 1 and not pins[0] & 1:
            segments.append([])
        segments[-1].append(pins)
        previous = pins
    return segments


def compare_pins(old, trace):
    differences = []
    for fall, (a, b) in enumerate(zip(intervals(old), intervals(trace), strict=True)):
        if a != b:
            check([r for r in a if r[0] & 1] == [r for r in b if r[0] & 1],
                  "high-phase ownership changed")
            differences.append(fall)
    return differences


def receive_state(case, trace):
    """Distinguish public valid from partial TAKEs inferred from the executed rows."""
    words = [int(w, 16) for w in firmware.image(case.intent.kind)["words"]]
    takes = 0
    for p, r in zip(trace, trace[1:]):
        if p["pc"] != r["pc"] and words[p["pc"]] & 0x1f00 == 0x1b00:
            takes += 1
        expected = (case.intent.rx, 1) if takes == 8 else (0, 0)
        check((r["rx"], r["rx_valid"]) == expected, "incorrect partial or completed receive")
    return takes


def deadline(case, trace):
    """Check the public branch immediately after the first synchronized hit or expiry."""
    (n, delay), = case.stretches.items()
    release = [r for p, r in zip(trace, trace[1:]) if p["oe"] & 1 and not r["oe"] & 1][n-1]
    pc, start = release["pc"], release["t"]
    hit = observation_edge(delay) if delay is not None else DEADLINE+4
    decision = min(hit, DEADLINE)
    timeout = hit > DEADLINE
    exits = [r for p, r in zip(trace, trace[1:]) if p["t"] >= start and
             p["pc"] in (pc, pc+1) and p["pc"] != r["pc"]]
    if decision > 49920*4:
        mid = exits.pop(0)
        check((mid["t"]-start, mid["pc"], mid["state"]) == (49920*4, pc+1, "RUN"),
              "wrong split or early exit")
    exit_row = exits[0]
    destination = len(firmware.image(case.intent.kind)["words"])-2 if timeout else pc+2
    check((exit_row["t"]-start, exit_row["pc"], exit_row["state"]) == (decision, destination, "RUN"),
          ("wrong SCL observation", case.name))
    if timeout:
        marker = next(r for r in trace if r["out"] & 28)
        halted = next(r["t"] for r in trace if r["state"] == "HALT")
        check((marker["t"]-start, marker["out"], marker["oe"], halted-start) ==
              (DEADLINE+4, 12, 28, DEADLINE+8), "wrong timeout cleanup")
    return decision//4


def capture(case, trace, report):
    """Use the raw level strictly before the edge two clocks before each TAKE."""
    words = [int(w, 16) for w in firmware.image(*cases.key(case))["words"]]
    times = [r["t"] for r in trace]
    falls = [r["t"] for p, r in zip(trace, trace[1:]) if p["bus"] & 1 and not r["bus"] & 1]
    samples = [r for p, r in zip(trace, trace[1:]) if words[p["pc"]] & 0x1f00 == 0x1b00
               and p["pc"] != r["pc"]]
    rises = [e["t"] for e in report["events"] if e.get("label") == "read_data"]
    check(len(samples) == len(rises) == 8, "incomplete receive")
    byte, offset = 0, cases.key(case)[2]
    for sample, rise in zip(samples, rises):
        at = sample["t"]
        check(at-falls[bisect_left(falls, rise+1)] == 4*offset, "wrong TAKE clock")
        raw = trace[bisect_left(times, at-8)-1]
        byte = byte*2 + (raw["bus"] >> 1 & 1)
    for row in trace:
        committed = int(row["t"] >= samples[-1]["t"])
        check((row["rx"], row["rx_valid"]) == (byte if committed else trace[0]["rx"], committed),
              ("partial, stale or incorrect RX", case.name))
    return dict(offset=offset, rx=byte)


def sampled(trace):
    """Project away target direction and transitions between input sample edges."""
    chip = []
    levels = {}
    for r in trace:
        levels[r["t"]//4+1] = r["bus"]
        state = tuple(r[k] for k in ("out", "oe", "state", "pc", "rx", "rx_valid"))
        if not chip or chip[-1][1] != state:
            chip.append((r["t"], state))
    inputs = []
    for clock, bus in levels.items():
        if not inputs or inputs[-1][1] != bus:
            inputs.append((clock, bus))
    return chip, inputs


def analyze(raw):
    prior = seven_events()
    counts, accepted, outcomes, matches = Counter(), Counter(), Counter(), Counter()
    changes, samples = 0, 0
    rejected, reads, signatures = {}, {}, {}
    decisions = defaultdict(dict)
    periods = defaultdict(dict)
    nominal = {}
    positions, valid, timeout_takes = Counter(), defaultdict(Counter), Counter()
    different = 0
    for i, (case, line) in enumerate(zip(cases.cases(), raw.splitlines(), strict=True)):
        trace, report = measured(case, line)
        name, kind = case.name, case.intent.kind
        changes += len(trace)+1
        group = "matrix" if i < 1160 else "seven" if i < len(prior) else "rows"
        counts[group] += 1
        if case.errors:
            rejected[name] = list(case.errors)
        else:
            accepted[group] += 1
        if group == "matrix" and not case.errors:
            outcomes[case.intent.outcome] += 1
            old = json.loads(prior[i])
            old_trace = judged([dict(zip(cases.FIELDS, row, strict=True)) for row in old[4]])
            old_report = assess(old_trace, case.intent)
            check(old[0] == name and not old_report["errors"] and wire(old_report) == wire(report),
                  ("different E0115 transaction", name))
            matches[kind] += 1
            unequal = compare_pins(old_trace, trace)
            different += int(bool(unequal))
            positions.update(f"{kind}-{fall}" for fall in unequal)
            takes = receive_state(case, trace)
            if case.intent.outcome == "TIMEOUT":
                timeout_takes[str(takes)] += 1
            status = case.intent.outcome
            if status == "OK":
                status += "_write" if kind == "write" else "_receive"
            valid[status][f'{old_trace[-1]["rx_valid"]}-{trace[-1]["rx_valid"]}'] += 1
            if i < 768:
                timing = dict(start=report["events"][0]["t"]//4, stop=report["stop"]//4,
                              halt=report["halt"]//4, seven_start=old_report["events"][0]["t"]//4,
                              seven_stop=old_report["stop"]//4, seven_halt=old_report["halt"]//4)
                check(nominal.setdefault(kind, timing) == timing and set(report["periods"]) == {2004},
                      "inconsistent nominal timing")
        if case.stretches and not case.errors and "-hidden-" not in name:
            (n, delay), = case.stretches.items()
            decisions[str(delay)][kind, n] = deadline(case, trace)
        if (kind != "write" and case.intent.outcome == "OK" and
                (not case.errors or case.sample_delay)):
            read = capture(case, trace, report)
            if group == "matrix":
                samples += 8
            elif group == "seven":
                reads[name] = read
        if case.warm:
            check(trace[0]["rx"] == reads["old"]["rx"] != reads[name]["rx"], "bad warm start")
            stale = [dict(r, rx=trace[0]["rx"]) if r["state"] == "HALT" else r for r in trace]
            check({e["kind"] for e in assess(stale, case.intent)["errors"]} == {"received_byte"},
                  "oracle accepted stale data")
        if "-short-" in name or "-hidden-" in name:
            _, style, phase = name.split("-")
            same = sampled(trace)
            check(signatures.setdefault((kind, style), same) == same, "target phase visible to core")
            minimum = min(report["periods"])
            check(minimum == (2000 if style == "short" else 2004)-int(phase), "wrong short period")
            check(periods[style].setdefault(phase, minimum) == minimum, "inconsistent period")
    coverage = {(kind, n) for kind, width in zip(firmware.KINDS, (19, 19, 38))
                for n in range(1, width+1)}
    check(len(decisions) == 8 and all(set(v) == coverage and len(set(v.values())) == 1
          for v in decisions.values()), "missing stretch position or boundary")
    check(counts == {"matrix": 1160, "seven": 23, "rows": 252} and
          accepted == {"matrix": 1154, "seven": 16, "rows": 240} and samples == 5464,
          "unexpected matrix totals")
    check(different == 360 and positions == {"write-10": 96, "write-19": 232, "write_read-27": 128},
          "different low-phase handoffs")
    return dict(cases=dict(counts), accepted=dict(accepted), accepted_matrix_outcomes=dict(outcomes),
                seven_decoded_matches=dict(matches), public_events=changes, nominal_clocks=nominal,
                low_differences=dict(transactions=different, by_fall=dict(positions)),
                terminal_valid_seven_rows={k: dict(v) for k, v in valid.items()},
                timeout_take_counts=dict(timeout_takes),
                nominal_period_ticks=2004, phase_period_ticks=dict(periods), matrix_take_bits=samples,
                extra_reads=reads, rejections=rejected, stale_trace_control="received_byte",
                stretch_ticks={d: dict(cases=len(v), decision_clocks=next(iter(v.values())))
                               for d, v in decisions.items()})
