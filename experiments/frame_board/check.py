"""Judge a bench run from its terminal text alone: raw line samples and register reads.

    python3 -m experiments.frame_board.check --suite full RUN/terminal.log.gz

The device's packets are decoded by the independent host in experiments/frame_unit/usb.py,
Ethernet check sequences by zlib. The board reports no verdict of its own.
"""
import argparse
import base64
import gzip
import json
import sys
import zlib
from pathlib import Path

from experiments.frame_unit import usb

STEP = 2                # controller clocks per USB line sample
SILENCE = 18            # bit times without a reply that count as silence


def records(text):
    """The board's JSON lines, with sample data attached."""
    out = []
    for line in text.replace("\r", "").splitlines():
        if line.startswith("FB "): out.append(json.loads(line[3:]))
        elif line.startswith("FD "): out[-1].setdefault("data", bytearray()).extend(base64.b64decode(line[3:]))
    for r in out:
        if r["event"] == "samples":
            bits, runs = r["bits"], []
            for b in r["data"]:
                v, n = b & (1 << bits) - 1, (b >> bits) + 1
                if runs and runs[-1][1] == v: runs[-1][2] += n
                else: runs.append([0, v, n])
            t = 0
            for x in runs: x[0] = t; t += x[2]
            assert t == r["samples"], "samples missing"
            r["runs"] = [tuple(x) for x in runs]; del r["data"]
    return out


# ------------------------------------------------------------------- USB
NAMES = {v: k for k, v in usb.PINS.items()}


def states(runs):
    """(start, state, length) in controller clocks. The two pins never switch at exactly the same
    moment, so a mix of up to 60 ns between two states is part of the next one."""
    out, skew = [], 0
    for start, v, n in runs:
        s = NAMES.get(v, "both high")
        if n * STEP <= 7 and (s in ("0", "both high")) and out: skew = max(skew, n * STEP); held = (start * STEP, n * STEP); s = None
        if s is None: out.append([held[0], None, held[1]]); continue
        if out and out[-1][1] is None: first = out.pop(); start_c, n_c = first[0], n * STEP + first[2]
        else: start_c, n_c = start * STEP, n * STEP
        if out and out[-1][1] == s: out[-1][2] += start_c + n_c - (out[-1][0] + out[-1][2])
        else: out.append([start_c, s, n_c])
    return out, skew


def packets(seq):
    """Split at the line's idle state. Each packet: first K, closing J, cell runs. A packet that
    stops without its end shows as more than 12 bit times of J."""
    out, i = [], 0
    while i < len(seq):
        if seq[i][1] == "J": i += 1; continue
        j = i
        while j < len(seq) and seq[j][1] != "0" and not (seq[j][1] == "J" and seq[j][2] > 960): j += 1
        if j < len(seq) and seq[j][1] == "J":
            out.append(dict(start=seq[i][0], runs=[(s, n) for _, s, n in seq[i:j]], idle=seq[j][0], next="J")); i = j; continue
        runs = seq[i:j + 1]
        end = seq[j + 1] if j + 1 < len(seq) else None
        out.append(dict(start=seq[i][0], runs=[(s, n) for _, s, n in runs], idle=end and end[0], next=end and end[1]))
        i = j + 1
    return out


def cells(runs, period):
    """Whole cells from the edges of a packet, and the worst distance from a whole number."""
    text, t, worst = "", 0, 0
    for s, n in runs:
        a, b = t / period, (t + n) / period
        worst = max(worst, abs(b - round(b)))
        text += s * (round(b) - round(a)); t += n
    return text, worst


def device_bits(raw, start, idle):
    """The independent decoder wants 40 levels per bit, which is what the samples are."""
    levels = [v for _, v, n in raw for _ in range(n)]
    a, b = start // STEP, idle // STEP + 40
    log = [None] + levels[a:b] + [None]
    return usb.decode(log)[1]


def judge_usb(rec, want):
    problems, gaps, rates = [], [], []
    seq, skew = states(rec["runs"])
    found, at = packets(seq), 0
    if not rec["done"]: problems.append("capture not finished")
    if len(found) != len(want["packets"]):
        problems.append(f"{len(found)} packets on the line, expected {len(want['packets'])}")
    before = None
    for got, (who, expected) in zip(found, want["packets"]):
        period = want["period"] if who == "host" else 80.0
        text, off = cells(got["runs"], period)
        if got["next"] != "J": problems.append("no idle after a packet"); break
        gap = None if before is None else (got["start"] - before[1]) / 80
        if who == "host":
            if text + "J" * (len(expected) - len(expected.rstrip("J"))) != expected: problems.append("host packet was not sent as planned")
            if gap is not None: gaps.append(("host after " + before[0], round(gap, 3)))
        else:
            try:
                bits = device_bits(rec["runs"], got["start"], got["idle"])
                if bits != expected: problems.append(f"device sent {bits}, expected {expected}")
            except Exception as e: problems.append(f"device packet not decodable: {e!r}")
            gaps.append(("device", round(gap, 3)))
            if not 2 <= gap <= 6.5: problems.append(f"device replied after {gap:.2f} bit times")
            rates.append((got["idle"] - got["start"]) / len(text))
        before = (who, got["idle"])
    quiet = (rec["samples"] * STEP - before[1]) / 80 if before and before[1] else 0
    if quiet < SILENCE: problems.append(f"only {quiet:.1f} bit times seen after the last packet")
    return problems, dict(gaps=gaps, rates=rates, skew=skew, quiet=quiet)


# -------------------------------------------------------------- Ethernet
def line(runs, pin):
    """Edges of one pin: (time in controller clocks, new level). Samples are 6 clocks apart."""
    out = [(0, runs[0][1] >> pin & 1)]
    for start, v, _ in runs:
        if v >> pin & 1 != out[-1][1]: out.append((start * 6, v >> pin & 1))
    return out


def pair(runs, plus, minus):
    """The transmit pair as a differential receiver sees it. A level needs both pins opposite; while
    they are equal the last level holds. Also returns every stretch as (start, length, TX+, TX-).

    One pin alone is not enough here: between frames the chip lets go of both pins, and the
    released TX+ drifts down slowly on this board and picks up edges from the receive line."""
    out, spans = [(0, 0)], []
    for start, v, n in runs:
        p, m = v >> plus & 1, v >> minus & 1
        if spans and spans[-1][2:] == [p, m]: spans[-1][1] += n * 6
        else: spans.append([start * 6, n * 6, p, m])
        if p != m and p != out[-1][1]: out.append((start * 6, p))
    return out, spans


def manchester(edges, half):
    """Frames by following the mid-bit edges with a slow phase estimate, so that jitter on one
    edge does not move the next decision. Returns frames and other short pulses."""
    frames, pulses, i = [], [], 1
    while i < len(edges):
        t, v = edges[i]
        if v != 1: i += 1; continue
        bits, first, k, phase = [1], t, i, float(t)
        while True:
            phase += 2 * half
            start = len(bits) < 12          # the preamble has mid-bit edges only, so look wider there
            near = [n for n in range(k + 1, min(k + 4, len(edges))) if abs(edges[n][0] - phase) < half * (0.9 if start else 0.5)]
            if not near: break
            k = min(near, key=lambda n: abs(edges[n][0] - phase))
            t, b = edges[k]; bits.append(b); phase += (t - phase) / (3 if start else 8)
        # The idle after a frame ends in one falling edge.
        tail = edges[k + 1][0] - t if k + 1 < len(edges) else None
        if len(bits) < 16: pulses.append((first, tail)); i = k + 2; continue
        data = bytes(sum(b << n for n, b in enumerate(bits[x:x + 8])) for x in range(0, len(bits) - len(bits) % 8, 8))
        frames.append(dict(bytes=data, extra=len(bits) % 8, start=first - half, end=t + half, tail=tail,
                           rate=(t - first) / (len(bits) - 1)))
        i = k + 2
    return frames, pulses


def right(frame):
    """Preamble, delimiter and CRC-32, by zlib."""
    return frame[:8] == b"\x55" * 7 + b"\xd5" and zlib.crc32(frame[8:-4]).to_bytes(4, "little") == frame[-4:]


def judge_frames(rec, head, want):
    problems, half = [], want["half"]
    inbound, _ = manchester(line(rec["runs"], 1), half)
    edges, spans = pair(rec["runs"], 2, 3)
    out, _ = manchester(edges, half)
    # Inside a frame the pins must be opposite in every sample but the one where they switch.
    equal = [max([min(t + n, f["end"]) - max(t, f["start"]) for t, n, p, m in spans if p == m] + [0]) for f in out]
    # Driven high (TX+ high, TX- low): after a frame its end mark, in clocks after the last bit;
    # elsewhere a link pulse.
    high = [(t, n) for t, n, p, m in spans if p and not m and not any(f["start"] <= t < f["end"] - 2 * half for f in out)]
    marks = [([0] + [t + n - f["end"] for t, n in high if f["end"] - 2 * half <= t <= f["end"] + 6])[-1] for f in out]
    pulses = [n for t, n in high if not any(f["end"] - 2 * half <= t <= f["end"] + 6 for f in out)]
    if [f["bytes"] for f in inbound] != want["inbound"]: problems.append("the peer's frames were not on the line as planned")
    sent = [f["bytes"] for f in out]
    if sent != [b"\x55" * 7 + b"\xd5" + b + zlib.crc32(b).to_bytes(4, "little") for b in want["outbound"]]:
        problems.append(f"chip sent {[len(s) for s in sent]} bytes, not the planned frames")
    if not all(right(f["bytes"]) for f in out): problems.append("a sent frame has a wrong check sequence")
    if any(n > 6 for n in equal): problems.append(f"the two transmit pins are equal inside a frame for up to {max(equal)} clocks")
    if any(f["extra"] for f in out + inbound): problems.append("bits left over")
    got = base64.b64decode(head["rx"])
    if got != b"".join(f[8:] for f in want["inbound"]): problems.append(f"chip delivered {len(got)} bytes, not the frames on the line")
    ends, n = [], 0
    for f in want["inbound"]: n += len(f) - 8; ends.append([n - 1, 3 if want["bad"] and not ends else 1])
    if head["marks"] != ends: problems.append(f"end marks {head['marks']}, expected {ends}")
    if not head["all_queued"]: problems.append("the host did not finish queueing")
    if head["left"] or not head["done"]: problems.append("bytes left in the chip, or the capture did not finish")
    if head["events"][1] >> 2 & 1: problems.append("transmit underrun")
    if head["recovered"]: problems.append("the test before this one ended in an underrun")
    both = sum(max(0, min(a["end"], b["end"]) - max(a["start"], b["start"])) for a in inbound for b in out)
    return problems, dict(sent=[len(b) for b in want["outbound"]], received=[len(f) - 12 for f in want["inbound"]],
                          both_us=round(both / 120, 1), most_waiting=head["most"], least_queued=head["least"], loop_clocks=round(head["clocks"] / max(head["rounds"], 1), 1),
                          bit_clocks=[round(f["rate"], 4) for f in out], peer_bit_clocks=[round(f["rate"], 4) for f in inbound],
                          end_mark=marks, link_pulses=pulses)


# ---------------------------------------------------------------- serial
def judge_serial(rec, head, want):
    problems, cell = [], want["cell"]
    edges = line(rec["runs"], 2 if want["transmit"] else 3)

    def at(t): return [v for x, v in edges if x <= t][-1]
    got, t = [], 0
    for _ in range(2):
        t = next((x for x, v in edges if v == 0 and x > t), None)
        if t is None: problems.append("no start bit"); break
        bits = [at(t + (k + 0.5) * cell) for k in range(10)]
        got.append((sum(b << n for n, b in enumerate(bits[1:9])), bits[0], bits[9])); t += 9.5 * cell
    if got != [(want["bytes"][0], 0, 1), (want["bytes"][1], 0, int(want["good"]))]: problems.append(f"line shows {got}")
    last = head["seen"][-1]
    if want["transmit"]:
        if last[0] >> 5 != 5: problems.append(f"program did not stop in order: {last}")
    elif want["good"]:
        if last != [0xA7, 1, want["bytes"][1]] or [1, want["bytes"][0]] not in [x[1:] for x in head["seen"]]:
            problems.append(f"registers {head['seen']}")
    elif last[0] != 0xE6 or [1, want["bytes"][0]] not in [x[1:] for x in head["seen"]]: problems.append(f"bad stop bit not refused: {last}")
    return problems, dict(line=[hex(g[0]) for g in got], status=hex(last[0]), registers=[x for x in head["seen"] if x[1]][:4])


# --------------------------------------------------------------- the run
def judge(text, suite):
    rows, failures, tests = records(text), [], []
    todo = [r for r in rows if r["event"] not in ("start", "end", "note")]
    start = next((r for r in rows if r["event"] == "start"), {}); end = next((r for r in rows if r["event"] == "end"), None)
    i = 0

    def take(kind):
        nonlocal i
        if i < len(todo) and todo[i]["event"] == kind: i += 1; return todo[i - 1]
        raise LookupError(f"expected a {kind} record, found {todo[i]['event'] if i < len(todo) else 'the end'}")
    for want in suite.expect:
        name, info = want.get("name", want["kind"]), {}
        try:
            if want["kind"] == "load":
                r, bad = take("load"), []
                image = base64.b64decode(r["image"]); d = want["damage"]
                if r["identity"] != suite.ident: bad.append(f"identity {r['identity']:#x}")
                if base64.b64decode(r["config"]) != want["config"]: bad.append("configuration differs")
                diff = [[k, a, b] for k, (a, b) in enumerate(zip(want["image"], image)) if a != b]
                if diff != ([[d[0], want["image"][d[0]], want["image"][d[0]] ^ d[1]]] if d else []): bad.append(f"readback {diff}")
                if r["bad"] != diff or r["error"] != want.get("state", 0): bad.append("the board's own comparison disagrees")
                name = "load with one damaged byte" if d else "load"; info = dict(words=r["words"], wrong=diff)
            elif want["kind"] == "reset":
                r = take("bus_reset"); info = dict(ms=r["ms"], lines=r["lines"])
                bad = [] if r["after"] == 1 and r["lines"] == [0, 2] and r["ms"] == want["ms"] else [str(r)]; name = "bus reset seen"
            elif want["kind"] == "take":
                r = take("take"); info = dict(bytes=len(r["bytes"]))
                bad = [] if r["bytes"] == want["bytes"] and not r["left"] else [f"controller read {r}, expected {want['bytes']}"]
                if want["setup"] and not r["setup"]: bad.append("not marked as SETUP")
            elif want["kind"] == "usb":
                r = take("samples"); bad, info = judge_usb(r, want)
                if r["name"] != name: bad.append("out of step")
            elif want["kind"] in suite.judges: bad, info = suite.judges[want["kind"]](take, want)
            elif want["kind"] == "frames":
                h = take("frames"); bad, info = judge_frames(take("samples"), h, want)
            else:
                r = take("load"); h = take("serial"); bad, info = judge_serial(take("samples"), h, want)
                if base64.b64decode(r["image"]) != want["image"] or r["bad"] or r["identity"] != suite.ident: bad.append("program readback")
        except LookupError as e:
            failures.append(dict(test=name, problems=[str(e)])); break
        tests.append(dict(kind=want["kind"], test=name, ok=not bad, **info))
        if bad: failures.append(dict(test=name, problems=bad))
    if i != len(todo): failures.append(dict(test="run", problems=[f"{len(todo) - i} records too many"]))
    if end is None: failures.append(dict(test="run", problems=["no closing record"]))
    elif end.get("fights"): failures.append(dict(test="run", problems=[f"{end['fights']} clocks with two drivers"]))
    from experiments.frame_board.sim import programs
    if start.get("pio") != [p.code for p in programs(suite.folder).values()]:
        failures.append(dict(test="run", problems=["the board's PIO programs differ from the simulated ones"]))
    return dict(status="FAIL" if failures else "PASS", suite=suite.name, start=start, end=end, failures=failures,
                numbers=numbers(tests, suite), tests=tests)


def numbers(tests, suite):
    out = {}
    wires = [t for t in tests if t["kind"] == "usb"]
    for tag in dict.fromkeys(t["test"].split("/")[0] for t in wires):
        rows = [t for t in wires if t["test"].startswith(tag + "/")]
        gaps = [g for t in rows for w, g in t["gaps"] if w == "device"]; own = [r for t in rows for r in t["rates"]]
        acks = [g for t in rows for w, g in t["gaps"] if w == "host after device"]
        silent = [t for t in rows if not any(w == "device" for w, _ in t["gaps"])]
        out[tag] = dict(transactions=len(rows), passed=sum(t["ok"] for t in rows), replies=len(gaps), silent=len(silent),
                        reply_gap_bits=[min(gaps), max(gaps)] if gaps else None, host_ack_gap_bits=[min(acks), max(acks)] if acks else None,
                        device_bit_clocks=[round(min(own), 3), round(max(own), 3)] if own else None,
                        pin_skew_clocks=max(t["skew"] for t in rows))
    e = [t for t in tests if t["kind"] == "frames"]
    if e:
        out["ethernet"] = dict(tests=len(e), passed=sum(t["ok"] for t in e), frames_sent=sum(len(t["sent"]) for t in e),
                               frames_received=sum(len(t["received"]) for t in e), body_bytes=sum(sum(t["sent"]) + sum(t["received"]) for t in e),
                               both_us=max(t["both_us"] for t in e), most_waiting=max(t["most_waiting"] for t in e))
    for kind in suite.judges:
        rows = [t for t in tests if t["kind"] == kind]; spans = [k for k in rows[0] if k.startswith("span_")] if rows else []
        if rows: out[kind] = dict(tests=len(rows), passed=sum(t["ok"] for t in rows), **{
            k[5:]: [f(t[k][i] for t in rows if t.get(k)) for i, f in enumerate((min, max))] for k in spans})
    return out


def summary(r):
    bad = "".join(f"\n  {f['test']}: {'; '.join(f['problems'])[:300]}" for f in r["failures"][:12])
    return f"{r['status']} {r['suite']}: {sum(t['ok'] for t in r['tests'])}/{len(r['tests'])} tests{bad}\n" + json.dumps(r["numbers"], indent=1)


def main(plan=None):
    from experiments.frame_board import plan as first
    plan = plan or first
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path); p.add_argument("--suite", choices=plan.SUITES, default="full")
    a = p.parse_args()
    raw = a.log.read_bytes(); raw = gzip.decompress(raw) if a.log.suffix == ".gz" else raw
    result = judge(raw.decode(errors="replace"), plan.make(a.suite))
    print(summary(result)); sys.exit(result["status"] != "PASS")


if __name__ == "__main__":
    main()
