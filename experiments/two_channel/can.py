"""CAN 2.0 node: chip firmware, frame bytes, and an independent bus with peer nodes.

UIO0 goes to the transceiver's TXD, UIO2 comes from its RXD. The unit owns bit
timing, stuffing, arbitration and the CRC. The program owns acknowledgement,
error flags, retries and the filter. `Node` below is written from the bit rules
of ISO 11898-1 and shares no code with the chip or its firmware.
"""
from experiments.two_channel.chip import Asm, Board, config

CLOCK = 60_000_000
POLY = 0x4CD1                 # x^15+x^14+x^10+x^8+x^7+x^4+x^3+1, low bit first
# One-byte records for the host
SENT_BAD, HEARD_BAD, BUS_OFF, NO_ACK, LOST = 0xE1, 0xE2, 0xE3, 0xE4, 0xE5
LATE = 9                      # clocks from a sample point to an error flag that starts at once


def cfg(rate):
    half = CLOCK // rate // 2
    assert CLOCK == 2 * half * rate and 8 <= half <= 255
    return config(half, can=1, split=1, hold=1, idle=1, a=(15, POLY, 0), b=(15, POLY, 0))


def ones(a, name, count, bit, first=None):
    """Sample `count` bits one by one at three quarters. A low one is an error at once."""
    for i in range(count):
        a.branch_at(2, 1, first or bit * 3 // 4 // 2 * 2, f"{name}{i}", "late"); a.label(f"{name}{i}"); first = bit


def joining(a, bit):
    """Wait for seven quiet bits, and for more than three after them."""
    a.label("join"); a.event("quiet", 1, 4095, "join"); a.wait(3 * bit + bit // 2); a.event("quiet", 1, 0, "join")


def end_of_frame(a, bit):
    """Delimiter and six bits of the end. The unit samples the last of them a little later than the
    program, so wait for its word too. Else a pulse there would let the chip accept a frame and also
    destroy it, and the frame would come twice."""
    ones(a, "r", 7, bit); a.event("quiet", 1, bit // 2 - 4, "late")


def firmware(rate, accept=None):
    """accept: None for every frame, or (index, value, mask) checks on the first three bytes.

    host2 makes the node passive: it no longer drives error flags. Each failed frame gives the
    host a one-byte record, so the host keeps the error counters. It has to set host2 when many
    sends fail or nothing but HEARD_BAD comes, for such a node would block the bus, and to stop a
    node that goes on failing (see `Controller`). HEARD_BAD also stands for a disturbed gap and
    for another node's overload frame, which are no errors of this node. LOST: accepted frames
    went by because the host left the receive queue full. A frame can arrive twice, as on every
    CAN bus, if another node objects in the last bit of its end. After 16 failed sends in a row,
    not counting missing acknowledgements, the node sends BUS_OFF and stays silent until the host
    sets the host flag. A passive node does not wait eight bits longer than others after its own
    frame, as the standard asks. f0: a send is open. f1: nobody acknowledged it. f3: LOST is due.
    f4 to f6 and f2 count the failed sends.
    """
    bit = CLOCK // rate
    a = Asm()
    a.set(1, 1, 1)
    # A node takes part after ten quiet bits. From an "ack" on, the unit reports a low bit
    # before the tenth quiet one as a bad frame, so an earlier "ack" would hit good frames.
    joining(a, bit)
    a.label("next"); a.frame("drop", "ack")
    a.label("loop")
    a.event("rx_done", 1, 40, "poll")                  # almost all time is spent here
    # 3/4 of the last CRC bit has passed, plus a few clocks
    a.event("rx_err", 0, 0, "late")
    a.event("crc_b", 1, 0, "bad_crc")
    a.event("sending", 0, 0, "mine")
    a.event("f0", 0, 0, "sent")                        # noise can end our own last bit early
    a.label("other"); a.branch_at(2, 1, bit - 8, "delimiter", "late")
    a.label("delimiter"); a.wait(bit // 4 - 6); a.set(1, 0, 1)      # acknowledge for one bit
    a.wait(bit - 2); a.set(1, 1, 1)
    end_of_frame(a, bit)
    for index, value, mask in accept or ():
        a.match(index, value, "next", mask)
    a.event("crc_a", 1, 0, "full")                     # bytes were lost: the queue was full
    a.frame("commit", "ack"); a.goto("loop")

    a.label("mine")
    a.branch_at(2, 1, bit - 8, "delimiter2", "late")
    a.label("delimiter2"); a.wait(bit // 4 - 1); a.branch_at(2, 0, bit * 3 // 4 // 2 * 2, "heard", "alone")
    a.label("heard"); ones(a, "s", 8, bit, bit)        # delimiter and all seven bits of the end
    a.frame("drop", "ack", "tx_commit", lower=[0, 2]); a.mark(lower=[4, 5, 6]); a.goto("loop")

    a.label("sent"); a.event("tx_busy", 0, 0, "other"); a.event("under", 0, 0, "other"); a.goto("mine")

    a.label("bad_crc"); a.branch_at(2, 1, bit - 6, "wait_ack", "late")
    a.label("wait_ack"); a.wait(2 * bit - 2); a.goto("late")        # its flag starts after the delimiter
    a.label("alone"); a.frame(raise_=[1])
    a.label("late"); a.wait(bit // 4 - LATE)           # an error flag starts with the next bit
    a.event("host2", 0, 0, "passive")
    a.set(1, 0, 1); a.wait(6 * bit - 1); a.set(1, 1, 1)
    a.label("over"); a.frame("drop", "ack")
    a.event("f0", 1, 0, "heard_bad")
    a.event("tx_busy", 0, 0, "heard_bad")              # ours still waits for the bus: leave it
    a.event("f1", 0, 0, "no_ack")
    a.give("again", "value", SENT_BAD, last=True)
    a.label("again"); a.frame("tx_rewind", lower=[0])
    for i, f in enumerate((4, 5, 6)):                  # one more failure
        a.event(f"f{f}", 0, 0, f"carry{i}"); a.mark(raise_=[f]); a.goto("loop")
        a.label(f"carry{i}"); a.mark(lower=[f])
    a.event("f2", 0, 0, "off"); a.frame(raise_=[2]); a.goto("loop")
    a.label("off"); a.frame("drop", "host_clear", lower=[2]); a.give("off", "value", BUS_OFF, last=True)
    a.label("off2"); a.event("host", 1, 4095, "off2"); a.goto("join")
    a.label("no_ack"); a.frame("tx_rewind", lower=[0, 1]); a.give("loop", "value", NO_ACK, last=True); a.goto("loop")
    a.label("heard_bad"); a.give("loop", "value", HEARD_BAD, last=True); a.goto("loop")
    a.label("passive"); a.event("quiet", 1, 4095, "passive"); a.goto("over")     # let the others finish
    a.label("full"); a.frame("drop", "ack", raise_=[3]); a.goto("loop")

    a.label("poll"); a.event("f3", 0, 0, "tell")
    a.label("told"); a.event("f0", 0, 0, "open")
    a.event("tx_ready", 1, 0, "loop")
    a.frame(send=True, payload=True, crc=1, raise_=[0]); a.goto("loop")
    a.label("tell"); a.give("told", "value", LOST, last=True); a.frame(lower=[3]); a.goto("told")
    # The send ends early when another node wins. This node is then a receiver, and offers
    # its frame again.
    a.label("open"); a.event("tx_busy", 0, 0, "loop"); a.event("under", 1, 0, "loop")
    a.event("rx_done", 0, 0, "loop")                   # a wrong bit of our own ends the frame by now
    a.frame("tx_rewind", lower=[0]); a.goto("loop")
    return a.build()


# -------------------------------------------------- bytes between host and chip
def pack(ident, data=b"", ext=False, rtr=False, dlc=None):
    n = len(data) if dlc is None else dlc
    # The chip counts the bytes of a frame by its length field. Any other number would go wrong on the bus.
    if not 0 <= ident < 1 << (29 if ext else 11): raise ValueError("the identifier has too many bits")
    if not 0 <= n <= 15 or len(data) != (0 if rtr else min(n, 8)): raise ValueError("the data does not fit the length field")
    if not ext:
        return bytes([ident >> 9, ident >> 1 & 255, (ident & 1) << 7 | rtr << 6 | n]) + bytes(data)
    base, low = ident >> 18, ident & 0x3FFFF
    return bytes([base >> 9, base >> 1 & 255, (base & 1) << 7 | 0x60 | low >> 17,
                  low >> 9 & 255, low >> 1 & 255, (low & 1) << 7 | rtr << 6 | n]) + bytes(data)


def unpack(raw):
    """(identifier, extended, remote, length field, data)"""
    base = raw[0] << 9 | raw[1] << 1 | raw[2] >> 7
    if raw[2] & 0x20:
        low = (raw[2] & 1) << 17 | raw[3] << 9 | raw[4] << 1 | raw[5] >> 7
        return base << 18 | low, True, bool(raw[5] & 64), raw[5] & 15, bytes(raw[6:])
    return base, False, bool(raw[2] & 64), raw[2] & 15, bytes(raw[3:])


# ------------------------------------------------------------ independent bus
def crc15(bits):
    """As printed in the standard: high bit first."""
    r = 0
    for b in bits:
        nxt = b ^ r >> 14 & 1
        r = r << 1 & 0x7FFF
        if nxt: r ^= 0x4599
    return r


def number(bits):
    v = 0
    for b in bits: v = v << 1 | b
    return v


def field(v, n): return [v >> i & 1 for i in range(n - 1, -1, -1)]


def frame_bits(ident, ext, rtr, dlc, data):
    if ext: head = [0] + field(ident >> 18, 11) + [1, 1] + field(ident & 0x3FFFF, 18) + [int(rtr), 0, 0] + field(dlc, 4)
    else: head = [0] + field(ident, 11) + [int(rtr), 0, 0] + field(dlc, 4)
    bits = head + [b for x in data for b in field(x, 8)]
    return bits + field(crc15(bits), 15)


def stuffed(bits):
    out, run = [], 0
    for b in bits:
        run = run + 1 if out and out[-1] == b else 1
        out.append(b)
        if run == 5: out.append(1 - b); run = 1
    return out


class Node:
    """An active or listening CAN node with its own clock. tick(level) returns the level it drives."""
    def __init__(self, period, sample=0.75, sjw=0.2, listen=False, delay=0):
        self.period, self.point, self.sjw, self.listen = period, sample, sjw, listen
        self.phase, self.prev, self.sampled = 0.0, 1, False
        self.seen, self.synced = 1, False  # the last sampled level, and one correction between samples
        self.out = self.nxt = 1
        self.state, self.count = "join", 0
        self.queue, self.sent, self.got, self.errors = [], [], [], []
        self.sending = None
        self.pipe = [1] * delay            # transceiver loop delay in clocks

    def tick(self, level):
        self.phase += 1 / self.period
        if self.prev and not level:
            if self.synced and not self.sampled: pass         # one correction between two samples
            elif self.state in ("idle", "join") or self.state == "gap" and self.count == 2:
                self.phase, self.sampled, self.synced = 0.0, False, True
                if self.state != "join" and self.queue and not self.listen: self.begin()
            elif self.out and self.seen and not self.synced:      # a sender ignores its own edges
                self.synced = True
                late = self.phase if not self.sampled else self.phase - 1
                self.phase -= max(-self.sjw, min(self.sjw, late))
        self.prev = level
        if self.phase >= self.point and not self.sampled:
            self.sampled, self.seen, self.synced = True, level, False; self.take(level)
        if self.phase >= 1:
            self.phase -= 1; self.sampled = False
            if self.state == "idle" and self.queue and not self.listen: self.begin()
            self.out = 1 if self.listen else self.nxt
        self.pipe.append(self.out)
        return self.pipe.pop(0)

    def begin(self):
        self.sending = stuffed(frame_bits(*self.queue[0])) + [1] * 10
        self.at, self.out = 0, 0
        self.nxt = 0

    def fail(self, why):
        self.errors.append((why, len(self.bits)))
        self.sending = None
        self.state, self.count, self.nxt = "flag", 0, 0

    def take(self, b):
        s = self.state
        if s == "join":
            self.count = self.count + 1 if b else 0
            if self.count == 11: self.state = "idle"
            return
        if s == "flag":
            self.count += 1
            if self.count == 6: self.state, self.count, self.nxt = "delimiter", 0, 1
            return
        if s == "delimiter":
            if b: self.count += 1
            elif self.count: self.bits = []; return self.fail("delimiter")
            if self.count == 8: self.state, self.count = "gap", 0
            return
        if s in ("idle", "gap"):
            if b:
                self.count += 1
                if s == "gap" and self.count == 3: self.state = "idle"
                return
            if s == "gap" and self.count < 2:      # overload condition: treated as an error here
                self.bits = []; return self.fail("gap")
            self.state, self.bits, self.run, self.last, self.tail = "frame", [], 0, 1, 0
            self.total = None
        # inside a frame
        if self.sending:
            want = self.sending[self.at]
            if want != b and not (self.tail == 2 and not b):
                region = 32 if len(self.bits) > 13 and self.bits[13] else 12
                if want and not b and 0 < len(self.bits) <= region: self.sending = None
                else: return self.fail("bit")
        if not self.tail:
            if self.run == 5:
                if b == self.last: return self.fail("stuff")
                self.run, self.last = 1, b
                if len(self.bits) == self.total: self.tail = 1
            else:
                self.run = self.run + 1 if b == self.last and self.bits else 1
                self.last = b; self.bits.append(b)
                n = len(self.bits)
                if n == 19 and not self.bits[13]: self.size(12, 15)
                if n == 39 and self.bits[13]: self.size(32, 35)
                if n == self.total and self.run != 5: self.tail = 1
        else:
            t, self.tail = self.tail, self.tail + 1
            if t == 1:
                if not b: return self.fail("form")
                self.good = crc15(self.bits[:-15]) == number(self.bits[-15:])
                self.nxt = 0 if self.good and not self.sending else 1
                if self.sending: self.at += 1
                return
            if t == 2:
                self.nxt = 1
                self.acked = not b
                if self.sending and b: return self.fail("ack")
            elif t == 3:
                if not b: return self.fail("form")
                if not self.good: return self.fail("crc")
            elif not b:
                return self.fail("end")                # at the last bit a receiver keeps the frame
            if t == 9 and not self.sending: self.keep(self.got)
            if t == 10:
                if self.sending: self.keep(self.sent); self.queue.pop(0); self.sending = None
                self.state, self.count = "gap", 0
                return
        if self.sending:
            self.at += 1; self.nxt = self.sending[self.at]

    def size(self, rtr, dlc):
        self.header = (rtr, dlc)
        n = min(number(self.bits[dlc:dlc + 4]), 8)
        self.total = dlc + 4 + (0 if self.bits[rtr] else 8 * n) + 15

    def keep(self, where):
        rtr, dlc = self.header; b = self.bits
        ext = bool(b[13])
        ident = number(b[1:12] + b[14:32]) if ext else number(b[1:12])
        body = b[dlc + 4:-15]
        where.append((ident, ext, bool(b[rtr]), number(b[dlc:dlc + 4]),
                      bytes(number(body[i:i + 8]) for i in range(0, len(body), 8))))


class Bus:
    """A wired AND of the chip's channels and the peers. As a line it serves one channel."""
    def __init__(self, nodes=(), chip_delay=0):
        self.nodes, self.level, self.log = list(nodes), 1, []
        self.chips, self.damage, self.t = {}, None, None
        self.chip_delay = chip_delay

    def line(self, key):
        self.chips[key] = [1] * (self.chip_delay + 1)

        def one(t, drive):
            value, oe = drive
            pipe = self.chips[key]
            pipe.append(value & 1 if oe & 1 else 1)
            del pipe[0]
            if self.t != t:
                self.t = t
                level = min([p[0] for p in self.chips.values()] + [n.pipe[-1] if n.pipe else n.out for n in self.nodes])
                if self.damage: level = self.damage(t, level)
                for n in self.nodes: n.tick(level)
                self.level = level; self.log.append(level)
            return self.level << 2
        return one


# ------------------------------------------------------------------- scenarios
class Controller:
    """The host next to the chip, serving any number of channels in turn. It keeps a broken node from
    blocking the bus, as the fault confinement of ISO 11898-1 asks.

    tec, the transmit error counter: 8 more for a bad send, 1 less for a good one. A missing acknowledgement
    counts only below 128. bad: HEARD_BAD since the last good frame. From tec 128 or bad 16 on, the stall
    flag makes the node passive: it drives no more error flags. Above 255, or when the chip itself reports
    BUS_OFF, the node stays off the bus for QUIET bit times and then sends what is still waiting.
    """
    LIMIT, PASSIVE, OFF = 16, 128, 255
    # A node may come back after 128 gaps of 11 high bits. In bus-off it hands over no frames to count,
    # so take the time that 128 of the longest frames need, with an error in each.
    QUIET = 23_000

    def __init__(self, ports, bit):
        self.ports, self.bit = ports, bit
        self.todo = {p: [] for p in ports}
        self.got = {p: [] for p in ports}
        self.records = {p: [] for p in ports}
        self.part = {p: [] for p in ports}
        self.bad = {p: 0 for p in ports}
        self.tec = {p: 0 for p in ports}
        self.inside = {p: [] for p in ports}         # frames that the chip holds until they are sent
        self.passive = {p: False for p in ports}
        self.back = {p: None for p in ports}         # when to come back, and with which command

    def send(self, port, *frame): self.todo[port].append((pack(*frame), 0))

    def note(self, port, record):
        self.records[port].append(record); self.bad[port] += record == HEARD_BAD
        if record == SENT_BAD or record == NO_ACK and self.tec[port] < self.PASSIVE: self.tec[port] += 8
        if record == BUS_OFF: self.leave(port, 4)
        elif self.tec[port] > self.OFF: port.command(13); self.leave(port, 14)

    def leave(self, port, command):
        self.back[port] = port.t + self.QUIET * self.bit, command
        self.bad[port] = self.tec[port] = 0
        if command == 14:                            # the queues are empty now, and the flags are clear
            if self.todo[port]: self.todo[port][0] = self.todo[port][0][0], 0
            self.todo[port][:0] = [(raw, 0) for raw in self.inside[port]]
            self.inside[port], self.part[port], self.passive[port] = [], [], False

    def step(self, port):
        """At most one byte each way. True if anything moved."""
        moved = False
        if self.back[port] and port.t >= self.back[port][0]:
            port.command(self.back[port][1]); self.back[port] = None
        if self.back[port] and self.back[port][1] == 14: return False
        if port.rx_count():
            b, last = port.pop(); part = self.part[port]; part.append(b); moved = True
            if last:
                self.part[port] = []
                if len(part) == 1: self.note(port, b)
                else: self.got[port].append(unpack(bytes(part))); self.bad[port] = 0
                if self.back[port]: return True
        inside, todo = self.inside[port], self.todo[port]
        if inside or todo:
            held = port.tx_count(); begun = todo[0][1] if todo else 0
            while inside and held - begun <= sum(map(len, inside[1:])):
                inside.pop(0); self.tec[port] = max(0, self.tec[port] - 1)
            if todo and (begun or held + len(todo[0][0]) <= 64):
                raw = todo[0][0]; port.push(raw[begun], last=begun + 1 == len(raw)); moved = True
                if begun + 1 == len(raw): inside.append(raw); todo.pop(0)
                else: todo[0] = raw, begun + 1
        passive = self.tec[port] >= self.PASSIVE or self.bad[port] >= self.LIMIT
        if passive != self.passive[port]: port.command(7 if passive else 8); self.passive[port] = passive
        return moved

    def run(self, clocks):
        end = self.ports[0].t + clocks
        while self.ports[0].t < end:
            if not any([self.step(p) for p in self.ports]):
                for _ in range(20): self.ports[0].tick()


def join(bus, rate, channels=(0,), **kw):
    """A chip on the bus with a node on each of the given channels."""
    lines = [bus.line(n) if n in channels else None for n in (0, 1)]
    board = Board(*lines)
    for n in channels: board.load(n, firmware(rate, **kw), cfg(rate))
    board.start(channels[0])
    return Controller([board.port(n) for n in channels], CLOCK // rate)


def random_frame(rng, ident=None):
    ext = rng.random() < .5 if ident is None else ident >= 1 << 11
    if ident is None: ident = rng.getrandbits(29 if ext else 11)
    rtr = rng.random() < .15
    dlc = rng.randrange(9)
    data = b"" if rtr else rng.choice((bytes(8), b"\xff" * 8, rng.randbytes(8)))[:dlc]
    return ident, ext, rtr, dlc, data


def as_sent(f):
    """Arguments for pack() from a frame tuple."""
    return f[0], f[4], f[1], f[2], f[3]
