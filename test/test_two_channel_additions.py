"""Live loading, waiting moves, time stamps, parallel output, named bursts, and frames that lost their end.
Needs Verilator."""
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.frame_unit import usb  # noqa: E402
from experiments.two_channel import both  # noqa: E402
from experiments.two_channel.chip import Asm, Background, Board, config, one_channel  # noqa: E402

PLAIN = config(30, rx_off=1)
FAULTED = 3


def program(write):
    a = Asm(); write(a); return a.build()


def counter(a):
    """Eight pins count up, so any missed or repeated clock shows."""
    a.set(15, 0, 15); a.label("top")
    for v in (1, 3, 2, 6, 4, 0): a.set(15, v, 15)
    a.goto("top")


def echo(a):
    a.label("next"); a.take(0); a.give(None, "tx0"); a.goto("next")


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Live(unittest.TestCase):
    """A new program for one channel, through the live commands only."""
    def test_a_chip_that_never_was_in_load_mode(self):
        b = Board(); b.tick(0, 0, 1)
        for n in (1, 0):
            self.assertTrue(b.port(n).reload(program(echo), PLAIN, tx1=0x77, tx0=0x55))
            b.port(n).push(0x31 + n)
        for n in (0, 1): self.assertEqual(b.port(n).pop(), (0x31 + n, 0)); self.assertEqual(b.port(n).look(4), 0x77)
        b.close()

    def test_the_other_channel_never_notices(self):
        """Every clock of the running channel is the same with and without a load beside it."""
        for n in (0, 1):
            seen = []
            for load in (0, 1):
                log = []
                def line(t, drive): log.append(drive); return 0
                b = Board(*((None, line) if n else (line, None))); b.load(n, program(counter), PLAIN)
                b.load(1 - n, program(echo), PLAIN); b.start(1 - n); p = b.port(1 - n)
                for k in range(3):
                    if load: self.assertTrue(p.reload(program(echo) + [0x80000000] * (250 * (k == 1)), PLAIN))
                    p.push(k + 1); self.assertEqual(p.pop(), (k + 1, 0))
                while b.t < 80000: b.tick()
                self.assertEqual({(v & 15, oe & 15) for v, oe in log[10:]} - {(v, 15) for v in (0, 1, 3, 2, 6, 4)}, set())
                start = next(i for i, d in enumerate(log) if d[1] & 15); seen.append([d[0] & 15 for d in log[start:start + 60000]])
                b.close()
            self.assertTrue(seen[0] == seen[1])

    def test_usb_stays_up_while_the_other_program_changes(self):
        """A computer goes on talking to the keyboard on one channel while the other one is loaded again."""
        words = [w.to_bytes(4, "little") for w in program(echo) + [0x80000000] * 40]
        loads = []

        def work(b):
            def point(place): yield from b.command(2); yield from b.push(place)
            while True:
                yield from b.command(13); yield True
                for place, some in ((0x25, b"\0"), (0, b"".join(words[:8])), (0x25, b"\1"), (0, b"".join(words[8:16])),
                                    (0x28, PLAIN), (0x20, bytes([16]))):
                    yield from point(place); yield True
                    for v in some: yield from b.push(v); yield True
                state = yield from b.look(9); yield True
                yield from b.command(14); yield True
                k = len(loads) & 255; yield from b.push(k)
                for _ in range(20): yield True
                loads.append((state, (yield from b.pop())[0] == k)); yield True
        for n in (0, 1):
            loads.clear(); rng = random.Random(n); bus = usb.Bus(rng)
            board = Board(*((None, bus) if n else (bus, None))); board.load(n, usb.firmware(), usb.CFG); board.start(n)
            Background(board.port(1 - n), work); h = both.UsbHost(board.port(n), bus, rng, 3, usb.BIT * (1.015 if n else 0.985))
            both.talk(h, 30)
            self.assertGreater(len(loads), 20); self.assertEqual(set(loads), {(0x60, True)}); self.assertLess(max(h.gaps), 6.5); board.close()

    def test_queues_pins_and_marks_after_an_open(self):
        b = Board(); b.load(0, program(lambda a: (a.set(255, 0x5A, 255), a.give(None, "value", 9), a.halt())), PLAIN); b.start(0)
        p = b.port(0); p.push(1); p.push(2); self.assertEqual((p.tx_count(), p.rx_count(), b.pins), (2, 1, (0x5A, 255)))
        p.command(1); p.command(13)
        self.assertEqual((p.tx_count(), p.rx_count(), b.pins[1], p.look(9)), (0, 0, 0, 0x60))
        p.command(14); p.push(7)                      # restarts the same program, and mark 1 was forgotten
        self.assertEqual((p.tx_count(), p.pop(), b.pins), (1, (9, 0), (0x5A, 255))); b.close()

    def test_both_start_in_one_clock(self):
        b = Board(); ports = b.port(0), b.port(1)
        for p in ports: self.assertTrue(p.reload(program(lambda a: (a.set(1, 1, 1), a.halt())), PLAIN, start=False))
        self.assertEqual(b.pins[1], 0); b.port(0).command(15)
        for p in ports: self.assertEqual(p.look(9) >> 5, 2)
        b.close(); starts = []
        for n in (0, 1):                              # look at the clock of the first change
            b = Board()
            for p in (b.port(0), b.port(1)): p.reload(program(lambda a: (a.set(1, 1, 1), a.halt())), PLAIN, start=False)
            b.toggle["c"] ^= 1; b.ui = 0x40 | b.toggle["c"] << 4 | 15; t = b.t
            while not b.pins[1] >> 4 * n & 1: b.tick()
            starts.append(b.t - t); b.close()
        self.assertEqual(starts[0], starts[1])

    def test_a_refused_byte_is_reported_and_forgotten(self):
        b = Board(); p = b.port(0); self.assertTrue(p.reload(program(echo), PLAIN))
        p.command(13); p.point(0x20); p.push(200)      # longer than what was written
        self.assertEqual(p.look(9), 0xA0)              # an error, open, and no program
        self.assertTrue(p.reload(program(echo), PLAIN)); p.push(5); self.assertEqual(p.pop(), (5, 0))
        for bad in ((5, 32), (0, 0), (0, 255)):        # the same in load mode: bank, and two lengths
            b.choose_loading(1); b.write(*bad); self.assertEqual(b.read(9) >> 6, 2)
            b.load(1, program(echo), PLAIN); self.assertEqual(b.read(9) >> 6, 1)
        b.close()

    def test_load_mode_after_an_open(self):
        b = Board(); p = b.port(1); p.command(13); b.load(0, program(echo), PLAIN); b.load(1, program(echo), PLAIN); b.start(0)
        for q in b.ports: self.assertEqual(q.look(9), 0x40); q.push(3); self.assertEqual(q.pop(), (3, 0))
        b.close()


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Words(unittest.TestCase):
    def on(self, write, line=lambda t, d: 0, **kw):
        for n in (0, 1):
            port = one_channel(n)(line); port.load(program(write), PLAIN, **kw); yield port; port.close()

    def test_a_wait_keeps_the_loop(self):
        def write(a):
            a.loop(5, "end"); a.take(0); a.give(None, "tx0"); a.label("end"); a.give(None, "value", 0x99, last=True); a.halt()
        for port in self.on(write):
            for v in range(5): self.assertEqual(port.rx_count(), 0); port.push(v + 1); self.assertEqual(port.pop(), (v + 1, 0)); port.hold(0, 90)
            self.assertEqual((port.pop(), port.look(14) & (4 if not port.n else 0x20) != 0), ((0x99, 1), True))

    def test_a_give_waits_for_room(self):
        def write(a):
            a.loop(200, "end"); a.give(None, "value", 1); a.label("end"); a.give(None, "value", 2); a.halt()
        for port in self.on(write):
            port.hold(0, 400); self.assertEqual(port.rx_count(), 31)
            self.assertEqual([port.pop()[0] for _ in range(201)], [1] * 200 + [2])

    def test_time_stamps(self):
        """Pulse widths from 1 clock to 280 ms: three bytes of the counter at each edge."""
        def write(a):
            for level in (1, 0):
                a.label(f"s{level}"); a.wait_pin(3, level, 65535, f"s{level}")
                for k in range(3): a.give(None, f"clock{k}")
            a.halt()
        rng = random.Random(4)
        for width in [30, 255, 256, 257, 65535, 65536, 70000] + [rng.randrange(20, 5000) for _ in range(20)]:
            start = 60 + rng.randrange(700)
            port = one_channel(width & 1)(lambda t, d: 8 if hit <= t < hit + width else 0); hit = 1 << 40
            port.load(program(write), PLAIN); hit = port.t + start
            while port.t < hit + width + 30: port.tick()
            at = []
            for _ in range(2):
                low, mid, high = (port.pop()[0] for _ in range(3))
                mid = mid - (low == 255) & 255         # read one clock later
                high = high - (mid == 255 and low >= 254) & 255
                at.append(low | mid << 8 | high << 16)
            self.assertEqual(at[1] - at[0] & 0xFFFFFF, width); port.close()

    def test_parallel_output(self):
        for part, values in (("low", [5, 12]), ("high", [10, 3]), ("all", [0xA5, 0x3C])):
            mask = 255 if part == "all" else 15
            def write(a):
                for _ in range(2): a.take(0); a.set_tx0(mask, mask, part); a.wait(200)
                a.halt()
            for port in self.on(write):
                for byte, want in zip((0xA5, 0x3C), values):
                    port.push(byte); port.hold(0, 8); self.assertEqual((port.drive[0] & mask, port.drive[1]), (want, mask)); port.hold(0, 220)

    def test_quad_spi_write_and_read(self):
        """One bit pair of words per nibble: data on pins 3 to 0, clock on pin 4. A memory answers."""
        got, state = [], dict(clock=0, left=0)
        answer = [0xDE, 0xAD, 0xBE, 0xEF]
        def flash(t, drive):
            v, oe = drive; c = v >> 4 & 1 if oe & 16 else 0
            if c and not state["clock"] and oe & 15 == 15: got.append(v & 15)
            if c and not state["clock"] and oe & 15 == 0: state["left"] += 1
            state["clock"] = c
            k = state["left"]; nib = answer[k // 2 % 4] >> (0 if k & 1 else 4) & 15
            return 0 if oe & 15 else nib
        def write(a):
            a.loop(8, "sent"); a.take(0)
            for part in ("high", "low"): a.set_tx0(0x1F, 0x1F, part); a.wait(1); a.set(16, 16, 16); a.wait(1)
            a.label("sent"); a.set(0x1F, 0, 0x10); a.wait(3)
            a.loop(8, "read"); a.wait(3); a.give(None, "pins"); a.set(16, 16, 16); a.wait(2); a.set(16, 0, 16); a.wait(2)
            a.label("read"); a.halt()
        for port in self.on(write, flash):
            got.clear(); state.update(clock=0, left=0); data = random.Random(2).randbytes(8)
            for b in data: port.push(b)
            port.hold(0, 300); self.assertEqual(got, [n for b in data for n in (b >> 4, b & 15)])
            nib = [port.pop()[0] & 15 for _ in range(8)]; self.assertEqual([a << 4 | b for a, b in zip(nib[::2], nib[1::2])], answer)

    def test_a_named_burst(self):
        """The same register every time, in a loop of two words. Without the name the second byte is the other one."""
        for named in (True, False):
            for reg in (0, 1):
                def write(a):
                    a.set(1, 1, 1); a.loop(6, "end"); a.take(reg); a.burst(0, 1, reg, 16, "msb")
                    if not named: a.words[-1] &= ~3
                    a.give(None); a.label("end"); a.halt()
                for port in self.on(write, lambda t, d: d[0] << 1 & 2, tx1=0xEE, tx0=0xEE):      # pin 1 hears pin 0
                    sent = [0x11, 0x22, 0x81, 0xFF, 0x00, 0x5A]
                    for b in sent: port.push(b)
                    port.hold(0, 1200); heard = [port.pop()[0] for _ in sent]
                    if not named: sent = [b if k & 1 == reg else 0xEE for k, b in enumerate(sent)]
                    # A burst hears the level just before each change, so everything comes one bit late.
                    self.assertEqual(heard, [(a << 7 | b >> 1) & 255 for a, b in zip([1] + sent, sent)])

    def test_unused_bits_fault(self):
        good = {0x8A200000: 0, 0x8A200100: 0, 0x8A200200: 0, 0x8A200800: 0, 0x89200000: 0, 0x89400000 | 0x200000: 0}
        def state(word):
            b = Board(); b.load(0, [word, 0x40000000 | 60000, 0x80000000], PLAIN); b.start(0); p = b.port(0); p.hold(0, 6)
            s = p.look(14) >> 2 & 1, b.hold(0, 1) or b.uo >> 6; b.close(); return s[1]
        for w in good: self.assertNotEqual(state(w), FAULTED, hex(w))
        bad = [0x8A200000 | 1 << b for b in (0, 7, 10, 22, 23, 24, 26)] + [0x8A200300]
        bad += [0x89200000 | 1 << b for b in range(8)] + [0x89E00001, 0x89600200 | 1]
        bad += [0x88200000 | 1 << b for b in (9, 10, 11, 12, 19, 22, 23)]
        bad += [0x88300000 | (n - 16) << 23 | 1 << 22 | 100 for n in (29, 30, 31)] + [0x88300000 | (n - 16) << 23 for n in (29, 30, 31)]
        bad += [0x04000000, 0x20000000, 0xA0400041, 0xA0400044]
        for w in bad: self.assertEqual(state(w), FAULTED, hex(w))


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Queue(unittest.TestCase):
    def test_a_full_transmit_queue_never_joins_frames(self):
        """The last place takes an end mark only. What did not fit is reported until the queue is emptied."""
        def write(a):
            a.label("hold"); a.event("host3", 1, 4095, "hold")
            a.label("next"); a.take(0); a.event("took_last", 0, 0, "end"); a.give(None, "tx0"); a.goto("next")
            a.label("end"); a.give(None, "tx0", last=True); a.goto("next")

        def get(p):
            for _ in range(100):
                if p.rx_count(): return p.pop()
        for size in (1, 62, 63, 64, 65, 66, 90):
            b = Board(); b.load(0, program(write), PLAIN); b.start(0); p = b.port(0)
            for k in range(size): p.push(k, last=k + 1 == size)
            self.assertEqual((p.tx_count(), p.tx_lost()), (min(size, 64), int(size > 64)))
            if size > 64: p.push(0xEE, last=True); self.assertEqual(p.tx_count(), 64)
            p.command(11)
            self.assertEqual([get(p) for _ in range(min(size, 64))],
                             [(k, 0) for k in range(min(size, 64) - 1)] + [(size - 1, 1)])
            for k in (0xA0, 0xA1): p.push(k, last=k & 1)
            self.assertEqual([get(p), get(p)], [(0xA0, 0), (0xA1, 1)])
            self.assertEqual(p.tx_lost(), int(size > 64)); p.command(6); self.assertEqual(p.look(15), 0); b.close()


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class CutOff(unittest.TestCase):
    def test_a_usb_packet_without_an_end_does_not_hide_the_next(self):
        """A packet stops anywhere and the line goes idle. After eighteen bits of silence the chip hears the next one."""
        for n in (0, 1):
            rng = random.Random(n); bus = usb.Bus(rng); board = Board(*((None, bus) if n else (bus, None)))
            board.load(n, usb.firmware(), usb.CFG); board.start(n)
            h = both.UsbHost(board.port(n), bus, rng); mcu = usb.Controller(h.chip)
            for packet in (usb.token(usb.OUT, 0, 0), usb.data(usb.DATA0, bytes(range(8)))):
                for cut in range(8, len(usb.cells(packet)) - 3):
                    self.assertEqual(h.setup(0, bytes([cut] * 8)), usb.ACK); mcu.take()
                    h.packet(packet, lambda cells: cells[:cut] + ["J"] * 18)
                    self.assertEqual(h.setup(0, bytes([cut] * 8)), usb.ACK, (n, cut)); self.assertEqual(mcu.take()[1:9], bytes([cut] * 8))
            board.close()


if __name__ == "__main__":
    unittest.main()
