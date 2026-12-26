"""Wide output and capture on the two-channel chip. Needs Verilator.

Programs are loaded through the live commands only. Load mode drives all eight pins with
the loader's bytes, and a flash or a display on those pins would take them for commands.
Independent: the models in wide.py and capture.py, and the decoders of sigrok.
"""
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel import capture as cap, streams, wide  # noqa: E402
from experiments.two_channel.chip import Background, Board  # noqa: E402
from experiments.two_channel.streams import CLOCK, Host, Wire  # noqa: E402
from experiments.two_channel.third_party import decode  # noqa: E402

BUILT = unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")


def start(n, program, line, other=None, other_line=None):
    """`program` on channel n, `other` on the other one. Gives a host that serves them in this order."""
    b = Board(*((other_line, line) if n else (line, other_line))); ports = []
    for k, p in ((n, program), (1 - n, other)):
        if p: assert b.port(k).reload(p[0], p[1], check=False, **p[2]); ports.append(b.port(k))
    return Host(*ports)


def judge(name, *args, **kw):
    """Sigrok's decoders are a download."""
    try: return decode(name, *args, **kw)
    except OSError as e: raise unittest.SkipTest(f"no network for sigrok: {e}")


class Pins:
    """Around a line model: keep the level of all eight pins. A pin that nobody drives reads 1."""
    def __init__(self, model, mine): self.model, self.mine, self.log = model, mine, bytearray()

    def __call__(self, t, drive):
        value, oe = drive; seen = self.model(t, drive) & self.mine
        self.log.append(value & oe | (seen | ~self.mine) & ~oe & 255); return seen

    def pin(self, k): return bytes(v >> k & 1 for v in self.log)


# ---------------------------------------------------------------------- quad SPI flash
class FlashHost:
    """Sends transactions and gives what each of them read."""
    def __init__(self, n, flash, slow=0, other=None, other_line=None, line=None):
        self.flash = flash; self.host = start(n, wide.quad(slow), line or flash, other, other_line)
        self.port = self.host.ports[0]

    def do(self, frames, limit=400_000):
        before = len(self.host.frames(self.port)); want = before + sum(f == wide.frame(wide.END) for f in frames)
        for f in frames: self.host.send(self.port, f)
        self.host.run(until=lambda: len(self.host.marks(self.port)) >= want, limit=limit)
        return [f[:-1] for f in self.host.frames(self.port)[before:]]

    def quad_on(self): self.do(wide.simple(6) + wide.simple(0x31, [2]) + wide.until_ready())
    def close(self): self.port.close()


def at(address): return address.to_bytes(3, "big")


@BUILT
class Quad(unittest.TestCase):
    def life(self, n, delay, slow=0):
        """Identity, quad enable, erase, three ways to program and five ways to read."""
        rng = random.Random(n); f = wide.Flash(delay, seed=n); h = FlashHost(n, f, slow)
        self.assertEqual(h.port.drive, (0x2C, 0x3D))                # at rest before the first transaction
        self.assertEqual(h.do(wide.simple(0x9F, read=3)), [f.ID])
        h.quad_on(); self.assertEqual(h.do(wide.simple(0x35, read=1)), [b"\2"])
        base = 0x5A3000; f.cells.update({base + k: 0 for k in range(4096)})
        h.do(wide.simple(6) + wide.simple(0x20, at(base + 5)) + wide.until_ready())
        want = bytearray(b"\xff" * 1024)
        for start_, data, op in ((0, rng.randbytes(256), 0x32), (300, rng.randbytes(99), 0x38), (512, rng.randbytes(1), 0x32)):
            out = h.do(wide.program_quad(base + start_, data, op)); want[start_:start_ + len(data)] = data
            self.assertEqual(out, [b"", b"", b"\0"])                # the last status: ready, and no longer enabled
        data = rng.randbytes(20); want[1000:1020] = data
        h.do(wide.simple(6) + wide.simple(2, at(base + 1000) + data) + wide.until_ready())
        self.assertEqual(bytes(f.get(base + k) for k in range(1024)), want)
        self.assertEqual(h.do(wide.simple(3, at(base + 250), read=20)), [bytes(want[250:270])])
        self.assertEqual(h.do(wide.simple(0x0B, at(base + 995) + b"\0", read=30)), [bytes(want[995:1024]) + b"\xff"])
        six_b = [wide.frame(wide.ONE_OUT, b"\x6b" + at(base + 290)), wide.frame(wide.DUMMY, [1] * 4),
                 wide.frame(wide.FOUR_IN, wide.counts(130)), wide.frame(wide.END)]
        self.assertEqual(wide.halves(h.do(six_b)[0]), want[290:420])
        self.assertEqual(wide.halves(h.do(wide.read_quad(base, 1024))[0]), want)
        got = h.do(wide.read_quad(base + 7, 5, mode=0xA5) + wide.read_quad(base + 301, 17, mode=0xA5, first=False)
                   + wide.read_quad(base + 512, 1, first=False) + wide.simple(0x9F, read=3))
        self.assertEqual([wide.halves(g) for g in got[:3]] + got[3:], [want[7:12], want[301:318], want[512:513], f.ID])
        self.assertEqual(f.faults, []); h.close()

    def test_whole_life_on_a_with_a_fast_flash(self): self.life(0, 0.5)
    def test_whole_life_on_b_with_a_slow_flash(self): self.life(1, 2.0)
    def test_whole_life_on_a_with_a_late_answer_and_a_slower_clock(self): self.life(0, 3.0, slow=1)

    def test_random_transactions_with_a_lazy_host(self):
        """Pages and reads of any size at any place. The host now and then does nothing for a while."""
        for n in (0, 1):
            rng = random.Random(40 + n); f = wide.Flash(rng.choice([0.4, 1.3, 2.0]), busy=700); h = FlashHost(n, f)
            h.quad_on(); want = {}; serve = h.host.serve

            def lazy(port):
                if rng.random() < .02: h.host.ports[0].hold(0, rng.randrange(1000))
                return serve(port)
            h.host.serve = lazy
            for _ in range(12):
                place, size = rng.randrange(1 << 24), rng.choice([1, 2, 15, 16, 17, 33, 80, 200])
                if rng.random() < .6:
                    size = min(size, 256 - place % 256); data = rng.randbytes(size)
                    h.do(wide.program_quad(place, data, rng.choice([0x32, 0x38])))
                    for k, b in enumerate(data): want[place + k] = want.get(place + k, 255) & b
                if want and rng.random() < .8: place = max(0, rng.choice(list(want)) - rng.randrange(20))
                self.assertEqual(wide.halves(h.do(wide.read_quad(place, size))[0]),
                                 bytes(want.get(place + k & 0xFFFFFF, 255) for k in range(size)))
            self.assertEqual(f.faults, []); h.close()

    def test_sizes_at_the_limits(self):
        """Nothing to read, and what a page cannot hold. A frame without data would take the next frame for it."""
        f = wide.Flash(1.0); h = FlashHost(0, f); h.quad_on(); f.cells = {0: 0x5A}
        self.assertEqual(h.do(wide.read_quad(0, 0) + wide.read_quad(0, 1)), [b"", b"\x05\x0a"]); self.assertEqual(h.do(wide.simple(0x9F)), [b""])
        for place, size in ((0, 0), (0, 257), (255, 2)):
            with self.assertRaises(ValueError): wide.program_quad(place, bytes(size))
        for kind in (wide.ONE_OUT, wide.ONE_IN, wide.FOUR_OUT, wide.FOUR_IN, wide.DUMMY):
            with self.assertRaises(ValueError): wide.frame(kind)
        h.do(wide.program_quad(255, b"\x12")); self.assertEqual((f.cells, f.faults), ({0: 0x5A, 255: 0x12}, [])); h.close()

    def test_a_host_that_does_not_read(self):
        """SCK stops while the receive queue is full, in all three kinds of read."""
        for n in (0, 1):
            f = wide.Flash(2.0); f.cells = {k: 91 * k + 5 & 255 for k in range(200)}; f.quad_on = True; h = FlashHost(n, f)
            head = wide.read_quad(0, 1)[:3]; end = [wide.frame(wide.END)]
            for frames, size, quad in ((wide.simple(3, bytes(3), read=100), 100, False), (wide.read_quad(0, 200), 200, True),
                                       (head + [wide.frame(wide.FOUR_IN, [1] * 60)] + end, 60, True)):
                h.host.reading = False; f.rises.clear()
                for x in frames: h.host.send(h.port, x)
                h.host.run(9000); before = len(f.rises); h.host.run(500); self.assertEqual(len(f.rises), before)
                h.host.reading = True
                h.host.run(until=lambda: h.host.marks(h.port)); got = h.host.frames(h.port)[0][:-1]; h.host.got[h.port].clear()
                self.assertEqual(wide.halves(got) if quad else got, bytes(f.cells.values())[:size])
            self.assertEqual(f.faults, []); h.close()

    def test_the_latest_answer(self):
        """33 ns after the falling clock is in time, and 16.7 ns more for each slow clock."""
        for slow in (0, 1, 2):
            for late in (0, 0.01):
                f = wide.Flash(2 + slow + late); f.quad_on = True; h = FlashHost(slow & 1, f, slow)
                f.cells = {k: 37 * k + 11 & 255 for k in range(64)}
                right = h.do(wide.simple(0x9F, read=3)) == [f.ID], wide.halves(h.do(wide.read_quad(0, 64))[0]) == bytes(f.cells.values())
                self.assertEqual(right, (not late, not late)); h.close()

    def test_speed(self):
        """Clocks between rising SCK edges. The transaction waits in the queue while the flash is still busy."""
        for n in (0, 1):
            f = wide.Flash(1.0, busy=9000); h = FlashHost(n, f); h.quad_on()

            def edges(frames, count):
                """The last `count` rising edges."""
                f.rises.clear(); h.do(wide.simple(6) + wide.simple(0x20, at(0x80000)) + wide.until_ready() + frames)
                return f.rises[-count:]

            def steps(r): return [y - x for x, y in zip(r, r[1:])]
            read = edges(wide.read_quad(0, 16), 8 + 12 + 32)                 # 20 MHz, first data after 1.4 us
            self.assertEqual((set(steps(read[20:])), read[20] - read[0], read[-1] - read[0]), ({3}, 83, 176))
            again = edges(wide.read_quad(0, 4, mode=0xA5) + wide.read_quad(9, 4, first=False), 12 + 8)
            self.assertEqual((again[12] - again[0], again[-1] - again[0]), (52, 88))           # 0.9 us without the command
            write = edges(wide.program_quad(0, bytes(40))[2:4] + [wide.frame(wide.END)], 80)   # 10 MB/s from the queue
            self.assertEqual(set(steps(write)), {2, 4}); self.assertEqual(write[78] - write[0], 39 * 6)
            # Long ones wait for the host: 10 clocks for a byte that it queues, 14 for the two halves that it reads.
            long = edges(wide.read_quad(0, 2048), 4096); self.assertLess((long[-1] - long[0]) / 2048, 15)
            f.rises.clear(); h.do(wide.simple(6) + wide.program_quad(0, bytes(256))[2:4] + [wide.frame(wide.END)])
            page = f.rises[-512:]; self.assertLess((page[-1] - page[0]) / 256, 10.5); h.close()

    def test_the_model_finds_mistakes(self):
        def faults(frames, quad=True):
            f = wide.Flash(1.0); f.quad_on = quad; h = FlashHost(0, f); h.do(frames); h.close()
            return {what for what, _ in f.faults}
        good = wide.read_quad(0, 4)
        self.assertEqual(faults(good), set())
        self.assertIn("quad is off", faults(good, quad=False))
        self.assertIn("clock after the end", faults(wide.simple(6, b"\0")))
        self.assertIn("floating input", faults(good[:1] + [wide.frame(wide.DUMMY, [1, 1])] + good[3:]))
        self.assertIn("two drivers", faults(good[:2] + [wide.frame(wide.DUMMY, [1, 1]), wide.frame(wide.FOUR_OUT, b"\0")] + good[-1:]))
        self.assertIn("not write enabled", faults(wide.program_quad(0, b"abc")[2:]))
        self.assertIn("CS rose inside a byte", faults([wide.frame(wide.ONE_OUT, b"\2\0\0\0"), wide.frame(wide.DUMMY, [1]), wide.frame(wide.END)]))
        self.assertIn("command 02", faults(wide.program_quad(0, b"abc")[:-3] + wide.simple(2, bytes(4))))

    def test_sigrok_reads_the_single_bit_parts(self):
        for n in (0, 1):
            f = wide.Flash(1.0); pins = Pins(f, 15); h = FlashHost(n, f, line=pins); del pins.log[:]
            h.do(wide.simple(0x9F, read=3) + wide.simple(6) + wide.simple(0x20, at(0x3000)) + wide.until_ready()
                 + wide.simple(6) + wide.simple(2, at(0x3000) + b"\x12\x34\xab") + wide.until_ready()
                 + wide.simple(3, at(0x3000), read=3) + wide.simple(0x0B, at(0x3001) + b"\0", read=2)); h.close()
            r = judge("spi+spiflash", CLOCK, dict(clk=pins.pin(wide.SCK), cs=pins.pin(wide.CS), mosi=pins.pin(0), miso=pins.pin(1)),
                      {"chip": "winbond_w25q80dv"})
            out = r.texts("spiflash"); text = "\n".join(out)
            for part in ("Manufacturer ID: 0xef", "Memory type: 0x40", "Device ID: 0x18", "Erase sector 12288 (0x003000)"): self.assertIn(part, text)
            for part in ("Page program (addr 0x003000, 3 bytes): 12 34 ab", "Read data (addr 0x003000, 3 bytes): 12 34 ab",
                         "Fast read data (addr 0x003001, 2 bytes): 34 ab"): self.assertIn(part, text)
            self.assertEqual(r.warnings(), []); self.assertEqual(f.faults, [])


# ------------------------------------------------------- character display and 8-bit bus
@BUILT
class Bus(unittest.TestCase):
    def test_text_on_a_display(self):
        """The whole start after power-on with its real waits, then two lines of text."""
        for n in (0, 1):
            d = wide.Display(); h = start(n, wide.display(), d); p = h.ports[0]
            self.assertEqual(p.drive, (0, 0x70))                    # E, R/W and RS rest low

            def do(control, data):
                before = len(h.marks(p)); h.send(p, bytes([control]) + data); h.run(until=lambda: len(h.marks(p)) > before)
            for wait, (control, *data) in wide.START: h.run(round(wait * 1000 * cap.US)); do(control, bytes(data))
            begin = p.t
            do(wide.TEXT, b"")                                      # a frame may be empty
            do(wide.TEXT, b"Protocol chip"); self.assertLess((p.t - begin) / 13, 43 * cap.US)        # 37 us of it is the display
            do(0, b"\xc0"); do(wide.TEXT, b"4 data pins"); do(0, b"\x85"); do(wide.TEXT, b"C")
            self.assertEqual(d.lines(), ("ProtoCol chip   ", "4 data pins     "))
            self.assertEqual((d.faults, d.on), ([], True)); self.assertGreater(d.reads, 100); p.close()

    def test_the_display_model_finds_mistakes(self):
        """A strobe that is too short, and a program that does not wait while the display is busy."""
        def faults(change, data=b"AB", on=True):
            words, cfg, kw = wide.display(); d = wide.Display(); d.four, d.waits, d.ready = True, [], 0
            if not on: d.ready = 40e6
            h = start(0, (change(words), cfg, kw), d); h.send(h.ports[0], bytes([wide.TEXT]) + data); h.run(8000)
            h.ports[0].close(); return {what for what, _ in d.faults}
        self.assertEqual(faults(lambda w: w), set())
        self.assertIn("busy", faults(lambda w: w, on=False))        # too early after power-on
        self.assertIn("E too short", faults(lambda w: [0x40000000 | 5 if x == 0x40000000 | 28 else x for x in w]))
        self.assertIn("busy", faults(lambda w: [0x40000000 if x == 0x88200010 else x for x in w]))      # f4 is never set: one look only

    def picture(self, n):
        """Gives the panel, its port, and the memory that it should have."""
        rng = random.Random(n); m = wide.Panel(); words, cfg, kw = wide.eight(); b = Board(*((None, m) if n else (m, None)))
        m.board = b; p = b.port(n); assert p.reload(words, cfg, check=False)
        for name, new in (("log", []), ("faults", []), ("rises", [])): setattr(m, name, new)     # the panel is reset after the load
        size, place = (20, 12), (7, 300); data = rng.randbytes(2 * size[0] * size[1])
        wide.write_bus(p, 0x11)
        for code, first, count in ((0x2A, place[0], size[0]), (0x2B, place[1], size[1])):
            wide.write_bus(p, code, first.to_bytes(2, "big") + (first + count - 1).to_bytes(2, "big"))
        wide.write_bus(p, 0x2C, data)
        want = {(place[0] + k % size[0], place[1] + k // size[0]): data[2 * k] << 8 | data[2 * k + 1] for k in range(size[0] * size[1])}
        return m, p, want

    def test_a_picture_on_eight_data_pins(self):
        """The strobe and D/CX come from uo_out. One byte for each ten clocks of the host, 6 MB/s."""
        for n in (0, 1):
            m, p, want = self.picture(n)
            self.assertEqual([m.log[0], m.log[1][0], m.log[2][0], m.faults], [[0x11], 0x2A, 0x2B, []])
            self.assertEqual(m.memory, want)
            steps = [y - x for x, y in zip(m.rises, m.rises[1:])]; self.assertEqual(max(set(steps), key=steps.count), 10); p.close()

    def test_the_other_channel_paints(self):
        """No pin is left for it, but it can make the data: 10 MB/s, without the host."""
        for n in (0, 1):
            m, p, _ = self.picture(n); other = p.board.port(1 - n)
            words, cfg, _ = wide.paint(5, 20); self.assertTrue(other.reload(words, cfg, tx1=0x1F, tx0=0xF8, start=False))
            p.ready(); p.hold(0); m.rises, m.log, m.memory, m.faults = [], [], {}, []
            p.push(0x2C); p.hold(0); p.command(15); p.hold(0, 1300); wide.write_bus(p, 0x29)
            self.assertEqual((set(m.memory.values()), len(m.memory), len(m.log), m.log[1], m.faults), ({0xF81F}, 100, 2, [0x29], []))
            self.assertEqual(set(distances(m.rises[2:201])), {6}); p.close()

    def test_which_register_reads_are_a_wrong_strobe(self):
        """The host may read the exact count when all is out. Bit 6 of selector 14 is set when B has a program."""
        for n in (0, 1):
            m, p, _ = self.picture(n); before = len(m.rises)
            self.assertEqual(p.look(15), 0); p.hold(0); self.assertEqual(len(m.rises), before)
            p.look(14); p.hold(0); self.assertEqual(len(m.rises), before + n); p.close()


# ----------------------------------------------------------------------- edge recorder
def record(n, widths_, pin=2, slack=1500):
    """(edges that the recorder heard, clocks of the changes). The host reads all the time."""
    line = cap.Pulses(pin=pin); h = start(n, cap.recorder(pin), line); p = h.ports[0]; t = p.t + 100; changes = [t]
    for w in widths_: t += w; changes.append(t)
    line.changes = changes; h.run(t - p.t + slack); p.close()
    return cap.Edges().all(h.got[p]), changes


def distances(clocks): return [y - x for x, y in zip(clocks, clocks[1:])]


@BUILT
class Recorder(unittest.TestCase):
    def exact(self, edges, changes):
        self.assertNotIn(None, edges); self.assertEqual([v for _, v in edges], [1 - k % 2 for k in range(len(changes))])
        self.assertEqual({e[0] - c for e, c in zip(edges, changes)}, {edges[0][0] - changes[0]})

    def test_the_shortest_pulse(self):
        """After a pause 4 clocks, 67 ns. In a row 3 clocks high and 2 low, 83 ns for a period."""
        for n in (0, 1):
            for level in (1, 0):
                for w in range(1, 8):
                    seen, _ = record(n, [w, 3000, 100] if level else [3000, w, 3000])
                    self.assertEqual(distances([t for t, _ in seen])[1 - level], max(w, 4))      # a shorter one is there, but looks longer
            for high, low, good in ((3, 2, True), (4, 2, True), (3, 3, True), (2, 3, False), (3, 1, False)):
                edges, changes = record(n, [200, 200] + [high, low] * 25)
                if good: self.exact(edges, changes)
                else: self.assertNotEqual(distances([e[0] for e in edges]), distances(changes))

    def test_any_mixture(self):
        """Two forms of record, both sides of their border, and carries between the bytes of a time."""
        for n in (0, 1):
            rng = random.Random(n)
            for k in range(4):
                some = [rng.choice([rng.randrange(7, 40), rng.randrange(240, 270), rng.randrange(7, 3000), rng.randrange(20000)]) for _ in range(40)]
                self.exact(*record(n, some, pin=rng.randrange(8)))

    def test_carries(self):
        """Edges at all clocks around a carry into the middle and into the high byte."""
        for n in (0, 1):
            e, c = record(n, [50]); shift = e[0][0] - c[0]
            for low in range(-4, 4):
                line = cap.Pulses(); h = start(n, cap.recorder(), line); p = h.ports[0]
                line.changes = [(k << 8) + low - shift for k in (100, 200, 256)]; h.run(65536 + 500 - p.t); p.close()
                self.exact(cap.Edges().all(h.got[p]), line.changes)

    def test_the_highest_steady_rate(self):
        """A host that needs 7 clocks for a byte keeps up with an edge every 7 clocks, 8.5 million in a second."""
        for n in (0, 1):
            for w, good in ((7, True), (8, True), (6, False)):
                line = cap.Pulses(); p = start(n, cap.recorder(), line).ports[0]; first = p.t + 100
                line.changes = [first + w * k for k in range(3001)]; got = []
                while p.t < line.changes[-1] + 1000: got += [p.pop() for _ in range(p.rx_count())]
                edges = cap.Edges().all(got); p.close()
                if good: self.exact(edges, line.changes)
                else: self.assertIn(None, edges)

    def test_a_loss_is_reported(self):
        """The host sleeps for a while. Every edge that it gets is a true one, and the gap is marked."""
        for n in (0, 1):
            for w in (5, 40, 300):
                line = cap.Pulses(); h = start(n, cap.recorder(), line); p = h.ports[0]; first = p.t + 100
                line.changes = [first + w * k for k in range(400)]
                for _ in range(100 * w): p.tick()
                h.run(first + 420 * w + 1000 - p.t); edges = cap.Edges().all(h.got[p]); p.close()
                shift = edges[0][0] - first; true = {t + shift: k + 1 & 1 for k, t in enumerate(line.changes)}
                self.assertIn(None, edges); self.assertGreater(len(edges), 200 if w > 5 else 60)
                for e in edges:
                    if e: self.assertEqual(true.get(e[0]), e[1])

    def test_both_channels_have_the_same_time(self):
        """Two recorders on one pin give the same numbers. So times on two pins can be compared to the clock."""
        rng = random.Random(3); line = cap.Pulses(pin=2); h = start(0, cap.recorder(2), line, cap.recorder(2 ^ 4), None)
        t = h.ports[0].t + 100; line.changes = [t := t + rng.randrange(20, 900) for _ in range(200)]
        h.run(line.changes[-1] + 2000 - h.ports[0].t); a, b = (cap.Edges().all(h.got[p]) for p in h.ports); h.ports[0].close()
        self.assertEqual(a, b); self.exact(a, line.changes)

    def test_the_hosts_side_alone(self):
        """All carries, and the 24-bit counter going round, also after a silence that the host has to time itself."""
        def record_at(t, level): return [(t & 255, 0), (t + 1 >> 8 & 255, level), (t + 2 >> 16 & 255, 0)]
        for top in (1 << 16, 7 << 16, 1 << 24, 5 << 24):
            for t in range(top - 300, top + 5):
                e = cap.Edges(); items = record_at(t, 1) + record_at(t + 400, 0) + [(t + 640 & 255, 1)]
                self.assertEqual([(x - (t & 0xFFFFFF), v) for x, v in e.all(items)], [(0, 1), (400, 0), (640, 1)])
        rng, e, t = random.Random(9), cap.Edges(), 0
        for k in range(300):
            t += rng.randrange(1, 1 << rng.randrange(1, 31))
            for b, m in record_at(t, k & 1): e.feed(b, m, t + rng.randrange(6_000_000))
            self.assertEqual(e.list[-1], (t, k & 1))


# ----------------------------------------------------------------------- infrared and servo
@BUILT
class Infrared(unittest.TestCase):
    def remote(self, n):
        """An NEC frame of 68 ms from a receiver module."""
        line = cap.Remote(cap.nec_frame(0x04, 0x5A)); h = start(n, cap.recorder(), line); p = h.ports[0]
        h.run(line.press(p.t + 900) + 2000 - p.t); edges = cap.Edges().all(h.got[p]); p.close()
        self.assertEqual((len(edges), cap.nec(cap.widths(edges, 0))), (68, (0x04, 0x5A)))

    def test_a_remote_on_a(self): self.remote(0)
    def test_a_remote_on_b(self): self.remote(1)

    def loop(self, n, address, command):
        """Channel n sends with its own carrier, the other channel records the same pin."""
        log = bytearray()
        def line(t, drive): log.append(drive[0] >> cap.LED & 1); return 0
        h = start(n, cap.infrared(), line, cap.recorder(cap.LED ^ 4)); tx, rx = h.ports; del log[:]
        h.send(tx, cap.times(cap.nec_frame(address, command))); h.run(until=lambda: h.marks(tx)); h.run(2000); tx.close()
        edges = cap.Edges().all(h.got[rx]); self.assertNotIn(None, edges)
        real = [k for k in range(1, len(log)) if log[k] != log[k - 1]]                    # the pin itself
        self.assertEqual({e[0] - r for e, r in zip(edges, real, strict=True)}, {edges[0][0] - real[0]})
        got = cap.widths(edges, 1, join=30); self.assertEqual(cap.nec(got), (address, command))
        for x, y in zip(got, cap.nec_frame(address, command), strict=True): self.assertLess(abs(x - y), 31)      # about a period
        pulses = [p for p in cap.pulses(edges) if p[2] and p[2] < 3000]
        self.assertEqual({p[1] for p in pulses}, {526}); self.assertLess(max(abs(p[2] - CLOCK / 38000) for p in pulses), 6)
        r = judge("ir_nec", 1e6, {"ir": bytes(log[::60])}, {"polarity": "active-high", "cd_freq": 38000})
        self.assertEqual(r.texts("ir_nec", "leader-code", "addr", "cmd", "warning"),
                         ["Leader code", f"Address: 0x{address:02X}", f"Command: 0x{command:02X}"])

    def test_the_transmitter_on_a(self): self.loop(0, 0x04, 0x5A)
    def test_the_transmitter_on_b(self): self.loop(1, 0x80, 0xFF)

    def servo(self, n):
        """1.0 and 2.0 ms high in 20 ms, and then a fan's 25 kHz PWM, in one run."""
        line = cap.Pulses(); h = start(n, cap.recorder(), line); p = h.ports[0]; t = p.t + 500; want = []
        for ms in (1.0, 2.0): line.changes += [t, t + int(ms * 60000)]; want.append((int(ms * 60000), 1_200_000)); t += 1_200_000
        for part in range(1, 60): line.changes += [t, t + 40 * part]; want.append((40 * part, 2400)); t += 2400
        h.run(t + 1000 - p.t); p.close()
        self.assertEqual([x[1:] for x in cap.pulses(cap.Edges().all(h.got[p]))], want[:-1] + [(want[-1][0], None)])

    def test_servo_and_fan_on_a(self): self.servo(0)
    def test_servo_and_fan_on_b(self): self.servo(1)


# ------------------------------------------------------------------- two programs at once
class LedFeed:
    """Keeps the queue of a WS2812 program filled, clock by clock beside everything else."""
    def __init__(self, port, seed):
        self.rng, self.sent, self.stop = random.Random(seed), bytearray(), False
        Background(port, self.work)

    def work(self, b):
        while not (self.stop and len(self.sent) % 3 == 0):
            if (yield from b.look(15)) & 127 < 50: yield True; self.sent.append(v := self.rng.randrange(256)); yield from b.push(v)
            yield True
        yield from b.push(0); yield from b.push(0); yield from b.push(0, last=True); self.sent += bytes(3); yield True


@BUILT
class Together(unittest.TestCase):
    def test_a_recorder_beside_the_flash(self):
        """The recorder listens to one of the two pins that the flash leaves free."""
        for n in (0, 1):
            rng = random.Random(n); f = wide.Flash(1.4); line = cap.Pulses()
            h = FlashHost(n, f, other=cap.recorder(), other_line=line); rx = h.host.ports[1]
            h.quad_on(); t = h.port.t + 50; line.changes = [t] + [t := t + rng.randrange(60, 900) for _ in range(150)]
            data = rng.randbytes(256); h.do(wide.program_quad(0x100, data)); got = h.do(wide.read_quad(0x100, 256))
            self.assertEqual((wide.halves(got[0]), f.faults), (data, [])); h.host.run(max(0, t - h.port.t) + 2000)
            edges = cap.Edges().all(h.host.got[rx]); h.close(); self.assertNotIn(None, edges)
            self.assertEqual(distances([e[0] for e in edges]), distances(line.changes))

    def test_a_recorder_on_the_flashs_own_pins(self):
        """One channel measures the other: every edge of CS, to the clock."""
        for n in (0, 1):
            f = wide.Flash(1.4); pins = Pins(f, 15); h = FlashHost(n, f, other=cap.recorder(wide.CS ^ 4), line=pins)
            h.quad_on(); h.do(wide.read_quad(0, 100) + wide.simple(0x9F, read=3)); h.host.run(2000)
            edges = cap.Edges().all(h.host.got[h.host.ports[1]]); h.close(); cs = pins.pin(wide.CS)
            real = [(k, cs[k]) for k in range(1, len(cs)) if cs[k] != cs[k - 1]]
            edges = edges[-len(real):]; self.assertGreater(len(real), 8)
            self.assertEqual({(e[0] - r[0], e[1] ^ r[1]) for e, r in zip(edges, real, strict=True)}, {(edges[0][0] - real[0][0], 0)})

    def learn(self, n):
        """A learning remote control. Channel n records a Sony code, is loaded again as a transmitter while
        the LEDs on the other channel never wait, and sends the code back. A receiver module hears it."""
        code, command, address = [2400, 600], 0x15, 0x01
        for k in range(12): code += [1200 if (command | address << 7) >> k & 1 else 600, 600]
        remote, eye, heard = cap.Remote(code[:-1]), cap.Eye(cap.LED, 1), bytearray()

        def line(t, drive): v = eye(t, drive); heard.append(v >> 1); return remote(t, drive) | v
        leds = Wire(); h = start(n, cap.recorder(), line, streams.ws2812(), leds); p, other = h.ports; del leds.log[:]
        h = Host(p); feed = LedFeed(other, n)
        h.run(remote.press(p.t + 5000) + 9000 - p.t)
        learned = cap.widths(cap.Edges().all(h.got[p]), 0); self.assertEqual(len(learned), len(code) - 1)
        self.assertTrue(p.reload(*cap.infrared(round(CLOCK / 40000))[:2])); del heard[:]; h.got[p].clear()
        h.send(p, cap.times(learned, 40000)); h.run(until=lambda: h.marks(p)); h.run(60000)
        feed.stop = True; h = Host(p, other); h.run(until=lambda: h.marks(other)); p.close()
        r = judge("ir_sirc", 1e6, {"ir": bytes(heard[::60])})
        self.assertEqual(r.texts("ir_sirc", "command", "address", "warning"), [f"Command: 0x{command:02X}", f"Address: 0x{address:02X}"])
        frames, pause = streams.ws2812_decode(leds.pin(0))
        self.assertEqual(frames, [bytes(feed.sent)]); self.assertGreater(len(feed.sent), 3000); self.assertLess(pause, 1000)       # ns

    def test_learn_and_send_on_a_with_leds_on_b(self): self.learn(0)
    def test_learn_and_send_on_b_with_leds_on_a(self): self.learn(1)


if __name__ == "__main__":
    unittest.main()
