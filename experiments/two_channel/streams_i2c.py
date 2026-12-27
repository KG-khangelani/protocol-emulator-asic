"""I2C streams: a controller for whole transactions, and a target with its address on the chip.

Pins: 2 SCL, 3 SDA, both only ever pulled low. Pin 0 stays an input.

Controller queue: one frame for each part of a transaction, made by `transaction`.
The first byte is the address with the read bit. For a write the data follow, for
a read one placeholder for each byte to fetch. The marked last byte is 1 for a
STOP, or 0 when the next frame begins with a repeated START. SCL stays low while
the transmit queue is empty or the receive queue is full. The host gets the bytes
that were read, then after the STOP one marked byte: 0 done, 1 no answer to the
address, 2 a data byte was refused, 3 the bus was stuck for a millisecond. After
an error the rest of the transaction is thrown away. Command 6 does not end a
transaction that has begun: the program takes the next bytes for its rest. To give
one up, queue its end, or use commands 13 and 14 and free the bus afterwards.

Target: the receive queue holds marked events and unmarked data. Events: 1 write
begins, 2 read begins, 3 it ended, 4 the clock stopped inside a byte. At event 2 the host
empties the transmit queue, queues the first bytes to send and gives command 4. SCL stays
low until then, later while there is no byte, and while the receive queue is full. So a
host that is late never sends old bytes. What was queued in vain stays until the next read.

Limits of the target. It sees a START or a STOP inside a byte only in the first bit. After
any other it is deaf until the clock has stood still for 1.1 ms, and can disturb others until
then. It has no filter against short pulses: Fast mode asks for one of 50 ns, outside the chip.

Independent: `Bus`, `Device`, `Commander` and `Timing` below are written from the
I2C specification (UM10204) and share no code with the programs.
"""
from experiments.two_channel.streams import CLOCK, QUIET, Stream

SPARE, SCL, SDA = 0, 2, 3
C, D = 1 << SCL, 1 << SDA
DONE, NO_ANSWER, REFUSED, STUCK = 0, 1, 2, 3
WRITE, READ, END, BROKEN = 1, 2, 3, 4

# Clocks of 1/60 us: whole bit, low part, data hold, START hold, START and STOP setup, bus free
PLAN = {100_000: (600, 330, 18, 250, 290, 350), 400_000: (150, 95, 18, 40, 40, 100),
        1_000_000: (60, 36, 7, 18, 18, 40)}


def transaction(*parts):
    """Queue frames for one transaction. A part is (address, bytes to write) or (address, count to read)."""
    out = []
    for i, (address, what) in enumerate(parts):
        read = isinstance(what, int)
        if read and what < 1: raise ValueError("a read needs one byte: only a refused byte frees SDA for the STOP")
        out.append(bytes([address << 1 | read]) + (bytes(what) if read else what) + bytes([i + 1 == len(parts)]))
    return out


def controller(rate):
    """rate: 100000, 400000 or 1000000. A slow rise of SCL and a stretched clock only make the bits longer."""
    bit, low, hold, start_hold, setup, free = PLAN[rate]
    high = bit - low - 3                    # from the clock that sees SCL high to the falling edge
    a = Stream()

    def rise():
        a.set(C, 0, 0); a.until(SCL, 1, "stuck")

    def eight(tx, rx, reg):
        name = f"b{len(a.words)}"; a.loop(8, name)
        a.drive(tx, rx, od=True, reg=reg); a.w(low - hold - 1); rise()
        a.sample(tx, rx, clocks=high - 1); a.set(C, 0, C); a.w(hold - 1)
        a.label(name)

    def pulse(sda):
        """One more bit from the program: an acknowledge. SCL is low before and after."""
        a.set(D, 0, 0 if sda else D); a.w(low - hold - 1); rise(); a.w(high - 1); a.set(C, 0, C); a.w(hold - 1)
    a.set(C | D, 0, 0)
    a.label("idle"); a.take(0, "idle")
    a.until(SCL, 1, "stuck"); a.until(SDA, 1, "stuck"); a.w(free)
    a.label("start"); a.set(D, 0, D); a.w(start_hold - 1); a.set(C, 0, C)
    a.mark([4])                                      # f4: this byte is an address
    a.w(hold - 2)
    a.label("send"); eight(SDA, SPARE, 0)
    a.set(D, 0, 0); a.w(low - hold - 1); rise(); a.w(high // 2 - 1)
    a.test(SDA, 0, "refused"); a.w(high - high // 2 - 1); a.set(C, 0, C)
    a.w(hold - 5)
    a.event("f4", 1, 0, "write"); a.mark(lower=[4]); a.match(3, 1, "write", 1)
    a.label("read"); a.take(0, "read"); a.event("took_last", 0, 0, "trailer")
    a.label("fetch"); eight(SPARE, SDA, 1)
    a.label("give"); a.give("give")
    a.label("ahead"); a.take(0, "ahead"); a.event("took_last", 0, 0, "enough")
    pulse(0); a.set(D, 0, 0); a.goto("fetch")
    a.label("enough"); pulse(1); a.goto("trailer")
    a.label("write"); a.take(0, "write"); a.event("took_last", 1, 0, "send")

    a.label("trailer"); a.match(3, 1, "again", 1); a.mark([5])       # f5: nothing is left in the queue
    a.label("stop"); a.w(hold); a.set(D, 0, D); a.w(low - hold - 1); rise(); a.w(setup - 1); a.set(D, 0, 0)
    a.until(SDA, 1, "stuck")                         # no STOP if somebody still holds SDA
    a.label("report")
    a.event("f5", 0, 0, "code")
    a.label("rest"); a.take(0, "rest"); a.event("took_last", 1, 0, "rest"); a.match(3, 1, "rest", 1)
    a.label("code")
    a.event("f7", 0, 0, "code3"); a.event("f6", 1, 0, "code0"); a.event("f4", 1, 0, "code2")
    for code in (NO_ANSWER, REFUSED, STUCK, DONE):
        a.label(f"code{code}"); a.give(f"code{code}", "value", code, last=True)
        if code != DONE: a.goto("clean")
    a.label("clean"); a.mark(lower=[4, 5, 6, 7]); a.goto("idle")

    a.label("again"); a.set(D, 0, 0)
    a.label("next"); a.take(0, "next"); a.w(low - 8); rise(); a.w(setup); a.goto("start")
    a.label("refused"); a.mark([6]); a.w(high // 2); a.set(C, 0, C); a.goto("stop")
    a.label("stuck"); a.set(C | D, 0, 0); a.mark([7]); a.goto("report")
    return a.build(), QUIET, dict(tx1=0xFF)


def target(address, rate=400_000):
    """rate: the fastest speed on the bus. Slower controllers work too, with one limit: in the first bit of a byte
    SCL may stay high for 23, 6 or 5 us at 100k, 400k and 1M. After that a controller which moves SDA less
    than 80 ns after SCL falls can be misread."""
    # hold: UM10204 asks every device for 300 ns up to 400k. setup: before SCL is let go after a stretch, for the
    # slowest rise of SDA and the data setup: 1250, 400 and 170 ns.
    hold, setup, look, blocks = {100_000: (18, 75, 200, 1), 400_000: (18, 24, 25, 2), 1_000_000: (3, 10, 9, 4)}[rate]
    a = Stream()

    def edge(level, to="broken"): a.until(SCL, level, to)

    def bits(n, name, to="broken"):
        """Receive n bits. SCL is low before and after."""
        a.loop(n, name); a.drive(SPARE, SDA, od=True, reg=1); edge(1, to); a.sample(SPARE, SDA); edge(0, to)
        a.label(name)

    def event(code):
        name = f"e{len(a.words)}"; a.label(name); a.give(name, "value", code, last=True)

    def acknowledge():
        """SCL is already held low. The controller may wait before its clock for as long as it likes."""
        a.w(hold); a.set(D, 0, D); a.w(setup); a.set(C, 0, 0); a.until(SCL, 1); a.until(SCL, 0); a.w(hold)
    a.set(C | D, 0, 0)
    a.label("idle"); a.until(SDA, 1); a.until(SDA, 0); a.test(SCL, 1, "idle")
    a.until(SCL, 0)
    a.label("address"); bits(8, "whole", "idle")
    a.copy(0); a.match(3, address << 1, "other"); a.set(C, 0, C)
    event(WRITE)
    a.label("take"); acknowledge()
    a.set(D, 0, 0)
    # In the first bit of a byte the controller may also send a STOP or a repeated START.
    a.until(SCL, 1); a.test(SDA, 1, "zero")
    a.drive(SPARE, SDA, od=True, reg=1); a.sample(SPARE, SDA)
    # A one stays sampled as long as no jump is taken, so this waits in a chain and not in a loop. The time
    # between two looks at SDA is shorter than the shortest START. SDA low with SCL low is only the next bit.
    for k in range(blocks):
        for _ in range(7):
            a.v1(f"WAIT_PIN pin={SCL} level=0 timeout={look} on_timeout=skip"); a.loop(0, f"fell{k}")
            a.v1(f"WAIT_PIN pin={SDA} level=0 timeout=0 on_timeout=skip"); a.test(SCL, 0, "restart")
        a.loop(0, f"high{k}")
        a.label(f"fell{k}"); a.loop(0, f"fell{k + 1}" if k + 1 < blocks else "fell")      # one jump is too short
        a.label(f"high{k}")
    a.goto("long"); a.label("long"); a.test(SDA, 1, "restart"); a.drive(SPARE, SDA, od=True, reg=1); a.sample(SPARE, SDA)
    a.wait_pin(SCL, 0, look, "long"); a.label("fell"); a.loop(0, "seven")
    a.label("check"); a.test(SDA, 0, "stop")
    a.label("zero"); a.wait_pin(SCL, 0, 9, "check")
    a.label("over"); a.w(hold); a.set(D, 0, D); a.w(1)               # sample a zero of our own
    a.drive(SPARE, SDA, od=True, reg=1); a.sample(SPARE, SDA)
    a.label("seven"); bits(7, "byte")
    a.set(C, 0, C)
    a.label("give"); a.give("give"); a.goto("take")

    a.label("restart"); a.until(SCL, 0); a.set(C, 0, C); event(END); a.set(C, 0, 0); a.goto("address")
    a.label("stop"); a.test(SCL, 1, "over"); event(END); a.goto("idle")

    a.label("other"); a.match(3, address << 1 | 1, "idle"); a.set(C, 0, C)
    a.frame("host_clear"); event(READ); a.label("fresh"); a.event("host", 1, 0, "fresh"); acknowledge()
    a.label("reply"); a.set(C, 0, C); a.w(hold)
    a.label("fetch"); a.take(0, "fetch")
    a.loop(8, "sent")
    a.drive(SDA, SPARE, od=True); a.w(setup); a.set(C, 0, 0); edge(1); a.sample(SDA, SPARE); edge(0); a.w(hold)
    a.label("sent")
    a.set(D, 0, 0); a.until(SCL, 1); a.test(SDA, 0, "enough"); a.until(SCL, 0); a.goto("reply")
    a.label("enough"); a.until(SCL, 0); a.set(C, 0, C); event(END); a.set(C, 0, 0); a.goto("idle")
    a.label("broken"); a.set(C | D, 0, 0); event(BROKEN); a.goto("idle")
    return a.build(), QUIET, dict(tx1=0xFF)


class Memory:
    """The host behind `target`: 256 bytes. The first byte written is the position, as in a small EEPROM.
    `events` keeps every marked byte."""
    def __init__(self, host, port, ahead=4):
        self.host, self.port, self.ahead = host, port, ahead      # ahead: bytes to queue before they are asked for
        self.cells, self.events = bytearray(range(256)), []
        self.at, self.mode, self.first, self.told = 0, None, False, True
        host.service[port] = self

    def next_cell(self): self.at = self.at + 1 & 255

    def __call__(self):
        port, got = self.port, self.host.got[self.port]
        for b, mark in got:
            if mark:
                self.events.append(b)
                if self.mode == READ:                # take back what was queued in vain
                    self.at = self.at - port.tx_count() & 255; port.command(6)
                self.mode, self.first, self.told = b if b in (WRITE, READ) else None, b == WRITE, b != READ
            elif self.first: self.at, self.first = b, False
            else: self.cells[self.at] = b; self.next_cell()
        got.clear()
        if self.mode != READ or port.tx_count() >= self.ahead: return False
        port.push(self.cells[self.at]); self.next_cell()
        if not self.told: port.command(4); self.told = True
        return True


# ------------------------------------------------------------ independent bus
NS = 1e9 / CLOCK
LIMITS = {     # UM10204 table 10, ns: low, high, START hold, START setup, data setup, STOP setup, bus free
    100_000: (4700, 4000, 4000, 4700, 250, 4000, 4700), 400_000: (1300, 600, 600, 600, 100, 600, 1300),
    1_000_000: (500, 260, 260, 260, 50, 260, 500)}
NAMES = "low high start_hold start_setup data_setup stop_setup free".split()


class Timing:
    """Smallest value of every time in the specification, seen on the bus."""
    def __init__(self):
        self.least = {n: 1e9 for n in NAMES}
        self.scl = self.sda = 1; self.rise = self.fall = self.change = self.stop = self.start = None
        self.rises, self.odd = [], 0

    def note(self, name, since, now):
        if since is not None: self.least[name] = min(self.least[name], (now - since) * NS)

    def __call__(self, now, scl, sda):
        if scl != self.scl and sda != self.sda and self.scl: self.odd += 1        # both at once: no legal edge
        if sda != self.sda:
            if self.scl and scl:
                if sda: self.note("stop_setup", self.rise, now); self.stop = now
                else:
                    self.note("start_setup", self.rise, now); self.note("free", self.stop, now)
                    self.start, self.stop = now, None
            self.change = now
        if scl != self.scl:
            if scl:
                self.note("low", self.fall, now); self.rise = now; self.rises.append(now)
                self.note("data_setup", self.change, now)
            else:
                self.note("high", self.rise, now); self.fall = now
                if self.start is not None: self.note("start_hold", self.start, now); self.start = None
        self.scl, self.sda = scl, sda

    def broken(self, rate):
        return {n: v for (n, v), least in zip(self.least.items(), LIMITS[rate]) if v < least}


class Bus:
    """Two wires with pull-ups. A line rises `rise` clocks later than at once when the last one lets go.
    `hold` and `setup`: the shortest time from a fall of SCL to a change of SDA by the chip, and from that to
    the moment when the chip lets SCL go, in ns."""
    def __init__(self, *peers, rise=0):
        self.peers, self.rise, self.timing = peers, rise, Timing()
        self.low_until = [-99, -99]; self.pushed = 0
        self.levels = (1, 1)
        self.hold = self.setup = 1e9; self.own, self.fell, self.moved = 0, -1e9, -1e9

    def __call__(self, t, drive):
        value, oe = drive
        if (oe ^ self.own) & D:
            self.moved = t
            if not self.levels[0]: self.hold = min(self.hold, (t - self.fell) * NS)
        if self.own & ~oe & C: self.setup = min(self.setup, (t - self.moved) * NS)
        self.own, before = oe, self.levels[0]
        self.pushed |= value & oe & (C | D)            # nobody may drive a high level
        low = [oe >> SCL & 1, oe >> SDA & 1]
        for p in self.peers:
            for i, v in enumerate(p.step(t, *self.levels)): low[i] |= v
        for i in (0, 1):
            if low[i]: self.low_until[i] = t + self.rise
        self.levels = tuple(int(not low[i] and t > self.low_until[i]) for i in (0, 1))
        if before and not self.levels[0]: self.fell = t
        self.timing(t, *self.levels)
        return 0xF3 | self.levels[0] << SCL | self.levels[1] << SDA


class Device:
    """A target: keeps what is written, answers reads from `answer`. stretch(): clocks to hold SCL after a byte."""
    def __init__(self, address, answer=(), refuse=None, stretch=lambda: 0, delay=5):
        self.address, self.answer, self.refuse, self.stretch, self.delay = address, iter(answer), refuse, stretch, delay
        self.scl = self.sda = 1
        self.state, self.log = "idle", []
        self.out, self.later, self.hold = 0, None, 0

    def step(self, t, scl, sda):
        if self.scl and scl and sda != self.sda:
            if sda:
                self.log.append("P")
                self.state = "idle"
            else: self.state, self.n, self.byte = "address", 0, 0
            self.later, self.out = None, 0
            if not sda: self.log.append("S")
        elif scl and not self.scl and self.state != "idle":
            if self.n < 8:
                if self.state != "read": self.byte = self.byte << 1 | sda
            elif self.state == "read": self.more = not sda
            self.n += 1
        elif self.scl and not scl and self.state != "idle": self.fall(t)
        self.scl, self.sda = scl, sda
        if self.later and self.later[0] <= t: self.out, self.later = self.later[1], None
        return t < self.hold, self.out

    def fall(self, t):
        out = 0
        if self.n == 8 and self.state != "read":
            if self.state == "address":
                mine = self.byte >> 1 == self.address
                self.log.append(("address", self.byte, mine)); self.count = 0
                if not mine: self.state = "idle"
            else:
                self.log.append(self.byte); mine = self.count != self.refuse; self.count += 1
            out = mine
        elif self.n == 9:
            self.n = 0
            if self.state == "address": self.state = "read" if self.byte & 1 else "write"; self.more = True
            self.byte = 0
            self.hold = t + self.stretch()
            if self.state == "read":
                if self.more: self.byte = next(self.answer); self.log.append(("sent", self.byte))
                else: self.state = "idle"
        if self.state == "read" and self.n < 8: out = not self.byte >> 7 - self.n & 1
        self.later = (max(t + self.delay, self.hold - 25), int(out))      # data first, then the clock


class Commander:
    """A controller with its own clock, run by a script of transactions with the parts of `transaction`.
    low, high, hold: clocks, and rate checks are left to `Timing`. pause(): extra clocks with SCL low before a byte."""
    def __init__(self, low, high, setup=None, hold=0.0, free=None, phase=0.0, pause=lambda: 0):
        self.low, self.high, self.hold, self.pause = low, high, hold, pause
        self.setup, self.free = setup or high, free or low
        self.scl = self.sda = 0
        self.script, self.done, self.now, self.wake = [], [], phase, None
        self.work = self.run(); self.want = next(self.work)

    def step(self, t, scl, sda):
        self.level = scl, sda
        while True:
            if self.want == "high":
                if not scl: break
                self.now = max(self.now, t)
            elif self.want == "script":
                if not self.script: break
                self.now = max(self.now, t)
            elif self.want > t: break
            else: self.now = self.want
            self.want = next(self.work)
        return self.scl, self.sda

    def after(self, clocks): return self.now + clocks

    def clock(self, sda_low):
        """One bit. SCL is low before and after. Returns SDA at the end of the high part."""
        yield self.after(self.hold); self.sda = sda_low
        yield self.after(self.low - self.hold); self.scl = 0
        yield "high"
        yield self.after(self.high); level = self.level[1]; self.scl = 1
        return level

    def run(self):
        while True:
            yield "script"
            parts, result = self.script.pop(0), []
            for i, (address, what) in enumerate(parts):
                if i:                                       # repeated START
                    yield self.after(self.hold); self.sda = 0
                    yield self.after(self.low - self.hold); self.scl = 0
                    yield "high"
                    yield self.after(self.setup)
                self.sda = 1
                yield self.after(self.high); self.scl = 1
                read = isinstance(what, int)
                good = yield from self.put(address << 1 | read)
                result.append(good)
                if not good: break
                if read:
                    got = []
                    for k in range(what):
                        yield self.after(self.pause()); v = 0
                        for _ in range(8): v = v << 1 | (yield from self.clock(0))
                        yield from self.clock(k + 1 < what); got.append(v)
                    result.append(bytes(got))
                else:
                    for b in what:
                        yield self.after(self.pause())
                        if not (yield from self.put(b)): result.append("refused"); break
            yield self.after(self.hold); self.sda = 1
            yield self.after(self.low - self.hold); self.scl = 0
            yield "high"
            yield self.after(self.setup); self.sda = 0; self.done.append(result)
            yield self.after(self.free)

    def put(self, byte):
        for i in range(7, -1, -1): yield from self.clock(not byte >> i & 1)
        return not (yield from self.clock(0))
