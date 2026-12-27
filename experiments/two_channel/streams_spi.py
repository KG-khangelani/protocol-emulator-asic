"""SPI streams: a controller for plain bytes, a faster one, and a target.

Pins: 0 CS (low while selected), 1 MOSI, 2 MISO, 3 SCK. High bit first.

`controller`. One byte in the transmit queue is one byte on MOSI. The end mark
raises CS after its byte. The clock waits while the transmit queue is empty or
the receive queue is full, so nothing is ever lost. Each byte gives one received
byte, and the last one carries the end mark. With read=False there are no
received bytes, only one marked 0 when CS is high again.

`controller_early` samples one bit and drives the next one in the same clock.
That makes 20 MHz possible, but the queue must hold the bits one place early:
send `early(data)`, one byte more than the data. Received bytes are plain.

`target`. A reply is one queued frame, also in the form `early(data)`. Queue it
whole. It starts at the first byte if it was queued before CS fell. Otherwise
0xFF is sent, and the reply starts at least one byte after it was queued. 0xFF
also follows the reply, and is all that `early(b"")` sends. What the other side did not fetch is thrown away when CS
rises. The host gets every received byte, then one marked byte: 0 good, 1 CS rose
or the clock stopped inside a byte, 2 a byte was lost because the queue was
full, 3 the reply was not queued in time. After code 2 it ignores further
transfers until the host has read that code.

Independent: `Target` and `Controller` below know only the four SPI modes. They
measure setup, hold and gaps on the pins and share no code with the programs.
"""
from experiments.two_channel.streams import QUIET, Stream

CS, MOSI, MISO, SCK = 0, 1, 2, 3
GOOD, CUT, OVER, LATE = 0, 1, 2, 3


def early(data):
    """The same bits, one place earlier: seven filler bits, then the data, then one filler bit."""
    v = (127 << 8 * len(data) + 1) | int.from_bytes(data, "big") << 1 | 1
    return v.to_bytes(len(data) + 1, "big")


def _levels(mode):
    """SCK at rest, SCK in the first half of a bit, SCK in the second half (its start is the sampling edge)."""
    cpol, cpha = mode >> 1, mode & 1
    return cpol, cpol ^ cpha, 1 - cpol ^ cpha


def controller(mode=0, period=4, read=True, late=False):
    """period: clocks per bit, 4 or more; 3 with read=False. The target must answer within period - 3
    clocks after its launching edge. late=True shortens the second half of the clock and allows period - 1."""
    a = Stream(); k = 1 << SCK
    rest, first, second = _levels(mode)
    assert period >= (4 if read or late else 3)

    def bit(*extra, end=False):
        a.drive(MOSI, MISO, mask=k, value=first * k)
        for e in extra: e()
        if late:
            high = (period - 2) // 2
            a.w(max(0, period - 3 - high - len(extra))); a.set(k, second * k, k); a.w(high - 1)
            if end and rest == second: a.w(1)          # no launching edge after the last bit
            else: a.set(k, first * k, k)
            a.sample(MOSI, MISO)
        else:
            a.w(max(0, period // 2 - 1 - len(extra))); a.set(k, second * k, k)
            a.sample(MOSI, MISO, clocks=period - period // 2 - 1)

    def rest_of_byte(end=False):
        name = f"b{len(a.words)}"
        a.loop(6, name); bit(); a.label(name); bit(end=end)
    a.set(11, 1 | rest * k, 11)
    a.label("idle"); a.take(0, "idle")
    a.set(1, 0, 1); a.w(period)
    if late and rest == second: a.set(k, first * k, k); a.w(2)
    a.event("took_last", 0, 0, "only")
    # A byte whose predecessor is already delivered. The first bit stays on the pins while the queue is empty.
    a.label("fresh"); bit(lambda: a.take(0, "fresh")); rest_of_byte()
    a.event("took_last", 0, 0, "last")
    a.label("more")
    bit(*[lambda: a.give("more")] * read, lambda: a.take(0, "fresh"))
    for _ in range(7): bit()
    a.event("took_last", 1, 0, "more")
    a.label("last"); bit(*[lambda: a.give("last")] * read); rest_of_byte(True); a.goto("end")
    a.label("only"); bit(); rest_of_byte(True)
    a.label("end"); a.set(k, rest * k, k); a.w(period // 2)
    a.label("report"); a.give("report", "rx" if read else "value", last=True)
    a.set(1, 1, 1); a.w(period); a.goto("idle")
    return a.build(), QUIET, {}


def controller_early(mode=0, period=3, read=True):
    """period: 3 or more. The target must answer within 2 clocks at 3 clocks per bit, else within `period`."""
    a = Stream(); k = 1 << SCK
    rest, first, second = _levels(mode)
    launch = max(2, period - 2)

    def bits(n, end=False):
        for i in range(n):
            a.w(max(0, launch - 2 - (launch - 2) // 2)); a.set(k, second * k, k); a.w((launch - 2) // 2)
            if end and i == n - 1 and rest == second: a.w(1)
            else: a.set(k, first * k, k)
            a.w(period - launch - 1); a.step(MOSI, MISO)
    a.set(11, 1 | rest * k, 11)
    a.label("idle"); a.take(0, "idle")
    a.set(1, 0, 1); a.step(MOSI, MISO, "lsb"); a.goto("begin")       # the jump forgets the other seven bits
    a.label("begin"); a.w(max(0, period - 3))
    a.set(k, first * k, k)
    a.label("load"); a.take(0, "load"); a.event("took_last", 1, 0, "byte"); a.goto("last")
    a.label("byte"); bits(8)
    if read: a.label("give"); a.give("give")
    a.label("next"); a.take(0, "next"); a.event("took_last", 1, 0, "byte")
    a.label("last"); a.loop(7, "eighth"); bits(1); a.label("eighth"); bits(1, True)
    a.w(period // 2)
    a.label("report"); a.give("report", "rx" if read else "value", last=True)
    a.set(1, 1, 1); a.w(period); a.goto("idle")
    return a.build(), QUIET, {}


def target(mode=0, pause=32, stall=2000):
    """pause: clocks without an edge between two bytes before the program looks at CS. CS must stay high at least
    pause + 8 clocks, and MISO is let go within that time. stall: the same inside a byte. Then the byte is given up.

    SCK may have 6 clocks for a bit (10 MHz) with 45 to 55 % duty, back to back or with short gaps. After a gap
    longer than `pause`, modes 0 and 2 need 52 ns from the sampling edge to the next launching edge (8.7 MHz at 45 %).
    From CS low to the first edge of SCK: 8 clocks (133 ns) in modes 0 and 2, 4 clocks (67 ns) in modes 1 and 3.
    That holds for a reply which is queued at any moment. 2 clocks less are enough if it was queued long before."""
    a = Stream(); cs, out = 1 << CS, 1 << MISO
    rest, first, second = _levels(mode)

    def edge(level, clocks=stall, to="cut"): a.wait_pin(SCK, level, clocks, to)

    def body(kind, reg, *flags):
        """Seven bits, then the first bit of the next byte. Between two bytes a jump does no harm,
        but there are only a few clocks, so most ways from one body to the next have no extra jump."""
        a.label(kind + "_in")
        if rest == first: edge(first)
        a.label(kind)
        if rest == second: edge(first, pause, kind + "_look"); edge(second)
        else: edge(second, pause, kind + "_look")
        a.step(MISO, MOSI, reg=reg); a.mark(flags)
        a.loop(7, kind + "_byte"); edge(first); edge(second); a.step(MISO, MOSI, reg=reg); a.label(kind + "_byte")
        a.give("over")

    a.set(out, out, 0); a.until(CS, 1)          # the loader leaves the pins low
    a.label("idle"); a.take(0, "empty"); a.event("took_last", 0, 0, "hollow"); a.mark([5])       # f5: a reply is open
    a.until(CS, 0); a.step(MISO, MOSI, "lsb"); a.take(0, "short")    # the jump forgets the other seven bits
    a.goto("live_in")
    a.label("empty"); a.wait_pin(CS, 0, 8, "idle"); a.set(out, out, out); a.goto("fill_in")
    a.label("short"); a.set(out, out, out); a.goto("hole_in")
    a.label("hollow"); a.until(CS, 0); a.set(out, out, out); a.goto("done_in")           # a reply without a byte

    a.label("next"); a.take(0, "hole_in")
    body("live", 0, 5); a.event("took_last", 1, 0, "next")
    body("done", 1); a.goto("done_in")
    body("hole", 1, 4)                                               # f4: the reply did not come in time
    a.label("more"); a.take(0, "fill_in"); a.goto("live_in")
    body("fill", 1); a.goto("more")
    for kind in ("live", "done", "hole", "fill"):
        a.label(kind + "_look"); a.test(CS, 1, kind); a.goto("end")

    a.label("over"); a.until(CS, 1); a.set(out, 0, 0); a.mark([6]); a.goto("end")
    a.label("cut"); a.until(CS, 1); a.set(out, 0, 0); a.mark([7])
    a.label("end"); a.set(out, 0, 0)
    a.event("f5", 1, 0, "report")
    a.label("rest"); a.event("took_last", 0, 0, "report"); a.take(0, "rest"); a.goto("rest")
    a.label("report")
    for flag, code in (("f7", CUT), ("f6", OVER), ("f4", LATE)):
        a.event(flag, 0, 0, f"code{code}")
    a.label("code0"); a.give("code0", "value", GOOD, last=True); a.goto("again")
    for code in (CUT, OVER, LATE):
        a.label(f"code{code}"); a.give(f"code{code}", "value", code, last=True)
        if code != LATE: a.goto("again")
    a.label("again"); a.mark(lower=[4, 5, 6, 7]); a.until(CS, 1); a.goto("idle")
    return a.build(), QUIET, dict(tx1=0xFF)


# ------------------------------------------------------------ independent peers
class Target:
    """An SPI device. Answers `delay` clocks after the launching edge and checks MOSI around the sampling edge."""
    def __init__(self, mode, answer, delay=0.0, setup=1.0, hold=1.0):
        self.cpol, self.cpha = mode >> 1, mode & 1
        self.answer, self.delay, self.setup, self.hold = iter(answer), delay, setup, hold
        self.frames, self.sent, self.samples, self.edges = [], [], [], []
        self.faults = []
        self.cs, self.sck, self.mosi, self.moved = 1, self.cpol, 1, -99
        self.level, self.coming = None, None         # MISO, and (time, level) of its next change

    def launch(self, now):
        if self.n % 8 == 0: self.byte = next(self.answer); self.sent[-1].append(self.byte)
        self.coming = (now + self.delay, self.byte >> 7 - self.n % 8 & 1); self.n += 1

    def __call__(self, t, drive):
        value, oe = drive
        now = t - 1                                  # outputs changed just after the last clock
        cs, mosi, sck = (value | ~oe) >> CS & 1, (value | ~oe) >> MOSI & 1, value >> SCK & 1
        if mosi != self.mosi:
            if not self.cs and self.samples and now - self.samples[-1][-1] < self.hold: self.faults.append(("hold", now))
            self.mosi, self.moved = mosi, now
        if cs != self.cs:
            self.cs = cs; self.edges.append((now, cs))
            if sck != self.cpol: self.faults.append(("clock at rest", now))
            if not cs:
                self.frames.append([]); self.sent.append([]); self.samples.append([now]); self.n = 0
                if not self.cpha: self.launch(now)
            else:
                bits = self.frames[-1]
                if len(bits) % 8: self.faults.append(("bits", len(bits)))
                self.frames[-1] = bytes(int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))
                self.sent[-1] = bytes(self.sent[-1][:len(self.frames[-1])])     # one byte may be prepared in vain
                self.level = self.coming = None
        if sck != self.sck:
            self.sck = sck
            if not cs:
                if (sck != self.cpol) != self.cpha:          # the sampling edge
                    if now - self.moved < self.setup: self.faults.append(("setup", now))
                    self.frames[-1].append(mosi); self.samples[-1].append(now)
                else: self.launch(now)
        if self.coming and self.coming[0] <= t: self.level, self.coming = self.coming[1], None
        pins = value & oe | 0xFF & ~oe
        return pins & ~(1 << MISO) | (1 if self.level is None else self.level) << MISO


class Controller:
    """An SPI controller with its own clock. MISO must be steady from `setup` before to `hold` after each sample."""
    def __init__(self, mode, period, phase=0.0, duty=0.5, setup=0.6, hold=0.0, lead=16):
        self.cpol, self.cpha = mode >> 1, mode & 1
        self.period, self.duty, self.setup, self.hold, self.lead = period, duty, setup, hold, lead
        self.plan, self.at, self.free, self.now, self.phase = [], 0, 0, 0, phase
        self.pins = {CS: 1, MOSI: 1, SCK: self.cpol}
        self.miso, self.changed, self.sampled = 1, -99, -99
        self.got, self.faults, self.released = [], [], []

    def add(self, data, gap=lambda k: 0, idle=200, cut=None):
        """One transaction. gap(k): clocks before byte k. cut: raise CS after so many bits."""
        t = max(self.free, self.now + self.phase) + idle; p = self.plan; n = 0
        p.append((t, CS, 0)); t += self.lead
        for k, byte in enumerate(data):
            t += gap(k)
            for i in range(8):
                if cut is not None and n == cut: break
                n += 1
                half = t + self.period * self.duty
                if self.cpha:
                    p += [(t, SCK, 1 - self.cpol), (t, MOSI, byte >> 7 - i & 1), (half, SCK, self.cpol), (half, "sample", 0)]
                else:
                    p += [(t, MOSI, byte >> 7 - i & 1), (half, SCK, 1 - self.cpol), (half, "sample", 0),
                          (t + self.period, SCK, self.cpol)]
                t += self.period
        p.append((t + self.lead, CS, 1)); self.free = t + self.lead

    def __call__(self, t, drive):
        value, oe = drive; self.now = t
        miso = value >> MISO & 1 if oe >> MISO & 1 else None
        if miso != self.miso:
            self.miso, self.changed = miso, t - 1
            if self.pins[CS] == 0 and t - 1 - self.sampled < self.hold: self.faults.append(("hold", t))
            if miso is None: self.released.append(t - 1)
        while self.at < len(self.plan) and self.plan[self.at][0] <= t:
            when, pin, level = self.plan[self.at]; self.at += 1
            if pin == "sample":
                if when - self.changed < self.setup or miso is None: self.faults.append(("setup", when - self.changed))
                self.sampled = when; self.got[-1].append(miso or 0)
            else:
                self.pins[pin] = level
                if pin == CS and not level: self.got.append([])
        return 0xF0 | 1 << MISO | sum(v << p for p, v in self.pins.items())

    done = property(lambda self: self.at == len(self.plan))

    def bytes(self):
        return [bytes(int("".join(map(str, g[i:i + 8])), 2) for i in range(0, len(g) - 7, 8)) for g in self.got]
