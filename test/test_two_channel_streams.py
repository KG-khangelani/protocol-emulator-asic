"""UART, SPI, I2C and WS2812 streams on the two-channel chip. Needs Verilator.

A job is one program with an independent peer. `play` runs one or two jobs in one
chip, served by one host, and lets each job check what its peer saw.
"""
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel import streams, streams_i2c as i2c, streams_spi as spi, streams_uart as uart  # noqa: E402
from experiments.two_channel.streams import Host, Wire, board  # noqa: E402

BUILT = unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")


class Job:
    """Subclasses set program, line and settle, and write start, done and check."""
    settle = 200

    def got(self): return self.host.got[self.port]


def play(test, a=None, b=None, limit=3_000_000):
    """a runs on channel A, b on channel B."""
    jobs = [j for j in (a, b) if j]
    for j in jobs: j.wire = Wire(j.line)
    brd = board([j and j.program for j in (a, b)], [j and j.wire for j in (a, b)])
    host = Host(*[brd.port(n) for n, j in enumerate((a, b)) if j])
    host.run(64)
    for j, port in zip(jobs, host.ports): j.host, j.port = host, port
    for j in jobs: j.start()
    host.run(until=lambda: all(j.done() for j in jobs), limit=limit)
    host.run(max(j.settle for j in jobs))
    test.assertEqual(host.ports[0].look(14) & 0x24, 0, "a program stopped")
    for j in jobs: j.check(test)
    brd.close()
    return host


# --------------------------------------------------------------------- jobs
class UartOut(Job):
    def __init__(self, rng, bit=65, parity=None, n=150, skew=0.0, **kw):
        self.program, self.line = uart.transmit(bit, parity, **kw), None
        self.bit, self.parity, self.skew, self.data = bit, parity, skew, rng.randbytes(n)
        self.settle = 14 * bit + 50

    def start(self): self.host.send(self.port, self.data, last=False)
    def done(self): return self.host.drained(self.port)

    def check(self, test):
        got = uart.hear(self.wire.pin(uart.TXD), self.bit * (1 + self.skew), self.parity)
        test.assertEqual(bytes(v for _, v in got), self.data)
        spacing = {y[0] - x[0] for x, y in zip(got, got[1:])}
        test.assertEqual(spacing, {self.bit * (10 + (self.parity is not None))})      # no gap, ever


class UartIn(Job):
    def __init__(self, rng, bit=65, parity=None, n=150, skew=0.0, jitter=0.0):
        self.program = uart.receive(bit, parity)
        self.line = uart.Sender(bit * (1 + skew), rng.random(), rng, jitter)
        self.parity, self.data = parity, rng.randbytes(n)

    def start(self):
        for c in self.data: self.line.add(uart.char(c, self.parity), start=self.port.t + 50 + self.line.free % 1)

    def done(self): return self.port.t > self.line.free + 100
    def check(self, test): test.assertEqual(uart.characters(self.got()), list(self.data))


class UartBoth(Job):
    """One program, both directions, unrelated phases."""
    def __init__(self, rng, baud=230400, n=60, skew=0.01):
        self.program, self.bit = uart.both(baud), streams.CLOCK / baud
        self.line = uart.Sender(self.bit * (1 + skew), rng.random(), rng)
        self.out, self.back, self.wait = rng.randbytes(n), rng.randbytes(n), rng.uniform(1, 12) * self.bit
        self.settle = int(15 * self.bit)

    def start(self):
        self.host.send(self.port, uart.levels(self.out), last=False)
        for c in self.back: self.line.add(uart.char(c), start=self.port.t + self.wait)

    def done(self): return self.host.drained(self.port) and self.port.t > self.line.free

    def check(self, test):
        test.assertEqual(bytes(v for _, v in uart.hear(self.wire.pin(uart.TXD), self.bit)), self.out)
        raw = uart.from_levels(self.host.data(self.port))
        test.assertEqual(bytes(v for _, v in uart.hear(raw, uart.OVER)), self.back)


class SpiOut(Job):
    """The chip is the controller. delay: how late the other side answers, in clocks."""
    def __init__(self, rng, mode=0, period=4, fast=False, delay=0.0, sizes=(1, 2, 100, 5), **kw):
        make = spi.controller_early if fast else spi.controller
        self.program, self.fast, self.read = make(mode, period, **kw), fast, kw.get("read", True)
        self.line = spi.Target(mode, iter(lambda: rng.randrange(256), None), delay)
        self.frames = [rng.randbytes(n) for n in sizes]; self.period = period

    def start(self):
        for f in self.frames: self.host.send(self.port, spi.early(f) if self.fast else f)

    def done(self): return len(self.host.marks(self.port)) == len(self.frames)

    def check(self, test):
        test.assertEqual((self.line.frames, self.line.faults), (self.frames, []))
        test.assertEqual(self.host.frames(self.port), self.line.sent if self.read else [b"\0"] * len(self.frames))

    def clocks_per_byte(self):
        """From the longest frame, seen on the pins, and the longest pause of the clock.
        Without the first and the last byte, which differ by one clock."""
        s = max(self.line.samples, key=len)[9:-8]
        return (s[-8] - s[0]) / (len(s) // 8 - 1), max(y - x for x, y in zip(s, s[1:])) - self.period


class SpiIn(Job):
    """The chip is the target. A reply may be missing, short or long."""
    def __init__(self, rng, mode=0, period=6.0, gap=lambda k: 0, sizes=(5, 1, 40, 3, 2, 8), duty=0.5, **kw):
        self.program = spi.target(mode, **kw)
        self.line = spi.Controller(mode, period, rng.random(), duty)
        self.data = [rng.randbytes(n) for n in sizes]; self.gap = gap
        self.replies = [rng.randbytes(max(1, n + (i % 3 - 1) * (i > 2))) for i, n in enumerate(sizes)]

    def start(self):
        for r in self.replies: self.host.send(self.port, spi.early(r))
        for d in self.data: self.line.add(d, self.gap, idle=2000)

    def done(self): return self.line.done and len(self.host.marks(self.port)) == len(self.data)

    def check(self, test):
        want = [(r + b"\xff" * len(d))[:len(d)] for r, d in zip(self.replies, self.data)]
        test.assertEqual((self.line.bytes(), self.line.faults), (want, []))
        test.assertEqual(self.host.frames(self.port), [d + bytes([spi.GOOD]) for d in self.data])


class I2cOut(Job):
    def __init__(self, rng, rate=400_000, rise=5, n=80, stretch=lambda: 0):
        self.program, self.rate = i2c.controller(rate), rate
        self.device = i2c.Device(0x50, iter(lambda: rng.randrange(256), None), stretch=stretch)
        self.line = i2c.Bus(self.device, rise=rise); self.data = rng.randbytes(n)

    def start(self):
        for parts in ([(0x50, self.data)], [(0x50, b"\x12\x34"), (0x50, 6)], [(0x51, b"no")], [(0x50, 1)]):
            for f in i2c.transaction(*parts): self.host.send(self.port, f)

    def done(self): return len(self.host.marks(self.port)) == 4

    def check(self, test):
        a, w, r = "address", 0xA0, 0xA1
        sent = [x for x in self.device.log if isinstance(x, tuple) and x[0] == "sent"]
        test.assertEqual(self.device.log, ["S", (a, w, True), *self.data, "P", "S", (a, w, True), 0x12, 0x34,
                                           "S", (a, r, True), *sent[:6], "P", "S", (a, 0xA2, False), "P",
                                           "S", (a, r, True), sent[6], "P"])
        test.assertEqual(self.host.frames(self.port),
                         [b"\0", bytes(x[1] for x in sent[:6]) + b"\0", bytes([i2c.NO_ANSWER]), bytes([sent[6][1], 0])])
        t = self.line.timing
        test.assertEqual((t.broken(self.rate), t.odd, self.line.pushed), ({}, 0, 0))
        test.assertGreaterEqual(self.line.hold, 300 if self.rate <= 400_000 else 0)


class I2cIn(Job):
    """Random writes and reads of a small memory, and traffic for another address."""
    SPEED = {100_000: (283, 300, 300), 400_000: (100, 50, 50), 1_000_000: (35.3, 24.7, 24.7)}    # low, high, setup

    def __init__(self, rng, rate=400_000, rise=5, hold=0.0, pause=lambda: 0, n=10, speed=None):
        self.program, self.rate, self.rng, self.n = i2c.target(0x50, rate), rate, rng, n
        low, high, setup = speed or self.SPEED[rate]; self.checked = speed is None
        self.peer = i2c.Commander(low, high, setup, hold, low + rise + 5, rng.random(), pause)
        self.line = i2c.Bus(self.peer, rise=rise)

    def start(self):
        rng = self.rng; self.memory = i2c.Memory(self.host, self.port); self.settle = 1000
        self.cells, self.want = bytearray(range(256)), []
        for k in range(self.n):
            at, kind = rng.randrange(256), rng.random()
            if kind < .45:
                data = rng.randbytes(rng.randrange(9)); self.want.append([True])
                self.peer.script.append([(0x50, bytes([at]) + data)])
                for i, x in enumerate(data): self.cells[at + i & 255] = x
            elif kind < .9:
                n = rng.randrange(1, 9); self.peer.script.append([(0x50, bytes([at])), (0x50, n)])
                self.want.append([True, True, bytes(self.cells[at + i & 255] for i in range(n))])
            else: self.peer.script.append([(0x51, b"abc")]); self.want.append([False])

    def done(self): return len(self.peer.done) == self.n

    def check(self, test):
        test.assertEqual(self.peer.done, self.want)
        test.assertEqual(self.memory.cells, self.cells)
        test.assertEqual(self.line.pushed, 0)
        if self.checked: test.assertEqual(self.line.timing.broken(self.rate), {})
        # UM10204, notes to table 10: what every device must keep for the edges of others.
        hold, setup = {100_000: (300, 1250), 400_000: (300, 400), 1_000_000: (0, 170)}[self.rate]
        test.assertGreaterEqual(self.line.hold, hold); test.assertGreaterEqual(self.line.setup, setup)


class Leds(Job):
    def __init__(self, rng, leds=40):
        self.program, self.line = streams.ws2812(), None
        self.frames = [rng.randbytes(3 * leds), rng.randbytes(9)]

    def start(self):
        for f in self.frames: self.host.send(self.port, f)

    def done(self): return len(self.host.marks(self.port)) == 2

    def check(self, test):
        frames, longest = streams.ws2812_decode(self.wire.pin(0))
        test.assertEqual((frames, self.host.marks(self.port)), (self.frames, [0, 0]))
        test.assertLess(longest, 1000)                # no pause between bytes


# -------------------------------------------------------------------- tests
@BUILT
class Uart(unittest.TestCase):
    def test_transmit_has_no_gap(self):
        rng = random.Random(1)
        for bit in (521, 65, 20, 5):
            for parity in (None, 0, 1):
                for skew in (-.02, .02):
                    play(self, UartOut(rng, bit, parity, 40 if bit > 99 else 150, skew))

    def test_standard_rates(self):
        """The chip rounds the bit to whole clocks. The peer keeps the exact rate."""
        for baud in (1200, 9600, 38400, 57600, 230400, 460800, 921600, 1_500_000, 3_000_000, 12_000_000):
            bit = uart.bit_clocks(baud); error = streams.CLOCK / baud / bit - 1; n = 2 if baud < 9600 else 6
            for parity in (None, 0):
                rng = random.Random(baud)
                play(self, UartOut(rng, bit, parity, n, error), UartIn(rng, bit, parity, n, error))

    def test_a_rate_that_is_too_far_off(self):
        for baud in (8e6, 9e6, 11e6, 25e6, 50e6, 200e6):
            with self.assertRaises(ValueError): uart.bit_clocks(baud)
        for baud, n in ((9600, 6250), (3.6864e6, 16), (12e6, 5), (14.7456e6, 4), (15e6, 4)): self.assertEqual(uart.bit_clocks(baud), n)
        uart.both(1e6)
        with self.assertRaises(ValueError): uart.both(2e6)               # 7.5 clocks for each level

    def test_transmit_at_20_million(self):
        play(self, UartOut(random.Random(2), 3, breaks=False, n=400))

    def test_receive_with_clock_error(self):
        rng = random.Random(3)
        for bit, skew in ((521, .035), (65, .035), (20, .03), (8, .025), (5, .015), (4, .015)):
            for parity in (None, 0, 1):
                for s in (-skew, 0, skew): play(self, UartIn(rng, bit, parity, 40 if bit > 99 else 150, s))

    def test_receive_at_15_million(self):
        for seed in range(8): play(self, UartIn(random.Random(seed), 4, None, 400, (-1) ** seed * 100e-6))

    def test_receive_with_jitter(self):
        for seed in range(6): play(self, UartIn(random.Random(seed), 20, 0, 200, .01, jitter=2.5))

    def test_full_duplex_on_two_channels(self):
        rng = random.Random(4)
        for bit in (521, 65, 20, 5):
            n = 40 if bit > 99 else 300
            play(self, UartOut(rng, bit, 0, n), UartIn(rng, bit, 0, n, .005))
            play(self, UartIn(rng, bit, None, n, -.005), UartOut(rng, bit, None, n))

    def test_both_directions_in_one_program(self):
        for seed, baud in enumerate((115200, 230400, 1_000_000)):
            play(self, UartBoth(random.Random(seed), baud)); play(self, None, UartBoth(random.Random(seed + 9), baud))

    def test_errors_are_named(self):
        """Wrong parity, a missing stop bit and breaks between good characters."""
        for bit, parity in ((65, None), (65, 0), (20, 1), (5, 0), (5, None)):
            rng = random.Random(bit); job = UartIn(rng, bit, parity, 0, .01); want = []

            def start():
                for _ in range(80):
                    c, kind = rng.randrange(1, 256), rng.random(); bits = uart.char(c, parity)
                    if kind < .15 and parity is not None: bits[9] ^= 1; bits.append(1); want.append((uart.PARITY, c))
                    elif kind < .3: bits[-1] = 0; bits += [1, 1]; want.append((uart.FRAMING, c))
                    elif kind < .4: bits = [0] * rng.randrange(11, 40) + [1, 1]; want.append((uart.BREAK, 0))
                    else: want.append(c)
                    job.line.add(bits, start=job.port.t + 50)
            job.start, job.check = start, lambda test: test.assertEqual(uart.characters(job.got()), want)
            play(self, job)

    def test_a_full_queue_loses_whole_characters_and_says_so(self):
        for bit, parity in ((20, 0), (5, None)):
            job = UartIn(random.Random(5), bit, parity, 120)
            begin, done = job.start, job.done
            job.start = lambda: (begin(), setattr(job.host, "reading", False))

            def finished():
                if job.port.t > job.line.free - 30 * 11 * bit: job.host.reading = True
                return done()

            def check(test):
                got = uart.characters(job.got()); at = got.index((uart.LOST, None))
                test.assertEqual(bytes(got[:at]), job.data[:at]); test.assertGreaterEqual(at, 63)
                rest = bytes(got[at + 1:])
                test.assertGreater(len(rest), 20); test.assertTrue(job.data.endswith(rest))
            job.done, job.check = finished, check
            play(self, job)

    def test_a_marked_byte_sends_a_break(self):
        job = UartOut(random.Random(6), 20)
        job.start = lambda: [job.host.send(job.port, d, last) for d, last in ((b"ab", 0), (b"\0", 1), (b"cd", 0))]
        job.check = lambda test: test.assertEqual([v for _, v in uart.hear(job.wire.pin(1), 20)],
                                                  [97, 98, "break 13.0", 99, 100])
        play(self, job)


@BUILT
class Spi(unittest.TestCase):
    def test_controller_at_15_mhz(self):
        """All modes. The target answers at once or as late as the documentation allows."""
        rng = random.Random(1)
        for mode in range(4):
            for late, delay in ((False, 0), (False, 1), (True, 0), (True, 3)):
                job = SpiOut(rng, mode, 4, late=late, delay=delay); play(self, job)
                self.assertEqual(job.clocks_per_byte(), (35, 3) if late else (34, 2))

    def test_controller_at_20_mhz(self):
        rng = random.Random(2)
        for mode in range(4):
            for delay in (0, 2):
                job = SpiOut(rng, mode, 3, fast=True, delay=delay); play(self, job)
                self.assertEqual(job.clocks_per_byte(), (27, 3))
            play(self, SpiOut(rng, mode, 4, fast=True, delay=4))

    def test_controller_at_other_rates(self):
        rng = random.Random(3)
        for period in (5, 6, 7, 12, 60):
            for mode in (0, 3):
                for delay in (0, 1):               # of the longest answer time
                    play(self, SpiOut(rng, mode, period, delay=delay * (period - 3), sizes=(3, 1, 20)))
                    play(self, SpiOut(rng, mode, period, late=True, delay=delay * (period - 1), sizes=(3, 1, 20)))
                    play(self, SpiOut(rng, mode, period, fast=True, delay=delay * period, sizes=(3, 1, 20)))

    def test_controller_without_reading(self):
        rng = random.Random(4)
        for mode in range(4):
            for fast in (False, True): play(self, SpiOut(rng, mode, 3, fast, read=False, sizes=(200, 1, 2)))

    def test_controller_waits_for_the_host(self):
        """The transmit queue runs dry and the receive queue fills up in the middle of frames."""
        for mode in range(4):
            for fast in (False, True):
                job = SpiOut(random.Random(mode), mode, 3 + (not fast), fast, sizes=(150, 1, 90)); start = job.start

                def slowly():
                    start(); held = list(job.host.todo[job.port]); job.host.todo[job.port].clear(); pace = random.Random(7)

                    def service():
                        job.host.reading = pace.random() < .02 or not held
                        if held and pace.random() < .05:
                            job.host.todo[job.port].extend(held[:20]); del held[:20]
                        return False
                    job.host.service[job.port] = service
                job.start = slowly; play(self, job)

    def test_target_back_to_back_at_10_mhz(self):
        for mode in range(4):
            for seed, duty in enumerate((.45, .5, .55)):
                rng = random.Random(f"{mode}{seed}")
                play(self, SpiIn(rng, mode, 6 + seed % 2 / 5, duty=duty, sizes=(5, 1, 40, 3, 2, 60)))

    def test_target_with_any_pause(self):
        """Pauses between bytes of up to 5 us, at 8.7 MHz and at slow clocks."""
        for mode in range(4):
            for seed, (period, duty) in enumerate(((6.9, .45), (6.9, .55), (7.4, .5), (20, .5), (200, .5))):
                rng = random.Random(f"{mode}{seed}")
                pause = lambda k: rng.choice((0, rng.uniform(0, 40), rng.uniform(0, 300)))  # noqa: E731
                play(self, SpiIn(rng, mode, period, pause, duty=duty))

    def test_target_after_every_length_of_a_pause(self):
        """The program looks at CS once in a while. No phase of that look may lose an edge."""
        for mode in (0, 1):
            for duty in (.45, .55):
                play(self, SpiIn(random.Random(mode), mode, 6.9, lambda k: 20 + .21 * k, sizes=(300,), duty=duty))

    def test_target_with_the_shortest_lead(self):
        """133 ns from CS low to the first edge in modes 0 and 2, 67 ns in modes 1 and 3, less one clock that the
        inputs can cost, while the reply is queued at any clock around that. It comes whole, at once or a byte later."""
        data, reply = b"\xa5\x3c\x77", b"\x96\x0f"; late = [b"\xff" * k + reply + b"\xff" * 3 for k in range(4)]
        for mode, period in ((0, 12), (2, 7), (1, 12), (3, 7)):
            seen = set()
            for at in range(40):
                line = spi.Controller(mode, period, lead=3 if mode & 1 else 7 - period / 2)
                b = board([spi.target(mode), None], [line, None]); p = b.port(0); h = Host(p); h.run(200)
                line.add(data, idle=100); fall = line.plan[0][0]
                while p.t < fall - at: p.tick()
                for i, x in enumerate(spi.early(reply)): p.push(x, last=i == len(reply))
                h.run(until=lambda: h.marks(p), limit=4000); got = line.bytes()[0]
                self.assertIn(got, [x[:3] for x in late], (mode, at)); seen.add(got)
                self.assertIn(h.frames(p), ([data + bytes([spi.GOOD])], [data + bytes([spi.LATE])])); b.close()
            self.assertGreater(len(seen), 1)

    def test_target_with_an_empty_reply(self):
        """It counts for one transfer. The next reply keeps its place."""
        for mode in range(4):
            job = SpiIn(random.Random(mode), mode, 6.2, sizes=(3, 1, 4, 2, 5))
            job.replies = [b"", b"\x5a", b"", b"\x96\x0f", b"\0" * 5]; play(self, job)

    def test_target_joins_late_and_reports(self):
        """A reply queued during the transfer, a byte that is cut off, and a full receive queue."""
        for mode in (0, 3):
            line = spi.Controller(mode, 10, .3); job = type("", (Job,), {})()
            job.program, job.line = spi.target(mode), line; seen = {}

            def start():
                line.add(bytes(30), lambda k: 60); at = line.free - 30 * 140
                job.host.run(int(at - job.port.t) + 1000); job.host.send(job.port, spi.early(b"reply"))
                job.host.run(until=lambda: line.done); job.host.run(4000)
                line.add(b"ab", cut=12); job.host.run(until=lambda: line.done); job.host.run(4000)
                line.add(b"cd"); job.host.run(until=lambda: line.done); job.host.run(400)
                seen["frames"], seen["faults"] = job.host.frames(job.port), list(line.faults)
                job.host.reading = False; line.add(bytes(range(70))); line.add(b"ef")
                job.host.run(until=lambda: line.done); job.host.run(400); job.host.reading = True; job.host.run(4000)
                line.add(b"gh"); job.host.run(until=lambda: line.done)
            job.start, job.done = start, lambda: True

            def check(test):
                got = line.bytes(); test.assertEqual(seen["faults"], [])
                test.assertIn(b"reply", got[0]); test.assertEqual(got[0].replace(b"reply", b"").strip(b"\xff"), b"")
                test.assertEqual(seen["frames"], [bytes(30) + b"\0", b"a" + bytes([spi.CUT]), b"cd\0"])
                rest = job.host.frames(job.port)[3:]
                test.assertEqual(rest[0], bytes(range(64)) + bytes([spi.OVER])); test.assertEqual(rest[-1], b"gh\0")
            job.check = check; play(self, job)

    def test_controller_and_target_in_one_chip(self):
        """Channel A drives channel B through the pins, at 10 MHz."""
        for mode in range(4):
            rng = random.Random(mode); wires = {}
            a, b = type("", (Job,), {})(), type("", (Job,), {})()
            a.program, b.program = spi.controller_early(mode, 6), spi.target(mode)
            a.line = lambda t, d: d[0] & d[1] | 0xFF & ~d[1] & ~(1 << spi.MISO) | wires.get("miso", 1) << spi.MISO

            def to_b(t, d):
                wires["miso"] = d[0] >> spi.MISO & 1 if d[1] >> spi.MISO & 1 else 1
                value, oe = a.port.drive if hasattr(a, "port") else (9, 0xF)
                return value & oe | 0xFF & ~oe
            b.line = to_b
            out = [rng.randbytes(n) for n in (30, 1, 7)]; back = [rng.randbytes(len(o)) for o in out]

            def start_a():
                a.host.run(400)
                for k, o in enumerate(out):
                    b.host.send(b.port, spi.early(back[k])); a.host.run(1500); a.host.send(a.port, spi.early(o))
                    a.host.run(until=lambda: len(a.host.marks(a.port)) == k + 1)
            a.start, b.start = start_a, lambda: None
            a.done = b.done = lambda: len(b.host.marks(b.port)) == 3
            a.check = lambda test: test.assertEqual(a.host.frames(a.port), back)
            b.check = lambda test: test.assertEqual(b.host.frames(b.port), [o + b"\0" for o in out])
            play(self, a, b)


@BUILT
class I2c(unittest.TestCase):
    def test_controller_at_three_speeds(self):
        """Every time on the bus is inside the specification, with fast and with slow edges."""
        rng = random.Random(1)
        for rate, slow in ((100_000, 60), (400_000, 18), (1_000_000, 7)):
            for rise in (0, slow):
                job = I2cOut(rng, rate, rise); play(self, job)
                rises = job.line.timing.rises[9:9 * 80]             # the address byte has 2 clocks more
                self.assertEqual((rises[-1] - rises[0]) / (len(rises) - 1), i2c.PLAN[rate][0] + rise)

    def test_controller_with_a_slow_device(self):
        rng = random.Random(2)
        for rate in i2c.PLAN: play(self, I2cOut(rng, rate, 5, 30, stretch=lambda: rng.choice((0, 50, 5000))))

    def test_controller_reports_errors(self):
        for rate in (400_000, 1_000_000):
            rng = random.Random(rate); job = I2cOut(rng, rate); job.device.refuse = 3
            hold = type("", (), {"step": lambda self, t, *_: (0, 1)})()

            def start():
                send = lambda *parts: [job.host.send(job.port, f) for f in i2c.transaction(*parts)]  # noqa: E731
                send((0x50, b"abcdef"), (0x50, 3)); send((0x50, b"xyz")); send((0x33, b"xyz"), (0x50, 3)); send((0x50, 2))
                job.host.run(until=lambda: len(job.host.marks(job.port)) == 4)
                job.host.run(200); job.line.peers += (hold,); send((0x50, b"xyz"), (0x50, 3))
                job.host.run(until=lambda: len(job.host.marks(job.port)) == 5)
                job.line.peers = job.line.peers[:1]; send((0x50, b"ok"))
            job.start, job.done = start, lambda: len(job.host.marks(job.port)) == 6

            def check(test):
                test.assertEqual(job.host.marks(job.port), [2, 0, 1, 0, 3, 0])
                test.assertEqual([x for x in job.device.log if isinstance(x, int)], list(b"abcdxyzok"))
                test.assertEqual((job.line.timing.broken(rate), job.line.pushed), ({}, 0))
            job.check = check; play(self, job)

    def test_target_at_three_speeds(self):
        for seed, (rate, slow) in enumerate(((100_000, 60), (400_000, 18), (1_000_000, 7))):
            for rise in (0, slow):
                for hold in (0.0, 6.3): play(self, I2cIn(random.Random(seed), rate, rise, hold))

    def test_target_with_an_irregular_controller(self):
        """The 1 MHz program with clocks of any speed and pauses with SCL low. SDA moves as early as SCL falls,
        or a little later where SCL stays high for a very long time."""
        for seed in range(14):
            rng = random.Random(seed); long = seed % 4 == 3; top = 1500 if long else 290
            speed = [rng.uniform(33, 1500 if long else 300), rng.uniform(16, top), rng.uniform(16, 400 if long else 290)]
            play(self, I2cIn(rng, 1_000_000, rng.choice((0, 7)), 5 if long else rng.choice((0, .3, 2, 9)),
                             lambda: rng.choice((0, rng.uniform(0, 5000))), 6, speed))

    def test_target_waits_for_a_slow_host(self):
        """The host stops reading for a while. SCL stays low, and nothing is lost."""
        job = I2cIn(random.Random(5), 400_000, n=0); data = bytes(range(100, 200))

        def start():
            i2c_start(); job.peer.script.append([(0x50, b"\0" + data)]); job.n = 1
            job.host.reading = False; job.host.run(300_000); test_low.append(job.line.levels[0]); job.host.reading = True
        i2c_start, job.start, test_low = job.start, start, []

        def check(test):
            test.assertEqual((test_low, job.peer.done), ([0], [[True]])); test.assertEqual(job.memory.cells[:100], data)
        job.check = check; play(self, job)

    def test_target_never_sends_old_bytes(self):
        """The host is away from the end of one read until the next read has long begun. SCL waits for it."""
        for rate, (low, high, setup) in I2cIn.SPEED.items():
            for away in (0, 1200, 6000, 40_000):
                job = I2cIn(random.Random(7), rate, 2, 5.0, n=0); begin = job.start

                def start():
                    begin(); job.n = 3
                    job.peer.script += [[(0x50, bytes([x])), (0x50, n)] for x, n in ((0x20, 1), (0x80, 2), (0x40, 9))]
                    job.host.run(until=lambda: len(job.line.timing.rises) >= 36)     # inside the byte that is read
                    for _ in range(away): job.port.tick()
                job.start = start

                def check(test):
                    test.assertEqual([x[-1] for x in job.peer.done], [b"\x20", b"\x80\x81", bytes(range(0x40, 0x49))], (rate, away))
                    test.assertEqual(job.line.timing.broken(rate), {})
                job.check = check; play(self, job)

    def test_done_means_that_a_stop_was_on_the_bus(self):
        """Another device holds SDA low at the STOP. The controller says so."""
        job = I2cOut(random.Random(3), 400_000); hold = type("", (), {"on": 0, "step": lambda self, t, *_: (0, self.on)})()
        job.line.peers += (hold,); send = lambda: [job.host.send(job.port, f) for f in i2c.transaction((0x50, b"a"))]  # noqa: E731

        def start():
            send(); job.host.run(until=lambda: len(job.line.timing.rises) == 18); hold.on = 1
            job.host.run(until=lambda: job.host.marks(job.port)); hold.on = 0; send()
        job.start, job.done = start, lambda: len(job.host.marks(job.port)) == 2
        job.check = lambda test: test.assertEqual(job.host.marks(job.port), [i2c.STUCK, i2c.DONE])
        play(self, job)

    def test_a_read_needs_a_byte(self):
        for parts in ([(0x50, 0)], [(0x50, b"\1"), (0x50, 0)]):
            with self.assertRaises(ValueError): i2c.transaction(*parts)

    def test_controller_and_target_in_one_chip(self):
        """Both channels and a third device share one bus."""
        for rate in i2c.PLAN:
            rng = random.Random(rate); out = I2cOut(rng, rate, n=40); target = I2cIn(rng, rate, n=0)
            out.device.address = 0x22; drives, bus, last = {}, out.line, {}

            def line(n):
                def one(t, drive):
                    drives[n] = drive
                    if not n or t not in last:
                        last.clear(); last[t] = bus(t, (0, drives.get(0, (0, 0))[1] | drives.get(1, (0, 0))[1]))
                    return last[t]
                return one
            out.line, target.line = line(0), line(1)
            data = rng.randbytes(40); begin = target.start

            def start():
                for parts in ([(0x50, b"\x10" + data)], [(0x50, b"\x10"), (0x50, 40)], [(0x22, b"hello"), (0x50, 1)]):
                    for f in i2c.transaction(*parts): out.host.send(out.port, f)
            out.start, out.done, target.start = start, lambda: len(out.host.marks(out.port)) == 3, begin

            def check(test):
                got = out.host.frames(out.port)
                test.assertEqual((got[0], got[1], len(got[2]), got[2][-1]), (b"\0", data + b"\0", 2, 0))
                test.assertEqual(target.memory.cells[0x10:0x38], data)
                test.assertEqual([x for x in out.device.log if isinstance(x, int)], list(b"hello"))
                test.assertEqual(bus.timing.broken(rate), {})
            out.check, target.check = check, lambda test: None
            play(self, out, target)


@BUILT
class Together(unittest.TestCase):
    """Every program on both channels, each time beside a different one."""
    JOBS = (UartOut, SpiOut, UartIn, lambda r: SpiOut(r, 3, 3, fast=True, delay=2),
            I2cOut, SpiIn, UartBoth, I2cIn, Leds)

    def pair(self, i, j): play(self, self.JOBS[i](random.Random(i)), self.JOBS[j](random.Random(100 + j)))


for _i in range(len(Together.JOBS)):
    for _step in (1, 4):
        _j = (_i + _step) % len(Together.JOBS)
        setattr(Together, f"test_{_i}_on_a_with_{_j}_on_b", lambda self, i=_i, j=_j: self.pair(i, j))


@BUILT
class Ws2812(unittest.TestCase):
    def test_a_pause_inside_a_frame_is_reported(self):
        job = Leds(random.Random(1)); data = bytes(range(24))

        def start():
            job.host.send(job.port, data[:9], last=False); job.host.run(9 * 640 + 2000)
            job.host.send(job.port, data[9:]); job.host.run(until=lambda: job.host.marks(job.port))
            job.host.send(job.port, data)
        job.start = start
        job.check = lambda test: test.assertEqual(
            (streams.ws2812_decode(job.wire.pin(0))[0], job.host.marks(job.port)), ([data, data], [1, 0]))
        play(self, job)


def judged(test, name, channels, options):
    from experiments.two_channel import third_party
    try: return third_party.decode(name, streams.CLOCK, channels, options)
    except OSError as e: test.skipTest(f"no decoder: {e}")


@BUILT
class Sigrok(unittest.TestCase):
    """The same waveforms, read by the decoders of sigrok."""
    def test_uart(self):
        for bit, parity in ((521, None), (20, 0), (20, 1)):
            job = UartOut(random.Random(bit), bit, parity); play(self, job)
            r = judged(self, "uart", {"tx": job.wire.pin(uart.TXD)},
                       {"baudrate": round(streams.CLOCK / bit), "parity": {None: "none", 0: "even", 1: "odd"}[parity]})
            got = [d[2][2][0] for d in r.python["uart"] if d[2][0] == "DATA"]
            self.assertEqual((bytes(got), r.warnings()), (job.data, []))

    def test_spi(self):
        for mode in range(4):
            job = SpiOut(random.Random(mode), mode, 3, fast=True, delay=1.5); play(self, job)
            pins = {"clk": spi.SCK, "miso": spi.MISO, "mosi": spi.MOSI, "cs": spi.CS}
            r = judged(self, "spi", {n: job.wire.pin(p) for n, p in pins.items()}, {"cpol": mode >> 1, "cpha": mode & 1})
            got = [d[2] for d in r.python["spi"] if d[2][0] == "DATA"]
            self.assertEqual(bytes(d[1] for d in got), b"".join(job.frames))
            self.assertEqual(bytes(d[2] for d in got), b"".join(job.line.sent))
            self.assertEqual(r.warnings(), [])

    def test_i2c(self):
        for rate in i2c.PLAN:
            for job in (I2cOut(random.Random(rate), rate), I2cIn(random.Random(rate), rate)):
                play(self, job)
                r = judged(self, "i2c", {"scl": job.wire.pin(i2c.SCL), "sda": job.wire.pin(i2c.SDA)}, {})
                kinds = [d[2][0] for d in r.python["i2c"]]; self.assertEqual(r.warnings(), [])
                if isinstance(job, I2cIn): continue
                data = bytes(d[2][1] for d in r.python["i2c"] if d[2][0] == "DATA WRITE")
                self.assertEqual(data, job.data + b"\x12\x34"); self.assertEqual(kinds.count("STOP"), 4)
                self.assertEqual((kinds.count("START"), kinds.count("START REPEAT"), kinds.count("DATA READ")), (4, 1, 7))


if __name__ == "__main__":
    unittest.main()
