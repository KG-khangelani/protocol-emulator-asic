"""Ordinary serial programs that stream through the 64-byte queues without a reload.

This file has what they share: a few assembler helpers, the host that feeds any
number of channels, a pin recorder, and the WS2812 program with its checker.
The other programs are in streams_uart.py, streams_spi.py and streams_i2c.py.

Every program uses the first four pins of its channel in the order of the usual
Pmod plugs, keeps the frame unit quiet, and can run on either channel.

WS2812 (pin 0): queue the colour bytes in line order, green, red, blue, and mark
the last one. The line pauses low while the queue is empty. After the frame and
the latch time the host gets one marked byte: 0, or 1 if a pause was longer than
5 us, so that the first LEDs may have latched too early.
"""
from collections import deque

from experiments.two_channel.chip import Asm, Board, config

CLOCK = 60_000_000
QUIET = config(20, rx_off=1)           # no serial frames: the queues belong to the program


class Stream(Asm):
    """The assembler with exact waits and the v1 bit steps."""
    def w(self, n):
        """Use exactly n clocks. No word at all for 0."""
        assert n >= 0, f"{-n} clocks too few"
        while n:
            part = min(n, 65536); self.wait(part - 1); n -= part

    def drive(self, tx, rx, order="msb", mask=0, value=0, od=False, reg=0):
        self.v1(f"DRIVE tx={tx} rx={rx} order={order} mask={mask} value={value} "
                f"drive={'open_drain' if od else 'push_pull'} payload=TX{reg}")

    def sample(self, tx, rx, order="msb", clocks=1):
        """Uses `clocks` clocks and samples in the last one."""
        self.v1(f"SAMPLE tx={tx} rx={rx} order={order} delay={clocks - 1}")

    def step(self, tx, rx, order="msb", reg=0):
        """Sample one bit and drive the next one in the same clock."""
        self.v1(f"SHIFT_STEP tx={tx} rx={rx} order={order} payload=TX{reg}")

    def test(self, pin, level, to):
        """One clock. Jump if the pin is not at the level."""
        self.wait_pin(pin, level, 0, to)

    def until(self, pin, level, to=None, timeout=65535):
        """Wait for a level, for ever if there is no other way out."""
        if to is None:
            to = f"until{len(self.words)}"; self.label(to)
        self.wait_pin(pin, level, timeout, to)


# ---------------------------------------------------------------------- host
class Host:
    """The controller beside the chip. It serves any number of channels in turn.

    `send` queues bytes, `got[port]` is a list of (byte, end mark). `service[port]` may hold a
    function that looks at new bytes; it returns True if it did something."""
    def __init__(self, *ports, burst=16):
        self.ports, self.burst, self.reading = ports, burst, True
        self.todo = {p: deque() for p in ports}
        self.got = {p: [] for p in ports}
        self.service = {}

    def send(self, port, data, last=True):
        """last: mark the final byte."""
        data = bytes(data)
        self.todo[port].extend((b, last and i + 1 == len(data)) for i, b in enumerate(data))

    def serve(self, port):
        moved = False
        if self.reading:
            for _ in range(min(self.burst, port.rx_count())):
                self.got[port].append(port.pop()); moved = True
        todo = self.todo[port]
        if todo:
            for _ in range(min(self.burst, 63 - port.tx_count(), len(todo))):
                b, last = todo.popleft(); port.push(b, last=last); moved = True
        if port in self.service and self.service[port](): moved = True
        return moved

    def run(self, clocks=None, until=None, limit=20_000_000):
        """Serve all channels for some clocks, or until a condition holds."""
        first = self.ports[0]
        end = first.t + (limit if clocks is None else clocks)
        while first.t < end:
            if until and until(): return True
            if not any([self.serve(p) for p in self.ports]):
                for _ in range(16): first.tick()
        assert until is None, "it never happened"

    def data(self, port): return bytes(b for b, last in self.got[port] if not last)
    def marks(self, port): return [b for b, last in self.got[port] if last]

    def frames(self, port):
        """Bytes up to and including each marked one."""
        out, part = [], []
        for b, last in self.got[port]:
            part.append(b)
            if last: out.append(bytes(part)); part = []
        return out

    def drained(self, port): return not self.todo[port] and not port.tx_count()


class Wire:
    """Around a line model: keep the level of the channel's four pins at every clock.
    The other four belong to the second channel. They must read 0, because the board joins both lines with OR."""
    def __init__(self, model=None):
        self.model, self.log = model, bytearray()

    def __call__(self, t, drive):
        value, oe = drive
        pins = (self.model(t, drive) if self.model else value & oe | ~oe) & 15
        self.log.append(pins)
        return pins

    def pin(self, n): return bytes(v >> n & 1 for v in self.log)

    def edges(self, n):
        """(clock, new level) of every change on one pin."""
        p = self.pin(n)
        return [(i, p[i]) for i in range(1, len(p)) if p[i] != p[i - 1]]


def board(programs, lines):
    """Load up to two programs, each a tuple (words, configuration, options of load), and start both."""
    b = Board(*lines)
    for n, p in enumerate(programs):
        if p: b.load(n, p[0], p[1], **p[2])
    b.start(0 if programs[0] else 1)
    return b


# -------------------------------------------------------------------- WS2812
# These times are inside the limits of both the WS2812B and the later WS2812B-V5 data sheet.
ZERO, ONE, CELL, LATCH, SLOW = 21, 45, 80, 18000, 300


def ws2812():
    """One word stream for any number of LEDs."""
    a = Stream(); pin = 1
    a.set(pin, 0, pin)
    a.label("idle"); a.take(0, "idle")
    a.label("byte"); a.loop(7, "eighth")
    a.set(pin, 1, pin); a.w(ZERO - 1)
    a.drive(0, 1); a.w(ONE - ZERO - 1)             # the data bit decides when the pulse ends
    a.set(pin, 0, pin); a.sample(0, 1, clocks=CELL - ONE - 1)
    a.label("eighth"); a.set(pin, 1, pin); a.w(ZERO - 1)
    a.drive(0, 1); a.w(ONE - ZERO - 1)
    a.set(pin, 0, pin); a.sample(0, 1, clocks=CELL - ONE - 5)
    a.event("took_last", 0, 0, "end")
    a.label("more"); a.take(0, "wait"); a.goto("byte")
    a.label("wait"); a.event("tx_any", 1, SLOW, "slow"); a.goto("more")
    a.label("slow"); a.mark([4]); a.goto("more")
    a.label("end"); a.w(LATCH)
    a.event("f4", 0, 0, "early")
    a.label("good"); a.give("good", "value", 0, last=True); a.goto("idle")
    a.label("early"); a.give("early", "value", 1, last=True); a.mark(lower=[4]); a.goto("idle")
    return a.build(), QUIET, {}


def ws2812_decode(levels, ns=1e9 / CLOCK):
    """Frames of bytes from a recorded pin, by the limits of both data sheets. Raises on a bad pulse."""
    levels = levels[levels.index(0):]              # before the program starts, the pin floats
    edges = [i for i in range(1, len(levels)) if levels[i] != levels[i - 1]]
    assert not levels[0] and len(edges) % 2 == 0
    frames, bits, longest = [], [], 0
    for k in range(0, len(edges), 2):
        high = (edges[k + 1] - edges[k]) * ns
        low = ((edges[k + 2] if k + 2 < len(edges) else len(levels)) - edges[k + 1]) * ns
        if 250 <= high <= 380: bits.append(0); need = 700
        elif 650 <= high <= 950: bits.append(1); need = 580
        else: raise ValueError(f"pulse of {high:.0f} ns")
        assert low >= need, f"low for {low:.0f} ns"
        if low > 280_000:
            assert len(bits) % 24 == 0
            frames.append(bytes(int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))); bits = []
        else: longest = max(longest, low)
    assert not bits, "no latch at the end"
    return frames, longest
