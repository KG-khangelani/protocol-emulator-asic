"""UART streams: transmitter, receiver, and both directions in one program.

Pins: 1 TXD (out), 2 RXD (in). One program sends or one receives, so full duplex
takes both channels. `both` puts the two into one program and leaves the
characters to the host.

Transmitter queue: one byte is one character. A byte with the end mark sends a
break of 13 low bits instead. Characters follow each other without a gap.

Receiver queue: a byte without the mark is a good character. A marked byte is an
error code: 1 parity, 2 framing, 3 break, 4 characters were lost because the
queue was full. After 1, 2 and 3 the next byte is the damaged character, unless
code 4 follows at once: then the damaged character was lost too.

Independent: `Sender` and `hear` below know only the frame format of a UART.
They have their own clock and share no code with the programs.
"""
from experiments.two_channel.streams import CLOCK, QUIET, Stream

TXD, RXD = 1, 2
PARITY, FRAMING, BREAK, LOST = 1, 2, 3, 4


def bit_clocks(baud, levels=1):
    """Clocks per bit, or per level. Raises ValueError for a rate that 60 MHz cannot make within 2 %, such as 8 Mbaud."""
    n = max(1, round(CLOCK / baud / levels))
    if abs(CLOCK / baud / levels / n - 1) > .02:
        raise ValueError(f"{baud} baud: the nearest rate is {CLOCK / n / levels:.0f}")
    return n


def transmit(bit, parity=None, stops=1, breaks=True):
    """parity: None, 0 for even, 1 for odd. bit: clocks per bit, 3 to 65000 (one more for each option)."""
    a = Stream(); m = 1 << TXD
    a.set(m, m, m)

    def fetch(empty):
        if parity is not None: a.mark(parity=True)
        a.take(0, empty)
        if breaks: a.event("took_last", 0, 0, "break")
    a.label("idle"); fetch("idle")
    a.label("start"); a.set(m, 0, m); a.w(bit - 2)
    a.loop(8 if parity is None else 7, "stop" if parity is None else "eighth")
    a.drive(TXD, RXD, "lsb"); a.sample(TXD, RXD, "lsb", bit - 1)
    if parity is not None:
        a.label("eighth"); a.drive(TXD, RXD, "lsb"); a.sample(TXD, RXD, "lsb", bit - 2)
        a.event("parity", parity, 0, "one")
        a.set(m, 0, m); a.w(bit - 2); a.goto("stop")
        a.label("one"); a.set(m, m, m); a.w(bit - 1)
    a.label("stop"); a.set(m, m, m)
    a.w(stops * bit - 3 - (parity is not None) - breaks)
    fetch("idle"); a.goto("start")
    if breaks: a.label("break"); a.set(m, 0, m); a.w(13 * bit - 2); a.goto("stop")
    return a.build(), QUIET, {}


def receive(bit, parity=None):
    """Samples every bit once, in its middle. bit: 4 to 65000. The sender's clock may be 1.5 % off at 4 and 5
    clocks per bit, 2.5 % at 6 to 8, 3.5 % from 20 on."""
    a = Stream()
    middle = (3 * bit - 1) // 2          # of the first data bit, seen from the clock that found the start edge
    lead = middle - bit - 1
    a.until(RXD, 1); a.goto("idle")      # the loader leaves the pins low
    a.label("stop"); a.test(RXD, 1, "framing"); a.give("lost")
    a.label("idle"); a.until(RXD, 0)     # early enough for a sender that is a little faster
    if lead: a.w(lead - 1); a.test(RXD, 0, "idle")        # a short pulse is not a start bit
    a.loop(8, "checks")
    a.drive(TXD, RXD, "lsb", od=True, reg=1); a.sample(TXD, RXD, "lsb", bit - 1)    # TXD stays released
    a.label("checks")
    if parity is not None:
        a.mark(parity=True); a.copy(0); a.w(bit - 4)
        a.event("parity", parity, 0, "one")
        a.test(RXD, 0, "odd_one_out"); a.w(bit - 2); a.goto("stop")
        a.label("one"); a.test(RXD, 1, "odd_one_out")
    a.w(bit - 2); a.goto("stop")

    def report(code):
        a.give("lost", "value", code, last=True); a.give("lost")
    if parity is not None:
        a.label("odd_one_out"); a.w(bit - 1); a.test(RXD, 1, "framing")
        report(PARITY); a.goto("idle")
    a.label("framing"); a.copy(0); a.match(3, 0, "not_break")
    report(BREAK); a.goto("high")
    a.label("not_break"); report(FRAMING)
    a.label("high"); a.until(RXD, 1); a.goto("idle")
    # The queue is full. Stay in step with the characters and say so as soon as there is room.
    a.label("lost"); a.until(RXD, 1)
    a.give("skip", "value", LOST, last=True); a.goto("idle")
    a.label("skip"); a.until(RXD, 0); a.w(bit * 9 + bit // 2 - 1); a.goto("lost")
    return a.build(), QUIET, dict(tx1=0xFF)


def characters(items):
    """What the receiver's queue means: a value, or (code, value). LOST has no value, and an
    error just before it may have none."""
    out, code = [], None
    for b, last in items:
        if last:
            if code is not None: out.append((code, None)); code = None
            if b == LOST: out.append((LOST, None))
            else: code = b
        elif code is not None: out.append((code, b)); code = None
        else: out.append(b)
    return out


# ----------------------------------------------- both directions in one program
# The engine has one shift register, and a jump clears it. So one program cannot follow
# two characters that start at different times. It can move raw levels both ways in step.
OVER = 4       # levels per bit


def both(baud):
    """Send and record four levels per bit. Each queue byte is eight levels, first one low."""
    p = bit_clocks(baud, OVER)
    a = Stream(); m = 1 << TXD
    a.set(m, m, m)

    def eight(reg, name):
        a.loop(7, name); a.drive(TXD, RXD, "lsb", reg=reg); a.sample(TXD, RXD, "lsb", p - 1)
        a.label(name); a.drive(TXD, RXD, "lsb", reg=reg); a.sample(TXD, RXD, "lsb", p - 5)
        a.give("full" + name)
        a.label("full" + name)               # a full queue loses eight levels, the timing stays
        a.take(0, "none" + name); a.goto("data")
        a.label("none" + name); a.goto("idle")
    a.label("idle"); eight(1, "b")            # TX1 holds the idle level
    a.label("data"); eight(0, "a")
    return a.build(), QUIET, dict(tx1=0xFF)


def levels(data, parity=None):
    """The queue bytes for `both` that send these characters."""
    bits = [b for c in data for b in char(c, parity) for _ in range(OVER)]
    bits += [1] * (-len(bits) % 8)
    return bytes(sum(b << k for k, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits), 8))


def from_levels(raw):
    return bytes(b >> k & 1 for b in raw for k in range(8))


# ------------------------------------------------------------ independent peers
def char(value, parity=None, stops=1):
    """Line levels of one character, one per bit."""
    data = [value >> i & 1 for i in range(8)]
    return [0] + data + ([] if parity is None else [(sum(data) + parity) % 2]) + [1] * stops


class Sender:
    """Drives RXD with its own bit time. Edges fall anywhere between two chip clocks."""
    def __init__(self, bit, phase=0.0, rng=None, jitter=0.0):
        self.bit, self.free, self.rng, self.jitter = bit, phase, rng, jitter
        self.edges, self.at, self.level = [], 0, 1

    def add(self, bits, start=None):
        """Queue line levels, one per bit. Gapless after the last one unless `start` is later."""
        t = max(self.free, start or 0)
        for k, b in enumerate(bits):
            wobble = self.rng.uniform(-self.jitter, self.jitter) if self.jitter else 0
            self.edges.append((t + k * self.bit + wobble, b))
        self.free = t + len(bits) * self.bit

    def __call__(self, t, drive):
        while self.at < len(self.edges) and self.edges[self.at][0] <= t:
            self.level = self.edges[self.at][1]; self.at += 1
        value, oe = drive
        out = value & oe | 0xFF & ~oe
        return out & ~(1 << RXD) | self.level << RXD


def hear(line, bit, parity=None, start=0):
    """Characters on a recorded pin: (first clock, value), or (first clock, error text).
    Checks the start bit, eight data bits, parity and stop in the middle of each bit."""
    out, i, n = [], start, len(line)
    while i < n and not line[i]: i += 1
    while True:
        i = line.find(0, i)
        if i < 0: return out
        size = 10 + (parity is not None)
        if i + size * bit >= n: return out
        got = [line[int(i + (k + .5) * bit)] for k in range(size)]
        data = got[1:9]; value = sum(b << k for k, b in enumerate(data))
        good = got[0] == 0 and got[-1] == 1
        if not any(got):
            end = line.find(1, i); out.append((i, f"break {(end - i) / bit:.1f}")); i = end; continue
        if good and parity is not None: good = (sum(data) + got[9] + parity) % 2 == 0
        out.append((i, value if good else "bad"))
        i = line.find(1, int(i + (size - .5) * bit))
        if i < 0: return out
