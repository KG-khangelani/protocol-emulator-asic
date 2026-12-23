# SPDX-License-Identifier: Apache-2.0
"""Reapply G2, check warm captures and measure the wire differences from G55."""
from collections import Counter
from hashlib import sha256
import json

from experiments.resident_io.traces import check
from experiments.rows_i2c import replay as prior, run as rows
from experiments.timed_choice.assembler import bind
from tools.i2c_oracle import DEADLINE, assess, observation_edge
from . import cases

FIRST = cases.PROGRAM.with_name("first.hex")
ALIASES = (23, *range(40, 47))


def visible(events):
    """The G2 transport wakes on GPIO, ordinary status or a peer event.

    Its normal status carries only the bottom five PC bits. A transition
    which solely adds 32 to the PC cannot wake the adapter. Permit exactly
    the identified source addresses with no change to any other field.
    A timeout from 94 to 126 changes state and must remain in the stream.
    The separate every-clock replay observes the full PC on each edge.
    """
    view = [events[0]]
    hidden = Counter()
    for p, r in zip(events, events[1:]):
        if p["pc"] != r["pc"] and p["pc"] & 31 == r["pc"] & 31 and p["state"] == r["state"]:
            check(p["pc"] in ALIASES and r == dict(p, t=r["t"], pc=p["pc"]+32),
                  "unexplained status alias or lost public transition")
            hidden[str(p["pc"])] += 1
        else:
            view.append(r)
    return view, hidden


def measured(case, line):
    view, hidden = visible(cases.simulate(case))
    check(json.dumps(cases.pack(case, view), separators=(",", ":")).encode() == line,
          ("different sampled stream", case.name))
    trace = prior.judged(view)
    report = assess(trace, case.intent)
    check(sorted({e["kind"] for e in report["errors"]}) == list(case.errors),
          ("wrong G2 errors", case.name))
    check(trace[-1]["state"] == "HALT" and trace[-1]["t"] == report["halt"]+800,
          "missing terminal hold")
    return trace, report, hidden


def history():
    raw = rows.seven.unpack(rows.EVIDENCE)
    index = json.loads((rows.EVIDENCE/"result.json").read_bytes())
    check(sha256(raw).hexdigest() == index["backends"]["icarus"]["events_sha256"],
          "different G55 comparison")
    return {json.loads(line)[0]: line for line in raw.splitlines()}


def first_schedule():
    """Retain the earlier 128-row model trial as a timing control."""
    words = FIRST.read_text(encoding="ascii").split()
    raw = b"".join(int(w, 16).to_bytes(4, "little") for w in words)
    check(len(words) == 128 and sha256(raw).hexdigest() ==
          "f941be10da273861162027a29114a4bbdf0134c2de36b6797c8f2a591280000e", "wrong trial")
    model = bind(cases.simulate, image=lambda *_: dict(words=words))
    heights = []
    for rx in (0x55, 0xaa):
        case = cases.Case("control", cases.Transaction(rx=rx))
        report = assess(prior.judged(model(case)), case.intent)
        check(not report["errors"] and set(report["periods"]) != {2004},
              "expected G2 acceptance with varying periods")
        heights.append(dict(rx=rx, halt=report["halt"]//4, min_period=min(report["periods"])//4,
                            max_period=max(report["periods"])//4))
    return dict(words=len(words), binary_sha256=sha256(raw).hexdigest(), model=heights)


def releases(trace):
    return [i for i in range(1, len(trace)) if trace[i-1]["oe"] & 1 and not trace[i]["oe"] & 1]


def decisions(case, trace, words):
    """Every public release enters an observed pair and exits on the exact decision edge."""
    for n, i in enumerate(releases(trace), 1):
        delay = (case.stretches or {}).get(n, 0)
        hit = observation_edge(delay) if delay is not None else DEADLINE+4
        start, p = trace[i]["t"], trace[i]["pc"]
        check(words[p] & 65535 == 0x0e00+389, "missing first wait")
        while trace[i]["pc"] == p:
            i += 1
        if hit > 49920*4:
            check(trace[i]["pc"] == p+1 and trace[i]["t"] == start+49920*4, "wrong seam")
            while trace[i]["pc"] == p+1:
                i += 1
        pc = words[p] >> 24 if hit <= DEADLINE else words[p+1] >> 16 & 255
        check((trace[i]["t"]-start, trace[i]["pc"], trace[i]["state"]) ==
              (min(hit, DEADLINE), pc, "RUN"), "bad observation or expiry")
        if hit > DEADLINE:
            check((trace[i+1]["t"]-start, trace[i+1]["out"], trace[i+1]["oe"],
                   trace[i+2]["t"]-start, trace[i+2]["state"]) ==
                  (DEADLINE+4, 12, 28, DEADLINE+8, "HALT"), "wrong timeout cleanup")
        yield n, delay


def receive(case, trace, words):
    """Reconstruct the on-wire prefix and check every public RX/valid pair."""
    stale = 0x5a if case.warm else 0
    count = byte = 0
    for i in range(1, len(trace)):
        prev, row = trace[i-1], trace[i]
        w = words[prev["pc"]]
        if prev["pc"] != row["pc"] and w & 0x1f00 == 0x1b00:
            raw = next(r for r in reversed(trace[:i]) if r["t"] < row["t"]-8)
            bit = raw["bus"] >> 1 & 1
            check(raw["bus"] & 1 and row["bus"] & 1 and
                  trace[i+1]["t"] == row["t"]+4 and not trace[i+1]["bus"] & 1 and
                  w >> 2 & 7 == 7-count and bit == case.intent.rx >> (7-count) & 1,
                  "wrong raw sample, lane or phase")
            count, byte = count+1, 2*byte+bit
        expected = (byte, 1) if count == 8 else (stale, 0)
        check((row["rx"], row["rx_valid"]) == expected, "early, late or incorrect public byte")
    return count


def compare(case, trace, report, old, shifts):
    def edges(records):
        pairs = list(zip(records, records[1:]))
        falls = [r["t"] for p, r in pairs if p["bus"] & 1 and not r["bus"] & 1]
        commits = [r["t"] for p, r in pairs if p["rx_valid"] != r["rx_valid"]]
        return falls, commits

    baseline = prior.judged([dict(zip(cases.FIELDS, row, strict=True)) for row in json.loads(old)[4]])
    original = assess(baseline, case.intent)
    check(not original["errors"] and prior.wire(original) == prior.wire(report), "different transaction")
    points = releases(trace)
    for n, (i, j) in enumerate(zip(points, releases(baseline), strict=True), 1):
        stop = n == 38 or (case.intent.nack and n == len(points))
        shift = -6 if stop else -8 if n == 19 else -10
        check(trace[i]["t"]-baseline[j]["t"] == 4*shift, "different release timing")
        shifts[str(shift)] += 1
    for a, b in zip(report["events"], original["events"], strict=True):
        delta = -10 if a["kind"] == "BIT" else 40 if a["kind"] == "STOP" and case.intent.nack else 0
        check(a["t"]-b["t"] == 4*delta, "wire event moved")
    outcome = case.intent.outcome
    change = shift if outcome == "TIMEOUT" else 40 if outcome == "NACK" else 0
    check(report["halt"]-original["halt"] == change*4, "different terminal latency")
    check(edges(trace) == edges(baseline), "fall or receive time changed")
    return str(change), prior.compare_pins(baseline, trace)


def analyze(raw):
    old = history()
    words = [int(w, 16) for w in cases.image()["words"]]
    outcomes, compared, changes, shifts, committed = (Counter() for _ in range(5))
    delays, aliases = Counter(), Counter()
    negatives, partial = {}, {}
    events = accepted = differing = 0
    for case, line in zip(cases.cases(), raw.splitlines(), strict=True):
        trace, report, hidden = measured(case, line)
        aliases.update(hidden)
        name = case.name
        events += 1+len(trace)
        if case.errors:
            negatives[name] = dict(errors=list(case.errors), rx=trace[-1]["rx"],
                                   releases=report["releases"])
            continue
        outcomes[case.intent.outcome] += 1
        if cases.key(case) != ("",):
            check(name == "write_read-short-0" and min(report["periods"]) == 2000,
                  "unexpected positive mutation")
            continue
        accepted += 1
        count = receive(case, trace, words)
        committed[f"{case.intent.outcome}/{trace[-1]['rx_valid']}"] += 1
        if case.warm:
            if name.startswith("partial-"):
                check(count == int(name.split("-")[1]), "wrong partial receive length")
            partial[name] = [count, trace[-1]["rx"], trace[-1]["rx_valid"]]
        for _, delay in decisions(case, trace, words):
            delays[str(delay)] += 1
        if not case.stretches:
            check(set(report["periods"]) == {2004}, "nonuniform nominal pulse")
        if name in old:
            delta, positions = compare(case, trace, report, old[name], shifts)
            compared[delta] += 1
            differing += int(bool(positions))
            changes.update(map(str, positions))
        if name == "all-final":
            check(report["halt"] == 4*(19869+38*49997), "wrong all-stretched latency")
    check(accepted == 594 and sum(compared.values()) == 572 and len(negatives) == 17 and
          len(partial) == 11 and events == 1005068 and sum(aliases.values()) == 4419,
          "wrong campaign totals")
    return dict(cases=sum(outcomes.values())+len(negatives), public_events=events,
                unsampled_pc_only=dict(aliases),
                accepted_outcomes=dict(outcomes), accepted_primary=accepted, rejections=negatives,
                terminal_valid=dict(committed), warm_take_rx_valid=partial, release_delay_ticks=dict(delays),
                g55_matches=sum(compared.values()), halt_delta_clocks=dict(compared),
                release_delta_clocks=dict(shifts), changed_low_cases=differing,
                changed_low_by_fall=dict(changes))
