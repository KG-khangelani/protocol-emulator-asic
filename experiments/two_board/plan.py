"""What the 0x24 chip has to do on the bench, beyond the full suite of the 0x23 chip.

Times are in clocks of the 120 MHz controller. The chip runs at 12 MHz, so 10 of them are one
chip clock. The CAN program comes from experiments/two_channel/can.py with 48 and 96 clocks
per bit. That is 250 and 125 kbit/s here.
"""
import random
from pathlib import Path

from experiments.frame_board import plan as first
from experiments.frame_board.plan import b64, pack
from experiments.frame_unit.usb import NAK
from experiments.two_board import judge
from experiments.two_channel import can
from experiments.two_channel import streams_uart as uart
from experiments.two_channel.streams import QUIET, Stream

FPGA = 10
DRIVE = {"uio0 and uio2 high, uio1 low": 0b101, "uio1 high, uio0 and uio2 low": 0b010}


class Suite(first.Suite):
    ident, chain, folder, judges = 0x24, 19, Path(__file__).resolve().parent, judge.JUDGES
    after_cut = NAK                 # 0x23 also misses the packet after one without an end

    def live(self, name, words, cfg, tx1=0, tx0=0, damage=None, before=None):
        """before: levels that the old program drives, as uio2, uio1, uio0."""
        cfg = bytes(cfg).ljust(self.chain, b"\0"); raw = pack(words)
        self.add(["live", name, b64(raw), b64(cfg), tx0, tx1, damage], kind="load", image=raw, config=cfg, damage=damage, state=0x20)
        self.expect.append(dict(kind="live", name=name, good=damage is None, before=before))

    def stream(self, kind, name, tx, n_rx, clocks, edges=(), waits=(), **want):
        """tx: (byte, mark) for the chip's queue. edges: (time, level) of the controller's own level."""
        entries = b"".join((b | last << 8).to_bytes(2, "little") for b, last in tx)
        self.add(["stream", name, b64(wave(edges, waits, clocks)), b64(entries), n_rx, clocks // 48 + 1], kind=kind, name=name, **want)


def wave(edges, waits, end):
    """Entries for the PIO program `bus`. edges: (time, level) from high. waits: times at which the
    chip is expected to start a frame. There the player waits for it, and goes on from its first edge."""
    out, late = [], 0

    def run(level, clocks, wait=0):
        nonlocal late
        least = 8 if level else 7
        clocks += late
        while True:
            y = max(0, min(16383, round((clocks - least) / 2)))
            out.append(wait | level << 1 | y << 2); clocks -= 2 * y + least; wait = 0
            if clocks < least: late = clocks; return
    points = sorted([(t, 0, v) for t, v in edges] + [(t, 1, 1) for t in waits] + [(end + 20000, 2, 1)])
    at, level, wait = 0, 1, 0
    for t, what, v in points:
        # Before a wait the player only has to be there in time: after 11 quiet bits the chip may start.
        run(level, 8 if what == 1 and not at else t - at - 1900 * (what == 1), wait)
        if what == 1: late = 0; at, wait = t + 6, 1
        else: at, wait = t, 0
        level = v
    if len(out) % 2: out.append(2 | 16383 << 2)
    return b"".join(e.to_bytes(2, "little") for e in out)


# ------------------------------------------------------------------ start and live loading
def drive(value):
    a = Stream(); a.set(7, value, 7); a.label("on"); a.wait(1000); a.goto("on")
    return a.build()


def start_suite(s):
    """A reset pulse while the clock stands still. The chip then works without another reset, and
    its first program comes in through live commands."""
    for (name, value), park, seed in zip(DRIVE.items(), (0, 1), (1, 2)):
        levels = [1, 0] * 3 if not park else [0] + [1, 0] * 3; raw = pack(drive(value))
        s.expect.append(dict(kind="load", image=raw, config=bytes(s.chain), damage=None))
        s.add(["pulse", name, b64(raw), park, levels], kind="pulse", name=name, value=value, park=park, tx=(0xC3, 0x5A), idle=0xA5)
        send(s, 12, seed, 40, live=True, when=f", after reset {seed}")


def live_suite(s):
    s.load(drive(0b101), bytes(19), 0); s.add(["go", 0])
    words, cfg = first.firmware.usb_board()
    s.live("one damaged byte", words, cfg, damage=[70, 0x10], before=0b101)
    s.live("USB device", words, cfg)
    s.add(["go", first.WINDOW * first.BIT // 32])
    first.enumeration(first.Usb(s, "usb live-loaded", seed=30), 11)
    s.add(["usb_end"])


# ---------------------------------------------------------------------------------- queues
def send(s, bit, seed, count, parity=None, live=False, when=""):
    """The chip sends characters without a gap. The queue is refilled meanwhile."""
    rng = random.Random(seed); words, cfg, kw = uart.transmit(bit, parity)
    chars = [(rng.randrange(256), 0) for _ in range(count)]
    chars += [(0, 1)] + [(rng.randrange(256), 0) for _ in range(3)]          # a break and three more
    s.live("UART transmitter", words, cfg, **kw) if live else s.load(words, cfg, 0xFF, **kw)
    s.add(["go", 0])
    s.stream("send", f"UART sends {count + 3} characters, {bit} clocks per bit{when}", chars, 0, (count + 8) * 11 * bit * FPGA,
             bit=bit, parity=parity, chars=[b if not last else "break" for b, last in chars])


def receive(s, bit, seed, count, parity=None, rate=0.0, damage=(), live=False):
    """The controller sends characters. rate: how much slower its bits are."""
    rng = random.Random(seed); words, cfg, kw = uart.receive(bit, parity)
    s.live("UART receiver", words, cfg, **kw) if live else s.load(words, cfg, 0xFF, **kw)
    s.add(["go", 0])
    t, edges, want, level = 3 * bit * FPGA, [], [], 1

    def add(bits, length=1.0):
        nonlocal t, level
        for b in bits:
            if b != level: edges.append((round(t + rng.uniform(-FPGA / 2, FPGA / 2)), b)); level = b
            t += bit * FPGA * (1 + rate) * length
    for i in range(count):
        v = rng.randrange(1, 256); bits = uart.char(v, parity); what = damage[i] if i < len(damage) else None
        if what == "parity": bits[9] ^= 1; want.append((uart.PARITY, v))
        elif what == "framing": bits[-1] = 0; want.append((uart.FRAMING, v))
        elif what == "break": bits = [0] * 14; want.append((uart.BREAK, 0))
        elif what == "spike": add([0], 0.2); add([1], 1.8); want.append(v)
        else: want.append(v)
        add(bits + [1] * (1 if what is None and not damage else 2))
    s.stream("receive", f"UART receives {count} characters, {bit} clocks per bit, sender {rate:+.1%}", [],
             sum(2 if isinstance(v, tuple) else 1 for v in want), round(t) + 15 * bit * FPGA, edges, bit=bit, parity=parity, want=want)


def queue_suite(s):
    a = Stream()
    a.label("next"); a.take(0); a.event("took_last", 0, 0, "last"); a.give(source="tx0"); a.goto("next")
    a.label("last"); a.give(source="tx0", last=True); a.goto("next")
    s.load(a.build(), QUIET, 0xFF); s.add(["go", 0])
    rng = random.Random(6); data = [(rng.randrange(256), rng.random() < .1) for _ in range(299)] + [(0x5A, True)]
    s.stream("echo", "300 bytes through both queues", data, len(data), 200000, data=data)
    send(s, 12, 3, 200)
    receive(s, 12, 4, 200, rate=0.02, live=True)
    receive(s, 12, 5, 200, rate=-0.02, live=True)
    send(s, 104, 7, 8, parity=0, live=True)
    receive(s, 104, 8, 8, parity=0, damage=(None, "parity", "framing", "break", "spike"), live=True)


# ------------------------------------------------------------------------------------ CAN
class Talk:
    """Software nodes on a wired AND. `chip` stands for the chip: from it comes what the chip must do.
    The other nodes are what the controller plays, and their level is computed here, in advance.

    peers, chips: frames of each side. The peer's bits are ppm shorter. witness: one more node that only
    acknowledges. deaf: the peer hears nothing until the first error. damage: (side, frame, bit). A bit
    of the peer is then wrong at the chip alone, and a high bit of the chip is low for everybody."""
    def __init__(self, bit, ppm, peers, chips, witness=False, deaf=False, damage=()):
        peer, chip, more, ear = nodes = [can.Node(bit * (1 - ppm * 1e-6 * (k in (0, 2)))) for k in range(4)]
        ear.listen, peer.listen, more.listen = True, deaf, not witness
        for n in nodes: n.state, n.phase = "idle", 0.5
        peer.queue = list(peers)
        self.own, self.pin, self.waits, self.host = [], [], [], []
        first_bit = {peer: None, chip: None}; count = {peer: -1, chip: -1}; last = [1, 1]; quiet = t = 0
        while quiet < 14 * bit or peer.queue or chip.queue or t < 9 * bit:
            if t == 8 * bit: chip.queue = list(chips)
            hit = {side: any(first_bit[n] is not None and count[n] == k and b * n.period <= t - first_bit[n] < (b + 1) * n.period
                             for who, k, b in damage if who == side) for side, n in (("peer", peer), ("chip", chip))}
            clean = peer.out & more.out & chip.out & (not hit["chip"])
            own = (peer.out ^ hit["peer"]) & more.out & (not hit["chip"])
            here = own & chip.out
            for log, i, v in ((self.own, 0, own), (self.pin, 1, chip.out)):
                if v != last[i]: log.append((t * FPGA, int(v))); last[i] = v
            quiet = 0 if not here else quiet + 1
            busy = {n: n.sending is not None for n in (peer, chip)}; got, bad = len(chip.got), len(chip.errors)
            for n, level in ((peer, clean), (more, clean), (chip, here), (ear, here)): n.tick(level)
            t += 1
            for n in busy:
                if n.sending and not busy[n]:
                    first_bit[n] = t; count[n] += 1
                    if n is chip and own and peer.out: self.waits.append(t * FPGA)
            for f in chip.got[got:]:
                raw = can.pack(*can.as_sent(f)); self.host += [(b, i == len(raw) - 1) for i, b in enumerate(raw)]
            for why, _ in chip.errors[bad:]:
                self.host.append((can.NO_ACK if why == "ack" else can.SENT_BAD if busy[chip] else can.HEARD_BAD, True))
            if peer.errors or chip.errors: peer.listen = False
        assert not peer.queue and not chip.queue
        self.clocks, self.frames, self.errors = t * FPGA, ear.got, [why for why, _ in ear.errors]
        self.chip_errors = [why for why, _ in chip.errors]


def can_case(s, name, bit, ppm, peers=(), chips=(), **kw):
    k = Talk(bit, ppm, peers, chips, **kw)
    tx = [(b, i == len(raw) - 1) for f in chips for raw in [can.pack(*can.as_sent(f))] for i, b in enumerate(raw)]
    s.stream("can", f"CAN {12000 // bit} kbit/s: {name}", tx, len(k.host), k.clocks + 12 * bit * FPGA, k.own, k.waits, bit=bit,
             host=k.host, frames=k.frames, errors=k.errors, pin=k.pin, own=k.own, starts=k.waits)
    return k


def kinds(rng, remote=0):
    """Both formats, remote and data frames, all lengths, long runs of equal bits."""
    return [(rng.getrandbits(29 if ext else 11), ext, rtr, n, b"" if rtr else data[:n]) for ext, rtr, n, data in (
        (False, False, 8, bytes(8)), (True, False, 8, b"\xff" * 8), (False, True, remote, b""), (True, False, 1, rng.randbytes(8)), (False, False, 0, b""))]


def can_suite(s):
    rng = random.Random(24)

    def base(ident, n=2): return ident, False, False, n, rng.randbytes(n)

    def node(bit, live):
        rate = can.CLOCK // bit
        s.live("CAN node", can.firmware(rate), can.cfg(rate)) if live else s.load(can.firmware(rate), can.cfg(rate), 0xFF)
        s.add(["go", 0])
    node(48, False)
    for ppm in (4000, -4000): can_case(s, f"receive five frames, peer {ppm:+} ppm", 48, ppm, peers=kinds(rng))
    for ppm in (4000, -4000): can_case(s, f"send five frames, peer {ppm:+} ppm", 48, ppm, chips=kinds(rng))
    can_case(s, "lose an arbitration", 48, 3000, [base(0x100), base(0x2A5)], [base(0x2A7)])
    can_case(s, "win an arbitration", 48, 3000, [base(0x100), base(0x2A7)], [base(0x2A5)])
    can_case(s, "lose to a base frame with the same first 11 bits", 48, 3000, [base(0x100), base(0x155)], [(0x155 << 18 | 9, True, False, 1, b"\x3C")])
    can_case(s, "nobody acknowledges the first try", 48, 3000, chips=[base(0x321)], deaf=True)
    f = base(0x0F0); k = can.stuffed(can.frame_bits(*f)).index(1, 25)
    can_case(s, "a high bit of its own frame is low on the bus", 48, 3000, chips=[f], damage=[("chip", 0, k)])
    f = base(0x5A5, 1)
    for k in range(1, len(can.stuffed(can.frame_bits(*f)))):
        can_case(s, f"bit {k} of a received frame wrong", 48, 1000, [f], witness=True, damage=[("peer", 0, k)])
    node(96, True)
    can_case(s, "receive five frames, peer +4000 ppm", 96, 4000, peers=kinds(rng, 3))
    can_case(s, "send five frames, peer -4000 ppm", 96, -4000, chips=kinds(rng, 3))
    can_case(s, "lose an arbitration", 96, 3000, [base(0x100), base(0x012)], [base(0x013)])
    s.add(["stop"])


NEW = dict(start=start_suite, live=live_suite, queue=queue_suite, can=can_suite)
SUITES = ("smoke", "old", *NEW, "new", "full")


def make(name):
    s = Suite(name)
    if name == "smoke": first.usb_suite(s, ["nominal"], extra=False, stride=0)
    if name in ("old", "full"): first.usb_suite(s, list(first.RATES)); first.ether_suite(s); first.v1_suite(s)
    for k, f in NEW.items():
        if name in (k, "new", "full"): f(s)
    return s
