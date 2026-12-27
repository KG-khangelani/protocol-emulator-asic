"""Judge the new tests from the raw records, as experiments/frame_board/check.py does for the first ones.

Each function gets `take`, which returns the next record of a kind, and what plan.py expects. It returns
the problems and some numbers. UART characters are found by a receiver that knows only the frame format.
CAN frames are found by a software node written from the bus rules. Neither shares code with the chip's
programs.
"""
import base64

from experiments.frame_board.check import line, records
from experiments.two_channel import can
from experiments.two_channel import streams_uart as uart

STEP, FPGA = 6, 10                    # controller clocks per sample and per chip clock
RELEASED = [7, 4]                     # uio2, uio0, uio1 with pull-ups and pull-downs; uio1 also has a strong pull-up


def as_gpio(value):
    """uio2, uio1, uio0 in the order of the controller's pins: uio2, uio0, uio1."""
    return value >> 2 & 1 | (value & 1) << 1 | (value >> 1 & 1) << 2


def pulse(take, want):
    """A reset while the clock stands still. A row: name, two pin readings, status, registers 7, 9, 11, 14, 15, 1, 4."""
    rows, bad = take("pulse")["rows"], []
    driven = [as_gpio(want["value"])] * 2; reset = [0, 0x24, 0, 0, 2, 0, 0, 0]
    before = [0x24, 0x40, 0x19, 2, 3, *want["tx"]]                    # a program, three bytes and the host flag
    edges, clock = 0, want["park"]
    for k, (name, up, down, *state) in enumerate(rows):
        if k == 2: frozen = rows[1][3:]
        if name.startswith("clock h"): edges += clock == 0; clock = 1
        if name == "clock low": clock = 0
        if [up, down] != (driven if k < 2 else RELEASED): bad.append(f"{name}: pins read {up:03b} and {down:03b}")
        if k < 2:
            if not state[0] & 0x20 or state[1:] != before: bad.append(f"{name}: {state}")
        elif name == "clock runs":
            if state != reset[:6] + [want["idle"], 0]: bad.append(f"{name}: {state}")
        elif edges == 0:
            if state != frozen: bad.append(f"{name}: the state changed without a clock edge: {state}")
        elif edges < 3 and state != reset: bad.append(f"not in reset after {edges} edges: {state}")
        elif edges == 3 and state != reset[:6] + [want["idle"], 0]: bad.append(f"the first access after the reset did not work: {state}")
    if edges != 3 or len(rows) < 10: bad.append("steps missing")
    return bad, dict(rows=len(rows))


def live(take, want):
    r, bad = take("live"), []
    if r["name"] != want["name"]: bad.append("out of step")
    if r["after"] != RELEASED: bad.append(f"pins not released by command 13: {r['after']}")
    if want["before"] is not None and r["before"] != [as_gpio(want["before"])] * 2: bad.append(f"pins before: {r['before']}")
    if r["accepted"] != (0x60 if want["good"] else 0x20): bad.append(f"register 9 is {r['accepted']:#x}")
    return bad, {}


def streams(take, want):
    """The head record, the samples and the bytes that the chip delivered as (byte, mark)."""
    h, r = take("stream"), take("samples"); bad = []
    if r["name"] != want["name"]: bad.append("out of step")
    if not h["all_queued"] or h["left"] or not h["done"]: bad.append(f"queues not served to the end: {h['left']} bytes left")
    marks = dict(h["marks"])
    return h, r, [(b, marks.get(i, 0)) for i, b in enumerate(base64.b64decode(h["rx"]))], bad


def level(rec, pin):
    """One byte per sample of one pin. Pins: 1 uio2, 2 uio0, 3 uio1."""
    return b"".join(bytes([v >> pin & 1]) * n for _, v, n in rec["runs"])


def send(take, want):
    h, r, got, bad = streams(take, want)
    size = want["bit"] * FPGA / STEP; pin = level(r, 3)
    heard = uart.hear(pin, size, want["parity"], start=pin.find(1))
    if ["break" if str(v).startswith("break") else v for _, v in heard] != want["chars"]: bad.append(f"line shows {heard[:6]}...")
    if got: bad.append("the chip queued bytes")
    # No pause between characters: each start comes one character after the one before.
    cell = (10 + (want["parity"] is not None)) * size; at = [t for t, _ in heard]
    gaps = [b - a - (14 * size if v == "break" else cell) for a, b, v in zip(at, at[1:], want["chars"])]
    if max(map(abs, gaps), default=99) > 2: bad.append(f"starts are off by {min(gaps):.1f} to {max(gaps):.1f} samples")
    return bad, dict(characters=len(heard))


def receive(take, want):
    h, r, got, bad = streams(take, want)
    if uart.characters([(b, m == 1) for b, m in got]) != want["want"]: bad.append(f"chip reported {got[:12]}")
    return bad, dict(characters=len(want["want"]), span_most_waiting=[h["most"]] * 2)


def echo(take, want):
    h, r, got, bad = streams(take, want)
    if got != [(b, int(m)) for b, m in want["data"]]: bad.append(f"{len(got)} bytes came back, not the ones sent")
    return bad, dict(bytes=len(got), clocks_per_byte=round(h["clocks"] / FPGA / max(1, len(got)), 1))


def can_test(take, want):
    h, r, got, bad = streams(take, want)
    if got != [(b, int(m)) for b, m in want["host"]]: bad.append(f"host read {bytes(b for b, _ in got).hex()}, expected {bytes(b for b, _ in want['host']).hex()}")
    # The bus as a third node sees it.
    ear = can.Node(want["bit"] * FPGA / STEP / 2, listen=True); ear.state = "idle"
    for v in level(r, 1)[::2]: ear.tick(v)
    if ear.got != want["frames"]: bad.append(f"{len(ear.got)} frames on the bus, expected {len(want['frames'])}")
    if [why for why, _ in ear.errors] != want["errors"]: bad.append(f"errors on the bus {ear.errors}, expected {want['errors']}")
    # Every edge of the chip's TXD against the software node in its place.
    edges = line(r["runs"], 2)[1:]; bus = line(r["runs"], 1)[1:]; lags = []
    if [v for _, v in edges] != [v for _, v in want["pin"]]: bad.append(f"TXD has {len(edges)} edges, expected {len(want['pin'])}")
    else:
        anchor = (bus[0][0], want["own"][0][0]) if want["own"] and bus else None
        for (t, v), (model, _) in zip(edges, want["pin"]):
            if model in want["starts"]: anchor = (t, model)
            if anchor: lags.append((t - anchor[0] - model + anchor[1]) / FPGA)
        # An edge earlier than that would reach the sample point of the bit before.
        if lags and max(map(abs, lags)) > want["bit"] / 4: bad.append(f"TXD edges are {min(lags)} to {max(lags)} chip clocks late")
    return bad, dict(frames=len(ear.got), errors=len(ear.errors), span_txd_late_bits=[round(f(lags) / want["bit"], 3) for f in (min, max)] if lags else None)


def outside(text, suite):
    """The same samples once more, by sigrok's UART and CAN decoders. sigrok reads neither error flags nor
    remote frames that name a length, so tests with those are left out. Returns (name, agrees, items)."""
    from experiments.two_channel.third_party import decode
    seen = {r["name"]: r for r in records(text) if r["event"] == "samples"}; out = []
    for w in suite.expect:
        if w["kind"] in ("send", "receive"):
            want = [0 if v == "break" else v[1] if isinstance(v, tuple) else v for v in w.get("chars") or w["want"]]
            r = decode("uart", 20e6, {"tx": level(seen[w["name"]], 3 if w["kind"] == "send" else 1)},
                       dict(baudrate=round(12e6 / w["bit"]), parity="none" if w["parity"] is None else ("even", "odd")[w["parity"]]))
            got = [d[2][2][0] for d in r.python["uart"] if d[2][0] == "DATA"]
        elif w["kind"] == "can" and not w["errors"] and not any(f[2] and f[3] for f in w["frames"]):
            want = w["frames"]
            r = decode("can", 20e6, {"can_rx": level(seen[w["name"]], 1)}, dict(nominal_bitrate=12_000_000 // w["bit"]))
            got = [(i, kind == "extended", rtr == "remote", n, bytes(b)) for _, _, (kind, i, rtr, n, b) in r.python["can"]]
        else: continue
        out.append((w["name"], got == want, len(want)))
    return out


JUDGES = dict(pulse=pulse, live=live, send=send, receive=receive, echo=echo, can=can_test)
