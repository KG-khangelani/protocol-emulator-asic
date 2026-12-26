"""A complete low-speed USB keyboard on one channel, its controller, and a computer to plug it into.

The chip answers every token by itself: endpoint 0 for set-up, endpoint 1 for key
reports, each with its own data toggle. `Keyboard` is the program of the controller
next to the chip. It sees bytes only. `Computer` asks what an operating system asks.
It drives the line with the independent bus and packets of frame_unit/usb.py and
shares no code with the firmware or with `Keyboard`.
"""
from experiments.frame_unit import usb
from experiments.frame_unit.usb import ACK, CFG, DATA0, DATA1, IN, NAK, OUT, SETUP, STALL
from experiments.two_channel.chip import Asm, Board

# First byte of each packet in the transmit queue. A packet that is only this byte is empty.
FOR_0, FOR_1, FOR_1_RESTART = 0, 1, 3      # restart: this packet is DATA0, whatever came before
FLIP = DATA0 ^ DATA1
ONE_BYTE = 480               # a handshake ends after 8 bits. With one more byte it is not a handshake (USB 2.0, 8.4.5)


REPLY = 240                  # clocks from the end of a packet to the answer, beyond the fixed path: see `firmware`


def firmware(reply=REPLY):
    """Endpoint 0, and interrupt IN endpoint 1.

    f0: next IN data of endpoint 0 is DATA1. f1: next OUT data is DATA1. f2: last accepted packet
    was a SETUP. f3: bus reset seen, until the next SETUP. f4: next data of endpoint 1 is DATA1.
    host: endpoint 1 is halted. host2: endpoint 0 answers STALL. host3: endpoint 1 exists.
    TX1: the device address. While received bytes wait for the controller, IN and OUT get NAK.
    An answer may begin 2 to 6.5 bits after a packet (USB 2.0, 7.1.18). It begins after about 5 here, because some
    simple hosts still drive the line, or do not listen yet, when it comes as early as it may.
    """
    a = Asm()

    def addressed():
        """Token for this address and endpoint 0, with a good CRC5."""
        a.event("crc_b", 1, 0, "drop"); a.match(1, None, "drop"); a.match(2, 0, "drop", 0x07)

    def fetch(halted, tag):
        """The first byte of the queued packet says which endpoint it is for."""
        a.frame("drop", "ack"); a.wait(reply)
        a.event("rx_empty", 1, 0, "nak"); a.event(halted, 0, 0, "stall")
        a.event("tx_ready", 1, 0, "nak")
        a.take(0, "nak"); a.match(3, tag, "other", 0x01)

    a.label("drop"); a.frame("drop", "ack")
    a.label("idle"); a.event("rx_done", 1, 4095, "quiet")
    a.label("packet"); a.event("rx_err", 0, 0, "drop")
    a.match(0, IN, "not_in")
    a.event("crc_b", 1, 0, "drop"); a.match(1, None, "drop", 0x7F); a.match(2, 0, "drop", 0x07)
    a.match(1, 0x80, "in0", 0x80)
    a.event("host3", 1, 0, "drop"); fetch("host", 1)
    a.match(3, 2, "keep", 0x02); a.mark(lower=[4])
    a.label("keep"); a.event("f4", 0, 0, "one"); a.goto("zero")
    a.label("in0"); fetch("host2", 0)
    a.event("f0", 0, 0, "one")
    for name, pid in (("zero", DATA0), ("one", DATA1)):
        a.label(name); a.event("took_last", 0, 0, name + "_empty")
        a.frame(send=True, head=pid, payload=True, crc=1); a.goto("sent")
        a.label(name + "_empty"); a.frame(send=True, head=pid, crc=1); a.goto("sent")

    a.label("sent"); a.event("tx_busy", 0, 4095, "sent")
    a.event("in_frame", 1, 1200, "resend"); a.event("rx_done", 1, ONE_BYTE, "resend")
    a.event("rx_err", 0, 0, "resend"); a.match(0, ACK, "resend")
    a.match(3, 0, "sent1", 0x01)
    a.frame("drop", "ack", "tx_commit", flip=[0]); a.goto("idle")
    a.label("sent1"); a.frame("drop", "ack", "tx_commit"); a.event("f4", 0, 0, "lower")
    a.mark(raise_=[4]); a.goto("idle")
    a.label("lower"); a.mark(lower=[4]); a.goto("idle")
    # Not an ACK. Keep the packet: it may be the host's retry.
    a.label("resend"); a.frame("tx_rewind"); a.goto("idle")

    a.label("stall"); a.frame(send=True, head=STALL); a.goto("finish")
    a.label("other"); a.frame("tx_rewind")
    a.label("nak"); a.frame(send=True, head=NAK)
    a.label("finish"); a.event("tx_busy", 0, 4095, "finish"); a.goto("idle")

    def body(name):
        """Wait for the data packet. The longest one can take more than one full wait."""
        a.event("in_frame", 1, 1200, "drop")
        a.event("rx_done", 1, 4095, name + "_long"); a.goto(name + "_got")
        a.label(name + "_long"); a.event("rx_done", 1, 4095, "drop")
        a.label(name + "_got"); a.event("rx_err", 0, 0, "drop")
        a.match(0, 0x43, "packet", 0x77)           # no data packet: the token was repeated

    a.label("not_in"); a.match(0, SETUP, "not_setup"); addressed()
    a.frame("drop", "ack"); body("setup"); a.event("crc_a", 1, 0, "drop"); a.match(0, DATA0, "drop")
    a.frame("commit", "ack", raise_=[0, 1, 2], lower=[3]); a.goto("reply")

    a.label("not_setup"); a.match(0, OUT, "drop"); addressed()
    a.event("rx_empty", 1, 0, "full")
    a.frame("drop", "ack", lower=[2]); body("out"); a.event("crc_a", 1, 0, "drop")
    a.event("host2", 0, 0, "refuse")
    a.match(0, DATA0, "is1")
    a.event("f1", 0, 0, "repeat"); a.goto("take")
    a.label("is1"); a.match(0, DATA1, "drop")
    a.event("f1", 1, 0, "repeat")
    a.label("take"); a.frame("commit", "ack", flip=[1]); a.goto("reply")
    a.label("repeat"); a.frame("drop", "ack")      # already taken, acknowledge again
    a.label("reply"); a.wait(reply); a.frame(send=True, head=ACK); a.goto("finish")
    # The controller has not read the last packet. The CRC of this one is not needed.
    a.label("full"); a.frame("drop", "ack"); body("full")
    a.frame("drop", "ack"); a.wait(reply); a.goto("nak")
    a.label("refuse"); a.frame("drop", "ack"); a.wait(reply); a.goto("stall")

    # Both lines low at seven moments over 6 us is a bus reset. The spacings avoid
    # multiples of a bit, so edges cannot imitate it. Any packet ends the check at once.
    a.label("quiet")
    for k, gap in enumerate((0, 61, 67, 53, 71, 59, 66)):
        if gap:
            a.event("rx_done", 1, gap, f"low{k}"); a.goto("packet")
        a.label(f"low{k}"); a.wait_pin(0, 0, 0, "idle"); a.wait_pin(1, 0, 0, "idle")
    a.frame("drop", "ack", raise_=[3], lower=[0, 1, 2]); a.goto("idle")
    return a.build()


# ------------------------------------------------ controllers as coroutines
class Desk:
    """Runs the controllers next to one board, one clock at a time.

    A controller is a generator. It yields one action and gets the result back:
    ("look", selector), ("pop",), ("push", byte, last, alt), ("command", code),
    ("rest", clocks) or ("time",), its own timer. So controllers, boards and line
    models can all run at once, each at its own speed.
    """
    def __init__(self, board, controllers):
        self.board = board
        self.jobs = [[n, c, None, 0] for n, c in controllers.items()]     # port, coroutine, result, until
        self.clocks = self.run()

    t = property(lambda self: self.board.t)

    def tick(self): next(self.clocks)

    def run(self):
        while True:
            idle = True
            for job in list(self.jobs):
                if self.board.t < job[3]: continue
                try: action, *rest = job[1].send(job[2])
                except StopIteration: self.jobs.remove(job); continue
                job[2] = None
                if action == "rest": job[3] = self.board.t + rest[0]; continue
                if self.board.chosen != job[0]:
                    self.board.chosen = job[0]
                    yield from self.command(9 + job[0])
                job[2] = yield from getattr(self, action)(*rest)
                idle = False
            if idle: self.board.tick(); yield

    def hold(self, ui, n=5):
        for _ in range(n): self.board.tick(ui); yield
        return self.board.uo

    def flip(self, kind):
        self.board.toggle[kind] ^= 1
        return self.board.toggle[kind]

    def command(self, code): yield from self.hold(0x40 | self.flip("c") << 4 | code)

    def push(self, byte, last=False, alt=False):
        if last: yield from self.command(1)
        if alt: yield from self.command(2)
        for n in (byte & 15, byte >> 4): yield from self.hold(0x20 | self.flip("n") << 4 | n)

    def look(self, reg):
        return (yield from self.hold(0x60 | reg | (self.board.toggle["p"] << 3 if reg & 16 else 0), 1))

    def time(self):
        return self.board.t
        yield

    def pop(self):
        byte = yield from self.look(16)
        yield from self.hold(0x70 | self.flip("p") << 3)
        return byte


def text(s): return bytes([2 * len(s) + 2, 3]) + s.encode("utf-16-le")


# 1209:0001 is the public test number of pid.codes. The report format is the keyboard of HID 1.11, appendix B.1.
DEVICE = bytes([18, 1, 0x10, 1, 0, 0, 0, 8, 9, 0x12, 1, 0, 0, 1, 1, 2, 0, 1])
REPORT = bytes.fromhex("05010906a101050719e029e71500250175019508810295017508810195057501"
                       "05081901290591029501750391019506750815002565050719002965" "8100c0")
HID = bytes([9, 0x21, 0x11, 1, 0, 1, 0x22, len(REPORT), 0])
CONFIG = bytes([9, 2, 34, 0, 1, 1, 0, 0x80, 50, 9, 4, 0, 0, 1, 3, 1, 1, 0]) + HID + bytes([7, 5, 0x81, 3, 8, 0, 10])
TEXTS = [bytes([4, 3, 9, 4]), text("Protocol emulator"), text("Tiny keyboard 1")]      # the last one fills whole packets
MS = 60_000


class Keyboard:
    """The controller's program. `reports` is the list of 8-byte key reports still to give to the chip.

    A queued packet leaves the chip only when the host has acknowledged it, so the exact
    transmit count tells which packets were delivered. A new SETUP removes all queued
    packets; reports among them are queued again later, with the same first byte.
    `pace`: clocks between two looks at the chip. `patience`: how long a control transfer
    may stand still before reports go on. The host may believe that it has ended, because
    the last acknowledgement can get lost.
    """
    def __init__(self, pace=25, patience=50 * MS):
        self.pace, self.patience, self.moved = pace, patience, 0
        self.reports, self.leds, self.idle_rate, self.protocol = [], 0, 0, 1
        self.seen = []                       # every request, for tests
        self.last, self.last_at = bytes(8), 0
        self.forget()

    def forget(self):
        self.inside, self.again, self.reply = [], [], []
        self.stage, self.want, self.data, self.address = None, 0, b"", None
        self.configured, self.halted, self.fresh = 0, False, True

    def press(self, *keys, shift=False): self.reports.append(bytes([2 * shift, 0, *keys] + [0] * (6 - len(keys))))

    def type(self, s):
        """Letters only: one report for the key down, one for the key up."""
        for c in s: self.press(ord(c.lower()) - 93, shift=c.isupper()); self.press()

    def run(self):
        while True:
            if (yield "look", 13) >> 7: yield from self.bus_reset()
            elif (yield "look", 10) >> 3: yield from self.packet()
            else:
                yield from self.feed()
                yield "rest", self.pace

    def bus_reset(self):
        """USB allows 10 ms for this. The address must not change while an old packet is unread."""
        for code in (6, 5, 8, 12): yield "command", code
        yield "push", 0, False, True
        while (yield "look", 10) >> 3: yield ("pop",)
        self.forget()
        self.protocol, self.idle_rate = 1, 0
        # Event f3 stays until the next SETUP, so wait here for one.
        while (yield "look", 13) >> 7: yield "rest", 50

    # ---- received packets
    def packet(self):
        """Read one. The chip answers NAK until the last byte is taken, so old replies are removed before that."""
        raw, setup, alone = [], 0, True
        while True:
            last = (yield "look", 10) >> 2 & 1
            if last:
                setup = (yield "look", 13) >> 6 & 1
                alone = (yield "look", 10) >> 3 == 1
                if setup or self.stage == "read": yield from self.withdraw()
                if setup: yield "command", 8
            raw.append((yield ("pop",)))
            if last: break
        body, self.moved = bytes(raw[1:-2]), (yield ("time",))
        if setup and not alone: return            # a newer SETUP is behind it
        if setup: yield from self.request(body)
        elif self.stage == "read": self.stage = None                 # status stage
        elif self.stage == "write" and self.want:
            self.data += body; self.want -= len(body)
            if self.want <= 0: yield from self.done()

    def settle(self):
        """Drop what the host has acknowledged from the list of packets in the chip."""
        n = yield "look", 15
        while sum(len(b) + 1 for _, b in self.inside) > n: self.inside.pop(0); self.moved = yield ("time",)
        return n

    def withdraw(self):
        yield from self.settle()
        yield "command", 6
        self.again = [p for p in self.inside if p[0] & 1] + self.again
        self.inside, self.reply = [], []

    def feed(self):
        """Give the chip the next packet when there is room. Reports wait for the end of a control transfer."""
        n = yield from self.settle()
        if self.stage and (yield ("time",)) - self.moved > self.patience:
            yield from self.withdraw()
            self.stage, n = None, 0
            yield "rest", 1000                   # a packet that has just started must find the queue empty
        if self.stage == "write" and not self.want and not self.reply and not self.inside:
            self.stage = None
            if self.address is not None: yield "push", self.address, False, True
            self.address = None
        source = self.reply if self.reply else self.again if not self.stage else []
        if not self.stage and not source and self.configured and not self.halted:
            # A repeat only while no report waits in the chip, or a new key would wait behind old ones.
            if self.idle_rate and not self.reports and not any(t & 1 for t, _ in self.inside) and (yield ("time",)) - self.last_at > self.idle_rate * 4 * MS:
                self.reports.append(self.last)
            if self.reports:
                self.last = self.reports.pop(0); self.last_at = yield ("time",)
                source = self.again = [(FOR_1_RESTART if self.fresh else FOR_1, self.last)]
                self.fresh = False
        if source and n + 1 + len(source[0][1]) <= 64:
            tag, body = source.pop(0)
            self.inside.append((tag, body))
            yield "push", tag, not body, False
            for i, b in enumerate(body): yield "push", b, i == len(body) - 1, False

    # ---- requests
    def request(self, setup):
        self.seen.append(setup)
        kind, code, value, index = setup[0], setup[1], setup[2] | setup[3] << 8, setup[4] | setup[5] << 8
        self.want, self.data, self.setup = setup[6] | setup[7] << 8, b"", (kind, code, value, index)
        self.address, self.stage = None, "write"
        if kind & 0x80:
            answer = self.answer(kind, code, value, index)
            if answer is None: yield from self.stall(); return
            size, answer = self.want, answer[:self.want]
            self.stage = "read"
            self.reply = [(FOR_0, answer[i:i + 8]) for i in range(0, len(answer), 8)]
            # A short answer ends with a short packet, which may have to be empty.
            if len(answer) < size and len(answer) % 8 == 0: self.reply.append((FOR_0, b""))
        elif not self.want: yield from self.done()
        elif (kind, code) != (0x21, 9) or self.want > 8: yield from self.stall()

    def stall(self):
        self.stage = None
        yield "command", 7

    def answer(self, kind, code, value, index):
        top, low = value >> 8, value & 255
        if (kind, code) == (0x80, 6):
            if top == 3: return TEXTS[low] if low < len(TEXTS) else None
            return {1: DEVICE, 2: CONFIG}.get(top)
        if (kind, code) == (0x81, 6): return {0x21: HID, 0x22: REPORT}.get(top)
        if (kind, code) == (0x82, 0) and index in (0, 0x80, 0x81): return bytes([index == 0x81 and self.halted, 0])
        return {(0x80, 0): bytes(2), (0x80, 8): bytes([self.configured]), (0x81, 0): bytes(2),
                (0x81, 10): bytes(1), (0xA1, 1): self.last, (0xA1, 2): bytes([self.idle_rate]),
                (0xA1, 3): bytes([self.protocol])}.get((kind, code))

    def done(self):
        """A request without data, or all its data has come. Act, then queue the empty status packet."""
        kind, code, value, index = self.setup
        if (kind, code) == (0, 5): self.address = value & 127                 # used after the status stage
        elif (kind, code) == (0, 9) and value < 2:
            self.configured = value
            yield from self.restart(value)
            yield "command", 11 if value else 12
        elif (kind, code, index) == (1, 11, 0) and not value: yield from self.restart(1)
        elif (kind, code, value, index) == (2, 1, 0, 0x81): yield from self.restart(1)
        elif (kind, code, value, index) == (2, 3, 0, 0x81): self.halted = True; yield "command", 4
        elif (kind, code) == (0x21, 9): self.leds = self.data[0]
        elif (kind, code) == (0x21, 10): self.idle_rate = value >> 8
        elif (kind, code) == (0x21, 11): self.protocol = value
        else: yield from self.stall(); return
        self.reply = [(FOR_0, b"")]

    def restart(self, keep):
        """Endpoint 1 begins again with DATA0 and without a halt."""
        self.reports = [b for _, b in self.again] + self.reports if keep else []
        self.again, self.fresh, self.halted = [], True, False
        yield "command", 5


# --------------------------------------------------------- the other end
def ask(kind, code, value=0, index=0, length=0):
    return bytes([kind, code, value & 255, value >> 8, index & 255, index >> 8, length & 255, length >> 8])


class Unusable(Exception): """The device refuses what it must know, or it is no low-speed keyboard or mouse."""


def need(good):
    if not good: raise Unusable


def plug_in(address):
    """What an operating system asks a new device, in its order.

    Yields "reset" or (address, request, data) and gets the answer. Returns what it learned.
    It reads the lengths, names and endpoints from the descriptors, as a system must.
    """
    yield "reset"
    first = yield 0, ask(0x80, 6, 0x100, 0, 64), b""
    yield "reset"
    need((yield 0, ask(0, 5, address), b"") is not None)
    device = yield address, ask(0x80, 6, 0x100, 0, 18), b""
    need(first and device == first[:18] and len(device) == device[0] == 18 and device[7] == 8)
    head = yield address, ask(0x80, 6, 0x200, 0, 9), b""
    need(head and len(head) == 9)
    config = yield address, ask(0x80, 6, 0x200, 0, head[2] | head[3] << 8), b""
    need(config and len(config) == head[2] | head[3] << 8 and config[:9] == head)
    languages = yield address, ask(0x80, 6, 0x300, 0, 255), b""
    names = []
    for i in filter(None, device[14:17]):
        need(languages and len(languages) >= 4)
        s = yield address, ask(0x80, 6, 0x300 | i, languages[2] | languages[3] << 8, 255), b""
        need(s and s[0] == len(s) and s[1] == 3)
        names.append(s[2:].decode("utf-16-le", "replace"))
    parts, at = {}, 0
    while at < len(config):
        need(2 <= config[at] <= len(config) - at)
        parts.setdefault(config[at + 1], config[at:at + config[at]]); at += config[at]
    interface, hid, end = (parts.get(k, b"") for k in (4, 0x21, 5))
    need(len(interface) == 9 and len(hid) >= 9 and len(end) == 7)
    need(interface[5] == 3 and end[2] & 0x80 and end[3] == 3)
    need((yield address, ask(0, 9, config[5]), b"") is not None)
    # Reports only when something changes. A mouse may refuse this, and then it just sends more of them.
    yield address, ask(0x21, 10, 0, interface[2]), b""
    report = yield address, ask(0x81, 6, 0x2200, interface[2], hid[7] | hid[8] << 8), b""
    need(report and len(report) == hid[7] | hid[8] << 8)
    return dict(device=device, config=config, names=names, report=report,
                endpoint=end[2] & 15, size=end[4], interval=end[6])


class Computer(usb.Host):
    """A host port with an operating system behind it. It checks every reply bit, gap and toggle."""
    def __init__(self, keyboard, channel=0, seed=1, jitter=0, period=usb.BIT):
        self.rng = usb.random.Random(seed)
        self.bus = usb.Bus(self.rng)
        board = Board(*((None, self.bus) if channel else (self.bus, None)))
        board.load(channel, firmware(), CFG); board.start(channel)
        self.chip, self.jitter, self.period, self.gaps = Desk(board, {channel: keyboard.run()}), jitter, period, []
        self.keyboard, self.address, self.toggle, self.next_frame = keyboard, 0, DATA0, 0
        self.answer = self.answer_0 = None       # last reply on endpoint 1, and to data on endpoint 0
        self.between = lambda: None              # called between the transactions of a control transfer
        self.idle(400)

    def close(self): self.chip.board.close()

    def frame(self):
        """A keep-alive once per millisecond: two bits low, one bit idle."""
        if self.chip.t >= self.next_frame:
            self.next_frame = self.chip.t + MS
            self.bus.reset = True; self.idle(80); self.bus.reset = False; self.idle(140)

    def until(self, act, limit=400):
        """Repeat after NAK, and three times after silence."""
        silent = 0
        for _ in range(limit):
            self.between()
            self.frame()
            r = act()
            pid = r[0] if isinstance(r, tuple) else r
            if pid is None: silent += 1; assert silent < 4, "no answer"
            elif pid != NAK: return r
            else: self.idle(300)
        raise AssertionError("NAK for too long")

    def reset(self, clocks=12000):
        self.bus.reset = True; self.idle(clocks); self.bus.reset = False; self.idle(600)
        self.address, self.toggle = 0, DATA0

    def control(self, address, request, data=b""):
        """One control transfer. None if the device refuses it."""
        assert self.until(lambda: self.setup(address, request)) == ACK
        n = request[6] | request[7] << 8
        body, pid = b"", DATA1
        if request[0] & 0x80 and n:
            while True:
                r = self.until(lambda: self.get(address))
                if r[0] == STALL: return None
                assert r[0] == pid, "wrong toggle on endpoint 0"
                body += r[1]; pid ^= FLIP
                assert len(r[1]) <= 8 and len(body) <= n
                if len(r[1]) < 8 or len(body) == n: break
            return body if self.until(lambda: self.out(address, DATA1, b"")) == ACK else None
        for i in range(0, len(data), 8):
            self.answer_0 = self.until(lambda: self.out(address, pid, data[i:i + 8]))
            if self.answer_0 == STALL: return None
            pid ^= FLIP
        r = self.until(lambda: self.get(address))
        if r[0] == STALL: return None
        assert r == (DATA1, b""), r
        if request[:2] == b"\0\x05": self.address = request[2]; self.idle(2000)
        if request[:2] in (b"\0\x09", b"\2\1", b"\1\x0b"): self.toggle = DATA0
        return b""

    def ask(self, *request, data=b""): return self.control(self.address, ask(*request), data)

    def plug_in(self, address=5):
        script, answer = plug_in(address), None
        while True:
            try: step = script.send(answer)
            except StopIteration as end: self.found = end.value; return self.found
            answer = self.reset() if step == "reset" else self.control(*step)

    def poll(self, ack=True, mutate=None):
        """One look at endpoint 1. A new report, or None. A repeated report is acknowledged and dropped."""
        self.frame()
        r = self.get(self.address, ack=ack, endpoint=1, mutate=mutate)
        if r is None or r[0] in (NAK, STALL): self.answer = r and r[0]; return None
        self.answer = r[0]
        if not ack or r[0] != self.toggle: return None
        self.toggle ^= FLIP
        return r[1]


def letters(reports):
    """Text from boot keyboard reports, by the HID usage tables: 4 is the letter a."""
    out, held = "", set()
    for r in reports:
        assert len(r) == 8 and r[1] == 0
        now = {k for k in r[2:] if k}
        for k in sorted(now - held): out += chr(k + (61 if r[0] & 0x22 else 93))
        held = now
    return out


if __name__ == "__main__":
    print(len(firmware()), "words")
    k = Keyboard(); pc = Computer(k)
    print(pc.plug_in()["names"], pc.chip.t, "clocks")
    k.type("Hello")
    got = [r for r in (pc.poll() for _ in range(80)) if r]
    print(letters(got), "reply gaps", min(pc.gaps), max(pc.gaps), "bits, fights", pc.bus.fights)
