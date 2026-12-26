"""SWD host: chip firmware, the controller's side of the queue, and an independent target.

Pins of a channel: 0 SWCLK, 1 SWDIO (needs a pull-up), 3 nRESET (open drain). Pin 2 is
left as an input for SWO. The chip owns the line reset, the switch from JTAG, the request
with its parity, turnaround, the ACK check, retries after WAIT, data in both directions
with parity, and idle cycles. The controller only queues commands and reads records.

Commands wait in the queue one after another. The last byte of each carries the "last"
mark, and the chip starts a command only when all of it has arrived, so a slow controller
never stops the clock inside a transfer. A command has at most 64 bytes.

| First byte | Then | Action |
|---|---|---|
| 1 + 2*APnDP + 4*RnW + 8*A2 + 16*A3 | 4 bytes for a write, low byte first | One transfer |
| 0x00 RESUME | | Leave the stopped state |
| 0x02 RAW | Any bytes | Send them on SWDIO, low bit first |
| 0x04 CONNECT | | Line reset, 0xE79E, line reset, 8 idle cycles |
| 0x06 LINE_RESET | | Line reset, 8 idle cycles |
| 0x08, 0x0A | | Pull nRESET low, let it go |

Every command returns one record. Its last byte is a status with the "last" mark. A read
that was answered with OK has its 4 data bytes before the status.

| Status | Meaning |
|---|---|
| 1, 2, 4 | OK. Still WAIT after all tries. FAULT. As on the wire |
| 7 | No valid answer. The clock went on for a data phase; now send a line reset |
| 8 | The read data had bad parity |
| 0 | Not done, because an earlier command failed, or unknown |

After any status but OK the chip is stopped: it answers 0 to every command until RESUME.
So a batch that depends on a failed transfer does no harm. With no command waiting, the
chip adds 8 idle cycles and rests with the clock high. While the receive queue is half full
it starts no command and gives idle cycles. CTRL/STAT.ORUNDETECT must stay 0.
TX1 must be 0; it is the source of the low clock level while the chip reads.

From SWCLK rising at the chip's pin, the answer has a whole period to get back to it, for
example 100 ns at 10 MHz. With high=2 it has one clock less: 50 ns at 15 MHz.

`DebugPort` and `Target` below are written from the ARM Debug Interface v5 rules and
share no code with the firmware.
"""
from collections import deque

from experiments.two_channel.chip import Asm, Board, config

CLK, DIO, RST = 1, 2, 8
RESUME, RAW, CONNECT, LINE_RESET, RESET_LOW, RESET_FREE = 0, 2, 4, 6, 8, 10
SKIPPED, OK, WAIT, FAULT, NO_ACK, BAD_PARITY = 0, 1, 2, 4, 7, 8
CFG = config(30, rx_off=1)


def firmware(low=3, high=3, tries=16, pause=0):
    """low, high: clocks per SWCLK phase, at least 2. tries: 1, 2, 4, 8 or 16 requests while
    the target says WAIT, with `pause` clocks between them.

    f0 to f3 count tries. f4: stopped. TX0 keeps the request until the target accepts it.
    """
    assert low >= 2 and high >= 2 and tries in (1, 2, 4, 8, 16)
    a, names = Asm(), iter(range(1000))
    both = CLK | DIO

    def rise(): a.wait(low - 2); a.set(CLK, CLK, CLK)

    def cycle(level):
        """One clock. level None leaves the line to the target."""
        a.set(both, DIO if level else 0, CLK if level is None else both); rise(); a.wait(high - 2)

    def run(level, n):
        end = f"run{next(names)}"
        a.loop(n, end); cycle(level); a.label(end)

    def probe(level, other):
        """One clock, and look at the pin as it was at the rising edge."""
        a.set(both, 0, CLK); rise(); look(level, other)

    def look(level, other):
        if high > 2: a.wait(0)
        a.wait_pin(1, level, 0, other)
        settle()

    def settle():
        """The rest of the high phase after a look. Both ways out of a look need it."""
        if high > 3: a.wait(high - 4)

    def parity(odd):
        """One clock with the parity of the last bytes. odd: they hold one more 1 than the data."""
        one, go = f"one{next(names)}", f"go{next(names)}"
        a.event("parity", int(odd), 0, one)
        a.set(both, 0, both); a.goto(go)
        a.label(one); a.set(both, DIO, both)
        a.label(go); rise(); a.wait(high - 2)

    def shift(n, tx, rx, payload):
        """n bits, low first. Data comes from SWDIO as it was at, or just before, the rising edge."""
        end = f"bits{next(names)}"
        pins = f"tx={tx} rx={rx} order=lsb"
        a.loop(n, end)
        a.v1(f"DRIVE {pins} mask={0 if tx == 0 else CLK} value=0 payload={payload}")
        rise(); a.v1(f"SAMPLE {pins} delay={min(high - 2, 1)}"); settle()
        a.label(end)

    def send(n=8): shift(n, 1, 2, "TX0")
    def receive(): shift(8, 0, 1, "TX1")       # the clock itself is shifted: always low

    a.label("next"); a.event("tx_ready", 1, 0, "idle")
    a.label("go"); a.event("rx_half", 0, 0, "idle")        # room for every answer
    a.mark(parity=True); a.take(0, "next"); a.frame(lower=[0, 1, 2, 3])
    a.match(3, RESUME, "work"); a.mark(lower=[4]); a.goto("ok")
    a.label("work"); a.event("f4", 0, 0, "skip")
    a.match(3, 1, "other", 1)

    a.label("request"); send(5); parity(odd=True); cycle(0); cycle(1); cycle(None)
    probe(1, "not_ok"); probe(0, "nothing"); probe(0, "nothing")
    a.mark(parity=True); a.match(3, 4, "write", 4)
    a.frame(lower=[0, 1])                      # now they count four bytes
    a.label("byte"); receive(); a.give("lost")
    for k in (0, 1): a.frame(flip=[k]); a.event(f"f{k}", 0, 0, "byte")
    a.event("parity", 1, 0, "even")
    probe(1, "bad"); a.goto("read")
    a.label("even"); probe(0, "bad")
    a.label("read"); cycle(None)
    a.label("ok"); a.give("ok", "value", OK, last=True); a.goto("next")

    a.label("write"); cycle(None)
    for _ in range(4): a.take(0, "lost"); send()
    parity(odd=False); a.goto("ok")

    a.label("not_ok"); settle(); probe(1, "not_wait"); probe(0, "nothing"); cycle(None)
    k = 0
    while 2 << k <= tries:
        a.frame(flip=[k]); a.event(f"f{k}", 0, 0, "again"); k += 1
    a.give("stop", "value", WAIT, last=True); a.goto("stop")
    if k:
        a.label("again")
        if pause: a.wait(pause - 1)
        a.goto("request")
    a.label("not_wait"); settle(); probe(1, "nothing")
    a.give("stop", "value", FAULT, last=True); a.goto("turn")
    a.label("bad"); settle(); a.give("stop", "value", BAD_PARITY, last=True)
    a.label("turn"); cycle(None); a.goto("stop")
    # Nobody answered, or in a way that cannot be trusted. Stay off the line for a data phase.
    a.label("nothing"); settle(); run(None, 35)
    a.label("lost"); a.give("stop", "value", NO_ACK, last=True); a.goto("stop")
    a.label("skip"); a.give("stop", "value", SKIPPED, last=True)
    a.label("stop"); a.mark(raise_=[4])
    a.label("drain"); a.event("took_last", 0, 0, "next"); a.take(0, "next"); a.goto("drain")

    a.label("other"); a.match(3, RAW, "x1")
    a.label("raw"); a.event("took_last", 0, 0, "ok"); a.take(0, "lost"); send(); a.goto("raw")
    a.label("x1"); a.match(3, CONNECT, "x2")
    run(1, 56)
    for level, n in ((0, 1), (1, 4), (0, 2), (1, 4), (0, 2)): run(level, n) if n > 1 else cycle(level)
    a.label("ones"); run(1, 3 + 56); run(0, 8); a.goto("ok")     # the switch code ends in three ones
    a.label("x2"); a.match(3, LINE_RESET, "x3"); a.goto("ones")
    a.label("x3"); a.match(3, RESET_LOW, "x4"); a.set(RST, 0, RST); a.goto("ok")
    a.label("x4"); a.match(3, RESET_FREE, "skip"); a.set(RST, 0, 0); a.goto("ok")

    a.label("idle"); run(0, 8)
    a.label("rest"); a.event("tx_ready", 1, 4095, "rest"); a.goto("go")
    return a.build()


# ------------------------------------------------------------- controller side
class Link:
    """Commands and records of one channel. Links in one group are served in turn."""
    longest = 64                 # the program waits for a whole command, so it must fit in the queue

    def __init__(self, port):
        self.port, self.todo, self.part = port, deque(), []
        self.records, self.open, self.group = [], 0, [self]
        self.late = 0            # open commands of a call that gave up: nobody wants their records

    def send(self, command):
        if not 1 <= len(command) <= self.longest: raise ValueError(f"a command has 1 to {self.longest} bytes")
        self.todo += [(b, i + 1 == len(command)) for i, b in enumerate(command)]
        self.open += 1

    def step(self):
        """At most one byte each way. True if anything moved."""
        p, moved = self.port, False
        if self.open and p.rx_count():
            b, last = p.pop(); self.part.append(b); moved = True
            if last:
                if self.late: self.late -= 1
                else: self.records.append(bytes(self.part))
                self.part = []; self.open -= 1
        if self.todo and p.tx_count() < 63 + self.todo[0][1]:      # the queue keeps its last place for an end
            p.push(*self.todo.popleft()); moved = True
        return moved

    def give_up(self): self.late, self.records = self.open, []

    def finish(self, limit=3_000_000):
        """Serve the whole group until every command has its record. Returns this link's new records.
        Gives up when nothing has moved for `limit` clocks."""
        end = self.port.t + limit
        while any(k.open for k in self.group):
            if self.port.t > end:
                for k in self.group: k.give_up()
                raise TimeoutError(f"{self.open} commands without a record")
            if any([k.step() for k in self.group]): end = self.port.t + limit
            else:
                for _ in range(4): self.port.tick()
        out, self.records = self.records, []
        return out


def request(ap, read, address): return 1 | ap << 1 | read << 2 | (address >> 2 & 3) << 3


class SwdError(Exception):
    def __init__(self, status): super().__init__(f"SWD status {status}"); self.status = status


DP, AP = 0, 1
IDR, ABORT, CTRL, SELECT, RDBUFF = 0, 0, 4, 8, 12           # DP registers
CSW, TAR, DRW = 0, 4, 12                                    # MEM-AP registers


class Probe(Link):
    """What a debugger needs, made of queued transfers."""
    def read(self, ap, address): self.send([request(ap, 1, address)])

    def write(self, ap, address, value): self.send([request(ap, 0, address)] + list(value.to_bytes(4, "little")))

    def results(self):
        """Values of all finished reads. The first bad status becomes an exception."""
        records = self.finish()
        for r in records:
            if r[-1] != OK: raise SwdError(r[-1])
        return [int.from_bytes(r[:4], "little") for r in records if len(r) == 5]

    def connect(self, code=CONNECT):
        self.send([RESUME]); self.send([code]); self.read(DP, IDR)
        return self.results()[0]

    def recover(self):
        """Leave the stopped state and clear the target's sticky errors. Returns CTRL/STAT from before."""
        self.send([RESUME]); self.read(DP, CTRL); self.write(DP, ABORT, 0x1E)
        return self.results()[0]

    def power_up(self, limit=6_000_000):
        """The standard sets no time for the target's answer. Give up after `limit` clocks, 100 ms."""
        self.write(DP, SELECT, 0); self.write(DP, CTRL, 0x50000000)
        end = self.port.t + limit
        while self.port.t < end:
            self.read(DP, CTRL)
            if self.results()[0] >> 28 == 0xF: return
        raise TimeoutError("the target does not confirm its power-up")

    def setup(self, address):
        self.write(AP, CSW, 0x23000012); self.write(AP, TAR, address)      # words, address goes up

    def store(self, address, words):
        for i, w in enumerate(words):
            if not i or not (address + 4 * i) & 0x3FF: self.setup(address + 4 * i)
            self.write(AP, DRW, w)
        self.read(DP, RDBUFF)              # waits for the last write
        self.results()

    def fetch(self, address, n):
        """Reads are posted: each one returns the word before it."""
        out = []
        while n:
            k = min(n, (0x400 - (address & 0x3FF)) // 4)
            self.setup(address)
            for _ in range(k): self.read(AP, DRW)
            self.read(DP, RDBUFF)
            out += self.results()[1:]
            address += 4 * k; n -= k
        return out


def bench(*jobs):
    """A board with a job on each channel: (line, firmware words, Link class), or None.
    Returns the links, which are served together."""
    board = Board(*[job and job[0] for job in jobs])
    links = []
    for n, job in enumerate(jobs):
        if job:
            board.load(n, job[1], CFG)
            links.append(job[2](board.port(n)))
    board.start(links[0].port.n)
    for k in links: k.group = links
    return links


# --------------------------------------------------- independent target (ADIv5)
class DebugPort:
    """A debug port with one MEM-AP and a small memory, without wires. `ack` decides about an access,
    then `read` or `write` does it. latency, power_delay: clocks."""
    def __init__(self, idcode=0x2BA01477, base=0x20000000, size=0x1000, latency=0, power_delay=0):
        self.idcode, self.base, self.memory = idcode, base, [0] * (size // 4)
        self.latency, self.busy, self.now = latency, 0, 0
        self.ctrl, self.select, self.sticky, self.result = 0, 0, 0, 0
        self.csw, self.tar = 0, 0
        self.power_delay, self.power_at = power_delay, 0
        self.answers = deque()          # injected acks for coming accesses; None means a normal one
        self.done = []                  # every access that was carried out

    STICKYERR, WDATAERR = 0x20, 0x80

    def ack(self, ap, read, address):
        """These three never get WAIT or FAULT: IDCODE, CTRL/STAT, and a write to ABORT."""
        if not ap and (address == 0 or read and address == 4): return OK
        forced = self.answers.popleft() if self.answers else None
        if forced: return forced
        if self.now < self.busy: return WAIT
        if self.sticky: return FAULT
        if ap and self.powered() != 0xF: self.sticky |= self.STICKYERR; return FAULT
        return OK

    def read(self, ap, address):
        value = self.dp_read(address) if not ap else self.result
        if ap: self.result = self.ap_read(address)              # posted
        self.done.append(("r", ap, address, value))
        return value

    def write(self, ap, address, value):
        self.done.append(("w", ap, address, value))
        if ap: return self.ap_write(address, value)
        if address == 0:
            for bit, flag in ((2, 0x20), (3, 0x80), (1, 0x10), (4, 0x02)):
                if value >> bit & 1: self.sticky &= ~flag
            if value & 1: self.busy = self.now
        elif address == 4: self.ctrl = value & 0x50000F01; self.power_at = self.now + self.power_delay
        elif address == 8: self.select = value

    def powered(self):
        """The two requests, and an acknowledge above each."""
        asked = self.ctrl >> 28
        return asked | asked << 1 if self.now >= self.power_at else asked

    def dp_read(self, address):
        if address == 0: return self.idcode
        if address == 4: return self.powered() << 28 | self.ctrl & 0xF01 | self.sticky
        return self.result

    def register(self, address): return self.select & 0xF0 | address

    def data(self, value=None):
        self.busy = self.now + self.latency
        at = (self.tar - self.base) // 4
        if self.tar % 4 or self.select >> 24 or not 0 <= at < len(self.memory):
            self.sticky |= self.STICKYERR; return 0
        if self.csw >> 4 & 3 == 1: self.tar = self.tar & ~0x3FF | self.tar + 4 & 0x3FF
        if value is not None: self.memory[at] = value
        return self.memory[at]

    def ap_read(self, address):
        r = self.register(address)
        if r == 0x0C: return self.data()
        return {0x00: self.csw | 0x40, 0x04: self.tar, 0xF8: 0xE00FF003, 0xFC: 0x24770011}.get(r, 0)

    def ap_write(self, address, value):
        r = self.register(address)
        if r == 0x00: self.csw = value
        elif r == 0x04: self.tar = value
        elif r == 0x0C: self.data(value)


class Target:
    """The two wires of an SWD target that wakes up in JTAG mode. Samples and drives at rising edges.

    delay: whole clocks from a clock edge at the chip's pin until the new level is back there.
    `faults` lists everything the host did against the rules. `wire` has the level and whether
    the host drove it, for every rising edge. `starts` has the edge of every start bit.
    setup, hold, widths: the shortest times seen; widths is for a low and for a high clock.
    """
    SWITCH = [1] * 50 + [0xE79E >> i & 1 for i in range(16)]

    def __init__(self, port=None, delay=0, jtag=True):
        self.port, self.delay, self.jtag = port or DebugPort(), delay, jtag
        self.clk, self.level, self.nreset = 1, 1, 1
        self.out, self.pipe = None, [None] * delay
        self.history, self.ones, self.life = [], 0, None      # life: the protocol after a line reset
        self.faults, self.log, self.rises, self.wire, self.starts, self.resets = [], [], [], [], [], 0
        self.changed, self.setup, self.hold, self.turned, self.widths = 0, 999, 999, None, [999, 999]
        self.flips = set()                 # numbers of rising edges where a disturbance inverts SWDIO

    def __call__(self, t, drive):
        value, oe = drive
        clk = value & 1 if oe & 1 else self.clk
        host = value >> 1 & 1 if oe & 2 else None
        self.port.now = t
        if host is not None and host != self.level:
            self.changed = t
            if self.rises: self.hold = min(self.hold, t - self.rises[-1])
        if clk != self.clk:
            if self.turned is not None: self.widths[self.clk] = min(self.widths[self.clk], t - self.turned)
            self.turned = t
        if clk and not self.clk:
            if host is not None: self.setup = min(self.setup, t - self.changed)
            bit = self.level if host is None else host ^ (len(self.rises) in self.flips)
            self.rises.append(t); self.wire.append((bit, host is not None))
            self.rise(*self.wire[-1])
        self.pipe.append(self.out)
        mine = self.pipe.pop(0)
        if host is not None and mine is not None: self.faults.append((t, "both drive"))
        self.level = host if host is not None else (1 if mine is None else mine) ^ (len(self.rises) in self.flips)
        self.clk, self.nreset = clk, 0 if oe & RST and not value & RST else 1
        pins = clk | self.level << 1 | self.nreset << 3
        self.log.append(pins)
        return pins

    def rise(self, bit, driven):
        if self.jtag:
            self.history = (self.history + [bit])[-66:]
            self.jtag = self.history != self.SWITCH
            return
        # Fifty ones in a row are a line reset at any time, except while the target drives.
        self.ones = self.ones + 1 if bit and self.out is None else 0
        if self.ones == 50:
            self.resets += 1
            self.life = self.protocol(); next(self.life)
        elif self.life: self.out = self.life.send((bit, driven))

    def listen(self, n):
        """n bits that the host must drive, low first."""
        word = 0
        for i in range(n):
            bit, driven = yield None
            if not driven: self.faults.append((self.port.now, "host does not drive"))
            word |= bit << i
        return word

    def protocol(self):
        """`yield x` drives x from this rising edge on, and gives (bit, driven) at the next one."""
        zeros, fresh = 0, True
        while True:
            bit, driven = yield None
            if not bit: zeros += 1; continue
            if not driven or fresh and zeros < 2: zeros = 0; continue      # a free line, or still the reset
            self.starts.append(len(self.rises) - 1)
            f = yield from self.listen(7)
            ap, read, address = f & 1, f >> 1 & 1, (f >> 2 & 3) << 2
            good = (f & 0x1F).bit_count() % 2 == 0 and f >> 5 == 0b10      # parity, stop 0, park 1
            if not good or fresh and (ap, read, address) != (0, 1, 0):
                self.faults.append((self.port.now, "bad request", f))
                while True: yield None                   # only a line reset helps now
            fresh = False
            ack = self.port.ack(ap, read, address)
            if ack == NO_ACK: continue
            yield None                                   # turnaround
            for i in range(3): yield ack >> i & 1
            if ack == OK and read:
                word = self.port.read(ap, address)
                for i in range(32): yield word >> i & 1
                yield word.bit_count() & 1
            yield None                                   # turnaround
            if ack == OK and not read:
                word = yield from self.listen(32)
                parity = yield from self.listen(1)
                if parity == word.bit_count() & 1: self.port.write(ap, address, word)
                else: self.port.sticky |= DebugPort.WDATAERR
