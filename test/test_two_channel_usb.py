"""USB on the two-channel candidate: a complete keyboard, a host port, and both in one chip. Needs Verilator.

Judges: the bus and packets of frame_unit/usb.py behind `Computer`, the `Mouse` device
model, and the USB decoders of sigrok. None of them shares code with the firmware.
"""
import random
import shutil
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.frame_unit import usb  # noqa: E402
from experiments.frame_unit.usb import ACK, BIT, DATA0, DATA1, NAK, STALL  # noqa: E402
from experiments.two_channel import usb_host as host, usb_keyboard as kb  # noqa: E402
from experiments.two_channel.chip import Board  # noqa: E402
from experiments.two_channel.usb_keyboard import MS, Computer, Keyboard, letters  # noqa: E402

FOUND = dict(device=kb.DEVICE, config=kb.CONFIG, names=["Protocol emulator", "Tiny keyboard 1"],
             report=kb.REPORT, endpoint=1, size=8, interval=10)
CLEAR_HALT, SET_HALT = (2, 1, 0, 0x81), (2, 3, 0, 0x81)


def flip(i):
    """Damage: cell i of a packet gets the other level."""
    def damage(s):
        s = list(s); s[i] = {"J": "K", "K": "J"}[s[i]]
        return s
    return damage


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class KeyboardDevice(unittest.TestCase):
    def ready(self, **kw):
        """A keyboard after SET_CONFIGURATION, without the full enumeration."""
        k = Keyboard(**{n: kw.pop(n) for n in ("pace", "patience") if n in kw}); pc = Computer(k, **kw)
        self.addCleanup(pc.close)
        pc.reset()
        self.assertEqual(pc.control(0, kb.ask(0, 5, 9)), b"")
        self.assertEqual(pc.ask(0, 9, 1), b"")
        return k, pc

    def typed(self, pc, n, limit=300):
        """Poll until n reports came."""
        out = []
        for _ in range(limit):
            r = pc.poll()
            if r: out.append(r)
            else: pc.idle(200)
            if len(out) == n: break
        return out

    # ---- a whole session
    def session(self, channel, ppm, jitter):
        k = Keyboard(); pc = Computer(k, channel, seed=5, jitter=jitter, period=BIT * (1_000_000 + ppm) / 1_000_000)
        self.assertEqual(pc.plug_in(93), FOUND)
        self.assertEqual([r[:2] for r in k.seen], [b"\x80\6", b"\0\5"] + [b"\x80\6"] * 6 + [b"\0\t", b"\x21\n", b"\x81\6"])
        k.type("Hello")
        self.assertEqual(letters(self.typed(pc, 10)), "Hello")
        self.assertEqual(pc.ask(0x21, 9, 0x200, 0, 1, data=b"\2"), b""); self.assertEqual(k.leds, 2)   # caps lock
        k.type("USB"); self.assertEqual(letters(self.typed(pc, 6)), "USB")
        self.assertIsNone(pc.poll()); self.assertEqual(pc.answer, NAK)
        self.assertEqual(pc.bus.fights, 0); self.assertLess(max(pc.gaps), 6.5)
        pc.close()

    def test_session_channel_a(self): self.session(0, 0, 0)
    def test_session_channel_b(self): self.session(1, 0, 0)
    def test_session_fast_host(self): self.session(0, -15000, 3)
    def test_session_slow_host(self): self.session(1, 15000, 3)

    # ---- endpoint 1
    def test_toggle_restarts(self):
        """DATA0 comes again after a configuration, a cleared halt, a new interface setting and a reset."""
        k, pc = self.ready()
        for act in (lambda: pc.ask(0, 9, 1), lambda: pc.ask(*CLEAR_HALT), lambda: pc.ask(1, 11, 0, 0),
                    lambda: pc.ask(0x80, 8, 0, 0, 1), None):
            for n in (1, 3):
                for _ in range(n): k.press(4)
                self.assertEqual(len(self.typed(pc, n)), n)
                if act:
                    before, answer = pc.toggle, act()
                    self.assertEqual(pc.toggle, DATA0 if answer == b"" else before)      # a read changes nothing
                else:
                    pc.reset(); pc.control(0, kb.ask(0, 5, 9)); pc.ask(0, 9, 1)
                k.press(5); self.assertEqual(self.typed(pc, 1), [bytes([0, 0, 5, 0, 0, 0, 0, 0])])

    def test_lost_acknowledgement(self):
        """The same packet comes again, also when a control transfer went between."""
        k, pc = self.ready()
        for between in (False, True) * 3:
            k.press(4); k.press(5); pc.idle(3000)
            want = pc.toggle
            for _ in range(3):
                r = pc.get(9, ack=False, endpoint=1)
                self.assertEqual(r, (want, bytes([0, 0, 4, 0, 0, 0, 0, 0])))
                if between: self.assertEqual(pc.ask(0x80, 6, 0x100, 0, 18), kb.DEVICE); pc.idle(3000)
            self.assertEqual([r[2] for r in self.typed(pc, 2)], [4, 5])

    def test_halt(self):
        k, pc = self.ready()
        k.press(4); self.typed(pc, 1)
        self.assertEqual(pc.ask(*SET_HALT), b"")
        k.press(5)
        for _ in range(3): self.assertIsNone(pc.poll()); self.assertEqual(pc.answer, STALL)
        self.assertEqual(pc.ask(0x82, 0, 0, 0x81, 2), b"\1\0")
        self.assertEqual(pc.ask(*CLEAR_HALT), b"")
        self.assertEqual(pc.ask(0x82, 0, 0, 0x81, 2), b"\0\0")
        self.assertEqual([r[2] for r in self.typed(pc, 1)], [5])

    def test_endpoint_1_exists_only_when_configured(self):
        k = Keyboard(); pc = Computer(k); self.addCleanup(pc.close)
        pc.reset(); pc.control(0, kb.ask(0, 5, 9))
        k.press(4); pc.idle(2000)
        self.assertIsNone(pc.get(9, endpoint=1))                 # no reply at all
        pc.ask(0, 9, 1); self.assertEqual(self.typed(pc, 1)[0][2], 4)
        k.press(5); pc.idle(2000); pc.ask(0, 9, 0)
        self.assertIsNone(pc.get(9, endpoint=1))
        self.assertEqual(pc.ask(0x80, 8, 0, 0, 1), b"\0")
        for e in (2, 3, 9): self.assertIsNone(pc.get(9, endpoint=e), e)

    def test_damaged_packets(self):
        """A flipped cell in a token for endpoint 1 gives silence. The report is neither lost nor doubled."""
        k, pc = self.ready()
        n = len(usb.cells(usb.token(usb.IN, 9, 1)))
        for i in range(8, n - 3):
            k.press(4 + i % 26)
            pc.idle(1500)
            self.assertIsNone(pc.get(9, endpoint=1, mutate=flip(i)), i)
            self.assertEqual([r[2] for r in self.typed(pc, 1)], [4 + i % 26], i)

    def send(self, pc, tok, body, bad_token=None, bad_data=None, more=()):
        """A token and its data packet, one of them damaged or with bits added. Returns the reply."""
        pc.packet(usb.token(*tok) + list(more if bad_token == "more" else ()), bad_token if callable(bad_token) else None)
        pc.idle(100)
        r = pc.reply(pc.packet(usb.data(*body) + list(more if bad_data == "more" else ()), bad_data if callable(bad_data) else None))
        pc.idle(100)
        return r and usb.byte(r)

    def test_damaged_setup(self):
        k, pc = self.ready(); request = kb.ask(0x80, 6, 0x100, 0, 18); n = len(k.seen)
        tok, body = (usb.SETUP, 9, 0), (DATA0, request)
        for kind, bits in (("bad_token", usb.token(*tok)), ("bad_data", usb.data(*body))):
            for i in range(8, len(usb.cells(bits)) - 3): self.assertIsNone(self.send(pc, tok, body, **{kind: flip(i)}), (kind, i))
            self.assertIsNone(self.send(pc, tok, body, more=(0, 1, 0, 1), **{kind: "more"}))
        for pid in (DATA1, 0x43, 0xCB): self.assertIsNone(self.send(pc, tok, (pid, request)), pid)
        self.assertEqual(len(k.seen), n)
        pc.packet(usb.token(*tok)); pc.idle(600)                           # only the token arrives, then a retry
        self.assertEqual(self.send(pc, tok, body), ACK)
        self.assertEqual(pc.control(9, request), kb.DEVICE)

    def test_damaged_out(self):
        k, pc = self.ready(); pc.setup(9, kb.ask(0x21, 9, 0x200, 0, 1)); pc.idle(1000)
        tok, body = (usb.OUT, 9, 0), (DATA1, b"\7")
        for kind, bits in (("bad_token", usb.token(*tok)), ("bad_data", usb.data(*body))):
            for i in range(8, len(usb.cells(bits)) - 3): self.assertIsNone(self.send(pc, tok, body, **{kind: flip(i)}), (kind, i))
            self.assertIsNone(self.send(pc, tok, body, more=(0, 1, 0, 1), **{kind: "more"}))
        for pid in (0x43, 0xCB): self.assertIsNone(self.send(pc, tok, (pid, b"\3")), pid)   # one wrong bit in the PID
        self.assertEqual((self.send(pc, tok, (DATA0, b"\3")), k.leds), (ACK, 0))          # an old packet: not taken
        self.assertEqual(self.send(pc, tok, body), ACK); self.assertEqual(pc.until(lambda: pc.get(9)), (DATA1, b""))
        self.assertEqual(k.leds, 7)

    def test_other_addresses(self):
        k, pc = self.ready(); k.press(4); pc.idle(3000); n = len(k.seen)
        for address, end in [(9 ^ 1 << b, 0) for b in range(7)] + [(9, 2), (9, 4), (9, 8), (9, 1)]:
            for kind, data in ((usb.SETUP, (DATA0, kb.ask(0x80, 8, 0, 0, 1))), (usb.OUT, (DATA1, b""))):
                self.assertIsNone(self.send(pc, (kind, address, end), data), (kind, address, end))
            if end != 1: self.assertIsNone(pc.get(address, endpoint=end)); self.assertIsNone(pc.get(address, endpoint=end | 1))
        self.assertEqual(len(k.seen), n); self.assertEqual(len(self.typed(pc, 1)), 1)

    def test_a_report_is_only_for_endpoint_1(self):
        k, pc = self.ready(); k.press(4); pc.idle(3000)
        for _ in range(3): self.assertEqual(pc.get(9), (NAK, b""))
        self.assertEqual(self.typed(pc, 1)[0][2], 4)

    def test_controller_that_writes_slowly(self):
        """A packet is sent when its last byte is there, not before."""
        body = bytes(range(8))

        def controller():
            yield "command", 11
            for tag in (kb.FOR_1, kb.FOR_0):
                for i, b in enumerate(bytes([tag]) + body): yield "rest", 9000; yield "push", b, i == 8, False
            while True: yield "rest", 1000
        k = Keyboard(); k.run = controller; pc = Computer(k); self.addCleanup(pc.close)
        for end in (1, 0):
            replies = []
            while not replies or replies[-1] != (DATA0, body): replies.append(pc.get(0, endpoint=end)); self.assertLess(len(replies), 60)
            self.assertGreater(len(replies), 10); self.assertEqual(set(replies[:-1]), {(NAK, b"")})

    def test_repeated_out_packets(self):
        """The host did not hear our ACK. Its repeat gets an ACK but is not given to the controller."""
        got = []

        def controller():
            while True:
                if (yield "look", 10) >> 3: got.append((yield ("pop",)))
                else: yield "rest", 20
        k = Keyboard(); k.run = controller; pc = Computer(k); self.addCleanup(pc.close)
        for i, (pid, taken) in enumerate(((DATA1, 0), (DATA0, 1), (DATA0, 0), (DATA0, 0), (DATA1, 1), (DATA1, 0), (DATA0, 1))):
            pc.packet(usb.token(usb.OUT, 0, 0)); pc.idle(600)              # a token whose data is lost: harmless
            got.clear()
            self.assertEqual(pc.out(0, pid, bytes([i])), ACK, i); pc.idle(500)
            self.assertEqual(got[:2], [pid, i] if taken else [], i)

    def test_retry_at_once(self):
        """The host heard nothing and asks again without a pause. That token is not an acknowledgement."""
        k, pc = self.ready()
        for key in (4, 5, 6):
            k.press(key); pc.idle(3000)
            # Nothing, or an ACK with extra bits or whole extra bytes
            for more in ((), (0, 1, 0, 1), [0] * 8, [1, 0] * 4, [1] * 8, usb.lsb(ACK, 8) * 2):
                for _ in range(2):
                    r = pc.reply(pc.packet(usb.token(usb.IN, 9, 1))); pc.idle(120)
                    self.assertEqual(r, usb.data(pc.toggle, bytes([0, 0, key, 0, 0, 0, 0, 0])))
                    if more: pc.packet(usb.lsb(ACK, 8) + list(more)); pc.idle(300)
            self.assertEqual([r[2] for r in self.typed(pc, 1)], [key])

    def test_nothing_old_after_an_unread_request(self):
        """The controller is slow. Until it has read a new SETUP, both endpoints answer NAK."""
        k, pc = self.ready(); k.pace = 40_000
        k.press(4); pc.idle(90_000)
        self.assertEqual(pc.setup(9, kb.ask(0x80, 6, 0x100, 0, 18)), ACK)
        self.assertEqual(pc.get(9, endpoint=1), (NAK, b""))
        pc.packet(usb.token(usb.OUT, 9, 0)); pc.idle(400)                  # its data packet is lost
        self.assertEqual((pc.out(9, DATA1, b"x"), pc.bus.fights), (NAK, 0))
        pc.idle(90_000)
        self.assertEqual(pc.get(9, ack=False), (DATA1, kb.DEVICE[:8]))
        self.assertEqual(pc.setup(9, kb.ask(0x80, 8, 0, 0, 1)), ACK)
        self.assertEqual(pc.get(9), (NAK, b""))
        self.assertEqual(pc.until(lambda: pc.get(9)), (DATA1, b"\1"))
        pc.until(lambda: pc.out(9, DATA1, b"")); self.assertEqual(self.typed(pc, 1, 900)[0][2], 4)

    def test_short_answer_of_whole_packets(self):
        """Eight bytes for a longer request end with an empty DATA0 packet."""
        k, pc = self.ready(); k.press(7); self.typed(pc, 1)
        self.assertEqual(pc.ask(0xA1, 1, 0x100, 0, 64), bytes([0, 0, 7, 0, 0, 0, 0, 0]))
        self.assertEqual(pc.ask(0x80, 6, 0x302, 0x409, 255), kb.TEXTS[2])

    def test_refused_requests(self):
        k, pc = self.ready()
        for bad in ((0x80, 6, 0x600, 0, 10), (0x80, 6, 0x3EE, 0, 18), (0xC0, 1, 0, 0, 4), (0x40, 1), (2, 3, 0, 5),
                    (0, 9, 2), (1, 11, 1)):
            self.assertIsNone(pc.ask(*bad), bad)
            k.press(4); self.assertEqual(len(self.typed(pc, 1)), 1)            # endpoint 1 goes on
            self.assertEqual(pc.ask(0x80, 8, 0, 0, 1), b"\1")                  # and the next request works
        self.assertIsNone(pc.ask(0x21, 9, 0x200, 0, 16, data=bytes(16)))       # refused at its first data packet
        self.assertEqual((pc.answer_0, k.leds), (STALL, 0))

    def test_idle_rate_repeats_the_report(self):
        k, pc = self.ready()
        k.press(4); self.typed(pc, 1)
        pc.ask(0x21, 10, 0x100); self.assertEqual(pc.ask(0xA1, 2, 0, 0, 1), b"\1")       # every 4 ms
        start = pc.chip.t; got = self.typed(pc, 2)
        self.assertEqual([r[2] for r in got], [4, 4]); self.assertAlmostEqual((pc.chip.t - start) / MS, 8, delta=1.5)
        # A host that asks less often than that finds one report, not a queue of them. A new key comes next.
        for _ in range(4): pc.idle(10 * MS); self.assertEqual(pc.poll()[2], 4)
        k.press(5); pc.idle(10 * MS); self.assertEqual([pc.poll()[2], pc.poll()[2]], [4, 5])
        # A bus reset ends the repeats and the boot protocol of HID 1.11, 7.2.6.
        pc.ask(0x21, 11, 0); self.assertEqual((pc.ask(0xA1, 3, 0, 0, 1), k.idle_rate), (b"\0", 1))
        pc.reset(); pc.plug_in(7); self.assertEqual((pc.ask(0xA1, 3, 0, 0, 1), pc.ask(0xA1, 2, 0, 0, 1)), (b"\1", b"\0"))

    def storm(self, seed, ppm=0, pace=25):
        """Reports, polls, transfers, half transfers, damage and lost packets in random order."""
        rng = random.Random(seed)
        k, pc = self.ready(seed=seed, period=BIT * (1_000_000 + ppm) / 1_000_000, jitter=2, pace=pace)
        sent, got = [], []

        def report():
            sent.append(bytes([rng.getrandbits(8), 0] + [rng.randrange(1, 100) for _ in range(6)])); k.reports.append(sent[-1])

        def poll(): r = pc.poll(ack=rng.random() < .8); got.extend([r] if r else [])

        def half():
            """The system gives up in the middle of a transfer."""
            pc.until(lambda: pc.setup(9, kb.ask(0x81, 6, 0x2200, 0, 63)))
            for _ in range(rng.randrange(4)): pc.get(9, ack=rng.random() < .5)

        def broken():
            kind, end = rng.choice(((usb.IN, 1), (usb.IN, 0), (usb.OUT, 0), (usb.SETUP, 0)))
            pc.packet(usb.token(kind, 9, end), flip(rng.randrange(8, 30))); pc.idle(1500)
        asks = [((0x80, 6, 0x100, 0, 64), kb.DEVICE), ((0x80, 6, 0x302, 0x409, 255), kb.TEXTS[2]),
                ((0x81, 6, 0x2200, 0, 20), kb.REPORT[:20]), ((0x80, 0, 0, 0, 2), b"\0\0"), ((0x21, 10), b"")]

        def ask(): what, want = rng.choice(asks); self.assertEqual(pc.ask(*what), want)
        pc.between = lambda: poll() if rng.random() < .3 else None      # as the frames of a real host mix them
        for _ in range(130):
            pc.frame()
            rng.choices((report, poll, half, broken, ask), (4, 8, 1, 2, 2))[0]()
            pc.idle(rng.randrange(1500))
        ask()                                             # half a transfer holds reports back until the next SETUP
        got += self.typed(pc, len(sent) - len(got))
        self.assertGreater(len(sent), 15)
        self.assertEqual(got, sent); self.assertEqual(pc.bus.fights, 0)

    def test_storm_1(self): self.storm(1)
    def test_storm_2(self): self.storm(2, 15000)
    def test_storm_3(self): self.storm(3, -15000)
    def test_storm_with_a_slow_controller(self): self.storm(4, pace=4000)

    def test_a_transfer_that_never_ends_does_not_block_reports(self):
        """The last acknowledgement of a request is lost. The host goes on, the chip still holds the packet."""
        k, pc = self.ready(patience=2 * MS)
        self.assertEqual(pc.setup(9, kb.ask(0x21, 10)), ACK); pc.idle(3000)
        self.assertEqual(pc.get(9, ack=False), (DATA1, b""))
        k.press(4); self.assertEqual(len(self.typed(pc, 1)), 1)


def jobs(count, kind=host.IN, body=b"", once=0, first=DATA0, endpoint=2):
    """The same transaction many times, with changing toggles, as bytes for the queue."""
    out = []
    for i in range(count):
        toggle = (first ^ (kb.FLIP if i % 2 else 0)) & 0x88
        empty = host.EMPTY if kind == host.OUT and not body else 0
        out.append([bytes([kind | toggle | once | empty]) + host.token(0, endpoint)] + ([body] if body else []))
    return out


class Feeder:
    """A controller that keeps the queue full, and collects the results after `quiet` clocks."""
    def __init__(self, work, quiet=0): self.work, self.quiet, self.results = list(work), quiet, []

    def run(self):
        part = []
        while True:
            while self.work and (yield "look", 15) + sum(map(len, self.work[0])) <= 64:
                for p in self.work.pop(0):
                    for i, b in enumerate(p): yield "push", b, i == len(p) - 1, False
            if (yield ("time",)) > self.quiet:
                state = yield "look", 10
                while state >> 3:
                    part.append((yield ("pop",)))
                    if state >> 2 & 1: self.results.append(bytes(part)); part = []
                    state = yield "look", 10
            yield "rest", 20


def quick(*a, **kw):
    """A host controller without the long waits of the standard. They have their own tests."""
    return host.Master(*a, **{"waits": (0, 0, 0), **kw})


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class HostPort(unittest.TestCase):
    def connect(self, controller, device, channel=0, reset=6000):
        desk = host.port(controller, device, channel, reset); self.addCleanup(desk.board.close)
        return desk

    def feed(self, work, limit=30, quiet=0, reports=None, **kw):
        """Run transactions against a configured mouse. Returns (results, mouse)."""
        d = host.Mouse(**kw); d.configured, d.setup, d.toggle_out = 1, bytes([0x21, 9, 0, 2, 0, 0, 255, 255]), DATA1
        d.reports = list(reports or [bytes([i] * (i % 9)) for i in range(60)])
        f = Feeder(work, quiet); n = len(work)
        desk = self.connect(f, d)
        host.run(desk, lambda: len(f.results) == n, limit * MS)
        for _ in range(9000): desk.tick()                # the last ACK, and nothing more
        return f.results, d

    def test_reset_and_keep_alive(self):
        f, d = Feeder([[bytes([host.LINE | host.RESET])], [bytes([host.LINE])]]), host.Mouse()
        desk = self.connect(f, d, reset=None)
        for _ in range(55 * MS): desk.tick()
        # USB 2.0 7.1.7.5: at least 50 ms at a root port, also when the crystal is a little fast.
        self.assertEqual(len(d.resets), 1); self.assertTrue(50.4 * MS < d.resets[0] < 50.6 * MS, d.resets)
        self.assertLess(next(t for t in d.keepalives if t > d.reset_end) - d.reset_end, 1000)     # a new frame at once
        for a, b in zip(d.keepalives, d.keepalives[1:]): self.assertAlmostEqual(b - a, MS, delta=10)
        self.assertEqual(([r[0] & 3 for r in f.results], d.problems), ([2, 2], []))

    def test_keep_alive_in_busy_frames(self):
        """Never more than a millisecond apart. A full frame is up to 16 % shorter."""
        body = bytes([255] * 8); found = []
        for gap, ratio in ((2, 1.015), (7.5, 0.985)):
            for n in (0, 3, 6, 8):
                r, d = self.feed(jobs(16) + jobs(16, host.OUT, body[:n], first=DATA1, endpoint=0), gap=lambda: gap, ratio=ratio)
                found += [b - a for a, b in zip(d.keepalives, d.keepalives[1:])]
                self.assertLess(d.keepalives[0], 2 * MS); self.assertEqual(d.problems, [])
        self.assertGreater(len(found), 20)
        self.assertLessEqual(max(found), MS); self.assertGreaterEqual(min(found), 0.84 * MS)

    def enumerate(self, channel, ratio, **kw):
        m, d = quick(every=5000), host.Mouse(ratio, **kw)
        desk = self.connect(m, d, channel)
        host.run(desk, lambda: m.found, 40 * MS)
        self.assertEqual((m.found["names"], m.found["report"], m.found["endpoint"]), (["Mouse"], d.REPORT, 2))
        self.assertEqual((m.found["device"], m.found["config"]), (d.DEVICE, d.CONFIG))
        d.reports = [bytes([i] * (i % 9)) for i in range(20)]; want = list(d.reports)
        m.leds = 5
        host.run(desk, lambda: len(m.reports) == 20, 40 * MS)
        for _ in range(30000): desk.tick()
        self.assertEqual((m.reports, d.sent, d.received), (want, want, [b"\5"]))
        self.assertEqual((d.problems, m.failures), ([], 0))
        return m, d

    def test_enumerate_channel_a(self): self.enumerate(0, 1)
    def test_enumerate_channel_b(self): self.enumerate(1, 1)
    def test_enumerate_fast_device(self): self.enumerate(0, 1.015, jitter=5.7)        # 95 ns, the most a device may have
    def test_enumerate_slow_device(self): self.enumerate(0, 0.985, jitter=5.7)

    def test_plugged_in_late(self):
        m, d = quick(every=5000), host.Mouse(); d.present = False
        desk = self.connect(m, d)
        for _ in range(3 * MS): desk.tick()
        self.assertEqual({r[0] & 3 for r in m.results}, {0}); self.assertGreater(len(m.results), 5)      # both lines low
        self.assertEqual(d.requests, []); d.present = True; d.problems.clear()
        host.run(desk, lambda: m.found, 20 * MS)
        self.assertEqual((m.found["names"], d.problems), (["Mouse"], []))

    def test_reply_window(self):
        """A device may start 7.5 bits late at its plug; hubs and cables add up to 16. After 18 the host must not listen."""
        for gap in (2, 7.5, 12, 16):
            r, d = self.feed(jobs(4), gap=lambda: gap)
            self.assertEqual([x[1:-2] for x in r], d.sent, gap); self.assertEqual(len(d.sent), 4)
        for gap in (18.5, 20, 24):
            r, d = self.feed(jobs(2), gap=lambda: gap)
            self.assertEqual((r, d.sent), ([b"\0"] * 2, []), gap)

    def count(self, kind, answers, work):
        """How often one transaction is tried, and its result."""
        tries = []
        r, d = self.feed(work, fault=lambda k: (tries.append(k), answers(len(tries)))[1] if k == kind else None)
        self.assertEqual(d.problems, [])
        return len(tries), r[0]

    def test_limits(self):
        setup = [[bytes([host.SET | 0x80]) + host.token(0, 0), bytes([0, 9, 1, 0, 0, 0, 0, 0])]]
        for kind, work in (("in", jobs(1)), ("setup", setup)):
            self.assertEqual(self.count(kind, lambda n: "silent", work), (4, b"\0"))
            self.assertEqual(self.count(kind, lambda n: "damage", work), (4, b"\0"))
        self.assertEqual(self.count("in", lambda n: "nak", jobs(1)), (8, bytes([NAK])))
        self.assertEqual(self.count("in", lambda n: "nak", jobs(1, once=host.ONCE)), (1, bytes([NAK])))
        n, r = self.count("in", lambda n: "nak" if n < 8 else None, jobs(1)); self.assertEqual((n, r[0]), (8, DATA0))
        n, r = self.count("in", lambda n: "silent" if n < 4 else None, jobs(1)); self.assertEqual((n, r[0]), (4, DATA0))
        # NAKs, then silence: the old NAK is not the result.
        self.assertEqual(self.count("in", lambda n: "nak" if n < 3 else "silent", jobs(1)), (5, b"\0"))
        # A transaction starts with a new count.
        r, d = self.feed(jobs(3), fault=lambda k, s=[0]: s.append(0) or ("silent" if len(s) % 4 else None))
        self.assertEqual([x[1:-2] for x in r], d.sent[:3])

    def test_stall(self):
        d = host.Mouse(); d.configured, d.halted = 1, True; f = Feeder(jobs(2))
        host.run(self.connect(f, d), lambda: len(f.results) == 2, 5 * MS)
        self.assertEqual(f.results, [bytes([STALL])] * 2)

    def test_repeated_data_is_acknowledged_and_dropped(self):
        """The device did not hear our ACK. It sends the old data again; that must not be a result."""
        lost = []
        def fault(kind):
            if kind == "ack" and len(lost) % 2 == 0: lost.append(1); return "lost"
            if kind == "ack": lost.append(0)
        want = [bytes([i] * 8) for i in range(40)]
        r, d = self.feed(jobs(40), reports=want, fault=fault)
        self.assertEqual([x[1:-2] for x in r], want)
        # No keep-alive is hidden behind an ACK.
        self.assertLessEqual(max(b - a for a, b in zip(d.keepalives, d.keepalives[1:])), MS)
        self.assertEqual(d.problems, []); self.assertGreater(sum(lost), 8)

    def test_one_flipped_bit_in_a_reply(self):
        """Every bit of a data packet in turn, and of every handshake. No damaged packet is a result."""
        class Damage(host.Mouse):
            """Every other reply is wrong in one bit, the next bit each time."""
            def reply(self, t, pid, body=None, damage=False):
                self.turn += 1
                self.rng = types.SimpleNamespace(uniform=lambda a, b: a, randrange=lambda n: self.turn // 2 % n)
                super().reply(t, pid, body, self.turn % 2 == 0)
        for kind in (host.IN, host.OUT):
            d = Damage(); d.configured, d.turn = 1, -1
            d.setup, d.toggle_out = bytes([0x21, 9, 0, 2, 0, 0, 255, 0]), DATA1
            n = 88 if kind == host.IN else 8                      # bits of the packet
            want = [bytes([i, 170, 0, 255, 255, i, 1, 128]) for i in range(n)]; d.reports = list(want)
            f = Feeder(jobs(n) if kind == host.IN else jobs(n, host.OUT, b"abc", first=DATA1, endpoint=0))
            host.run(self.connect(f, d), lambda: len(f.results) == n, 60 * MS)
            if kind == host.IN: self.assertEqual([x[1:-2] for x in f.results], want)
            else: self.assertEqual((f.results, d.writing), ([bytes([ACK])] * n, b"abc" * n))
            self.assertEqual(d.problems, []); self.assertGreaterEqual(d.turn, 2 * n - 1)
            self.assertLessEqual(max(b - a for a, b in zip(d.keepalives, d.keepalives[1:])), MS)

    def test_extra_bits_after_a_reply(self):
        """A handshake or data packet with more bits or bytes is not a reply, although its first bytes are right."""
        class Long(host.Mouse):
            def reply(self, t, pid, body=None, damage=False):
                self.count += 1; self.gap = lambda: 3
                super().reply(t, pid, body)
                if self.count > self.wrong_ones: return
                self.states = usb.cells((usb.lsb(pid, 8) if body is None else usb.data(pid, body)) + list(self.more))
                self.edges = [self.start + 40 * (k + 1) for k in range(len(self.states))]
        out = jobs(1, host.OUT, b"abc", first=DATA1, endpoint=0)
        # Bits, one byte of several kinds, and a second handshake or more behind the first one
        for more in ([0, 1, 0, 1], [0] * 8, [1, 0] * 4, [1] * 8, usb.lsb(ACK, 8), usb.lsb(NAK, 8) * 3):
            # Asked for data: it came, or a NAK or a STALL. Sent data: an ACK came, or a NAK.
            for work, reports, halted, fault in ((jobs(1), [b"xyz"], False, None), (jobs(1), [], False, None),
                                                 (jobs(1), [], True, None), (out, [], False, None), (out, [], False, "nak")):
                for wrong_ones in (1, 3, 9) if reports or work is out and not fault else (9,):
                    d = Long(fault=lambda kind: fault); d.more, d.count, d.wrong_ones = more, 0, wrong_ones
                    d.configured, d.reports, d.halted = 1, list(reports), halted
                    d.setup, d.toggle_out = bytes([0x21, 9, 0, 2, 0, 0, 255, 0]), DATA1
                    f = Feeder(work); desk = self.connect(f, d)
                    for _ in range(60000): desk.tick()
                    good = wrong_ones < 4
                    self.assertEqual(d.count, wrong_ones + 1 if good else 4, more)
                    self.assertEqual([r[:1] for r in f.results], [bytes([(DATA0 if d.sent else ACK) if good else 0])], more)
                    self.assertEqual(d.problems, [], more)
                    self.assertLessEqual(max(b - a for a, b in zip(d.keepalives, d.keepalives[1:] + [desk.t])), MS)

    def test_slow_controller_loses_nothing(self):
        """Nobody reads for five milliseconds. The host stops asking when half the queue is full, and goes on later."""
        r, d = self.feed(jobs(20), quiet=5 * MS)
        self.assertEqual([x[1:-2] for x in r], [bytes([i] * (i % 9)) for i in range(20)])
        self.assertAlmostEqual(max(b - a for a, b in zip(d.keepalives, d.keepalives[1:])), MS, delta=10); self.assertEqual(d.problems, [])

    def test_nothing_starts_before_all_bytes_are_there(self):
        class Slow(Feeder):
            def run(self):
                for p in self.work:
                    for i, b in enumerate(p):
                        for _ in range(7): yield "rest", 1000
                        yield "push", b, i == len(p) - 1, False
                self.work = []
                yield from Feeder.run(self)
        d = host.Mouse()
        f = Slow([bytes([host.SET | 0x80]) + host.token(0, 0), bytes([0, 9, 1, 0, 0, 0, 0, 0])] + jobs(1, endpoint=0, first=DATA1)[0])
        host.run(self.connect(f, d), lambda: len(f.results) == 2, 10 * MS)
        self.assertEqual((f.results[0], f.results[1][:-2], d.problems, d.configured), (bytes([ACK]), bytes([DATA1]), [], 1))

    def faults(self, seed, chance):
        """Random NAKs, silence, damage and lost acknowledgements on both sides of every transaction."""
        rng = random.Random(seed); d = None

        def fault(kind):
            # A lost end of SET_ADDRESS needs a new reset. That has its own test.
            if rng.random() > chance or kind == "ack" and d.setup[:2] == b"\0\5": return None
            return rng.choice(("nak", "silent", "lost", "damage"))
        m, d = quick(every=3000), host.Mouse(rng.uniform(.985, 1.015), fault, seed=seed)
        desk = self.connect(m, d)
        host.run(desk, lambda: m.found, 60 * MS)
        self.assertEqual((m.found["names"], m.found["report"]), (["Mouse"], d.REPORT))
        want = [rng.randbytes(rng.randrange(9)) for _ in range(30)]; d.reports = list(want)
        host.run(desk, lambda: len(m.reports) == 30, 60 * MS)
        self.assertEqual((m.reports, d.problems), (want, []))

    def test_faults_1(self): self.faults(1, .15)
    def test_faults_2(self): self.faults(2, .25)
    def test_faults_3(self): self.faults(3, .3)

    def test_lost_end_of_set_address(self):
        """The device keeps address 0. The host finds silence, resets the bus and begins again."""
        once = []

        def fault(kind):
            if kind == "ack" and d.setup[:2] == b"\0\5" and not once: once.append(1); return "lost"
        m, d = quick(), host.Mouse(fault=fault)
        host.run(self.connect(m, d), lambda: m.found, 40 * MS)
        self.assertEqual((m.failures, m.found["names"], d.problems), (1, ["Mouse"], []))

    def test_a_device_that_needs_all_its_time(self):
        """It hears nothing for 10 ms after a reset and for 2 ms after SET_ADDRESS, as USB 2.0 allows."""
        self.assertEqual(host.Master().waits, (100 * MS, 10 * MS, 2 * MS))
        slow, late = 10 * MS - 100, 2 * MS - 100
        for waits, pauses, failures in ((host.Master().waits[1:], (slow, late), 0),
                                        ((0, 2 * MS), (slow, 0), 3), ((0, 0), (0, late), 3)):      # both waits are needed
            m, d = host.Master(waits=(0, *waits)), host.Mouse(pauses=pauses)
            desk = self.connect(m, d)
            host.run(desk, lambda: m.found or m.failures == 3, 60 * MS)
            self.assertEqual((m.failures, bool(m.found)), (failures, not failures), pauses)
            if m.found: self.assertEqual((m.found["names"], d.problems, len(d.resets)), (["Mouse"], [], 2))

    def test_the_plug_has_time_to_settle(self):
        """The first reset comes after the first wait, and only if the device is still there."""
        class Watched(host.Master):
            resets = 0

            def line(self, reset=False):
                self.resets += reset
                return (yield from super().line(reset))
        m, d = Watched(every=5000, waits=(5 * MS, 0, 0)), host.Mouse(); d.present = False
        desk = self.connect(m, d)
        # It bounces: gone for a short time at the end of the wait starts the wait again.
        for present, time in ((False, 2 * MS), (True, 4 * MS), (False, 4 * MS), (True, 4 * MS), (False, MS // 5), (True, 3 * MS), (False, MS)):
            d.present = present
            for _ in range(time): desk.tick()
        self.assertEqual(m.resets, 0)
        d.present = True; self.assertTrue(5 * MS < host.run(desk, lambda: m.resets, 20 * MS) < 6 * MS)
        d.present = False                              # gone during the reset: not found, and no crash
        host.run(desk, lambda: m.failures, 5 * MS)
        d.present = True; host.run(desk, lambda: m.found, 20 * MS)

    def test_a_cut_packet_that_looks_good(self):
        """Two zero bytes behind DATA0 are a good empty packet. The device still sends, so there is no ACK."""
        class Cut(host.Mouse):
            def __call__(self, t, drive):
                level = super().__call__(t, drive)
                if self.sending and self.sent == [] and not self.hit and self.cell >= 32: self.hit = t
                return 0 if self.hit and t < self.hit + self.length else level
        for zeros in (6, 8):
            for length in (50, 70, 90):
                d = Cut(gap=lambda: 3); d.hit, d.length, d.configured = 0, length, 1
                d.reports = [bytes(zeros), b"next"]; f = Feeder(jobs(2))
                host.run(self.connect(f, d), lambda: len(f.results) == 2, 5 * MS)
                self.assertTrue(d.hit); self.assertEqual([x[1:-2] for x in f.results], [bytes(zeros), b"next"], length)

    def test_time_after_a_damaged_packet(self):
        """The device may still send, or wait for our ACK. USB 2.0 8.7.3: leave it 16 quiet bits."""
        class Hurt(host.Mouse):
            """The line is low, or has the other level, for `length` clocks from cell `at` of the first reply."""
            hit = 0; next = None

            def __call__(self, t, drive):
                level = super().__call__(t, drive)
                mine = self.sending and t >= self.start
                if mine and not self.hit and self.cell >= self.at: self.hit = t
                if self.hit and self.next is None:
                    if drive[1] & 3: self.next = t
                    elif mine: self.end = t
                return level if not self.hit or t >= self.hit + self.length else 0 if self.low else level ^ 3
        hurt = 0
        for body in (bytes(8), bytes(range(1, 9)), b"\xff" * 8):
            for low, length, places in ((1, 80, range(4, 100, 12)), (1, 40, range(4, 100, 12)), (0, 40, range(9, 96, 8))):
                for at in places:
                    asked = []; d = Hurt(.985, gap=lambda: 6, fault=lambda kind: asked.append(kind)); d.at, d.length, d.low, d.configured = at, length, low, 1
                    d.reports = [body, b"next"]; f = Feeder(jobs(2)); case = (body, low, length, at)
                    desk = self.connect(f, d); host.run(desk, lambda: len(f.results) == 2, 5 * MS); desk.board.close()
                    self.assertEqual(([x[1:-2] for x in f.results], d.problems), ([body, b"next"], []), case)
                    if asked.count("in") == 2: continue                       # all bits were still right
                    hurt += 1; self.assertGreater(d.next - d.end, 16 * 40, case)
        self.assertGreater(hurt, 60)
        # The same for the handshake after our own data. The next token must not meet the rest of it.
        for low, length, places in ((1, 80, range(1, 19, 2)), (1, 40, range(2, 19, 2)), (0, 40, range(1, 16, 2))):
            for at in places:
                d = Hurt(.985, gap=lambda: 7.5); d.at, d.length, d.low, d.configured = at, length, low, 1
                d.setup, d.toggle_out = bytes([0x21, 9, 0, 2, 0, 0, 255, 0]), DATA1
                f = Feeder(jobs(17, host.OUT, b"\xff" * 8, first=DATA1, endpoint=0)); case = (low, length, at)
                desk = self.connect(f, d); host.run(desk, lambda: len(f.results) == 17, 5 * MS); desk.board.close()
                self.assertEqual((f.results, d.writing, d.problems), ([bytes([ACK])] * 17, b"\xff" * 136, []), case)
                self.assertGreater(d.next, d.end, case)
                self.assertLessEqual(max(b - a for a, b in zip(d.keepalives, d.keepalives[1:])), MS)

    def test_a_slow_device_has_five_seconds(self):
        """NAK for 110 ms is allowed. After `patience` the host resets the bus and begins again."""
        self.assertEqual(host.Master().patience, 5000 * MS)
        late = lambda t: lambda kind: "nak" if desk.t < t else None
        m, d = quick(), host.Mouse(fault=late(110 * MS)); desk = self.connect(m, d)
        host.run(desk, lambda: m.found, 130 * MS); self.assertEqual((m.failures, len(d.resets), d.problems), (0, 2, []))
        m, d = quick(patience=3 * MS), host.Mouse(fault=late(8 * MS)); desk = self.connect(m, d)
        host.run(desk, lambda: m.found, 30 * MS); self.assertEqual((m.failures, len(d.resets), d.problems), (1, 3, []))

    def test_a_mouse_may_refuse_set_idle(self):
        m, d = quick(), host.Mouse(idle=False)
        host.run(self.connect(m, d), lambda: m.found, 40 * MS)
        self.assertEqual((m.found["names"], d.problems, m.failures), (["Mouse"], [], 0))
        self.assertIn(b"\x21\x0a", [r[:2] for r in d.requests])

    def test_a_device_it_cannot_use(self):
        """Something that is no keyboard or mouse, or has broken descriptors, is left alone until it is unplugged."""
        good = host.Mouse.CONFIG
        for at, value in ((14, 8), (9, 0), (9, 200), (29, 2), (28, 4), (2, 20), (0, 8)):
            m, d = quick(every=5000), host.Mouse(); desk = self.connect(m, d)
            d.CONFIG = good[:at] + bytes([value]) + good[at + 1:]
            host.run(desk, lambda: m.failures, 40 * MS); n = len(d.requests)
            for _ in range(3 * MS): desk.tick()
            self.assertEqual((m.found, m.failures, len(d.requests), d.problems), (None, 1, n, []), (at, value))
            d.present = False
            for _ in range(2 * MS): desk.tick()
            d.CONFIG, d.present = good, True; d.power(); host.run(desk, lambda: m.found, 40 * MS)
            self.assertEqual((m.failures, m.found["names"]), (1, ["Mouse"]))

    def test_a_halted_endpoint(self):
        """The host clears the halt. Both sides begin again with DATA0."""
        m, d = quick(every=5000), host.Mouse(); desk = self.connect(m, d); d.reports = [b"one"]
        host.run(desk, lambda: m.reports and not d.reports, 40 * MS); d.halted, d.reports = True, [b"two", b"three"]
        host.run(desk, lambda: len(m.reports) == 3, 10 * MS)
        self.assertEqual((m.reports, d.halted, d.problems, m.failures), ([b"one", b"two", b"three"], False, [], 0))

    def test_unplugged_and_plugged_in_again(self):
        """While it is polled, and during a request. The controller finds the next device by itself."""
        m, d = quick(every=5000), host.Mouse(); desk = self.connect(m, d)
        for leds in (None, 3):
            host.run(desk, lambda: m.found, 40 * MS)
            d.present, m.leds = False, leds; host.run(desk, lambda: not m.found, 10 * MS)
            for _ in range(2 * MS): desk.tick()
            self.assertIsNone(m.found); d.present = True; d.power(); d.problems.clear()
        host.run(desk, lambda: m.found, 40 * MS); d.reports = [b"new"]
        host.run(desk, lambda: m.reports, 5 * MS); self.assertEqual((m.reports, d.problems, m.failures), ([b"new"], [], 2))

    def test_two_hosts_in_one_chip(self):
        masters, mice = [quick(5), quick(6)], [host.Mouse(.99, seed=1), host.Mouse(1.01, seed=2)]
        board = Board(*mice); self.addCleanup(board.close)
        for n in (0, 1): board.load(n, host.firmware(6000), usb.CFG)
        board.start()
        desk = kb.Desk(board, {n: m.run() for n, m in enumerate(masters)})
        for n, d in enumerate(mice): d.reports = [bytes([n, i]) for i in range(6)]
        host.run(desk, lambda: all(len(m.reports) == 6 for m in masters), 60 * MS)
        for n in (0, 1):
            self.assertEqual(masters[n].reports, [bytes([n, i]) for i in range(6)])
            self.assertEqual((mice[n].problems, mice[n].address), ([], 5 + n))


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Itself(unittest.TestCase):
    """Channel A is the host, channel B is the keyboard, wired pin to pin."""
    def session(self, desk, wire, master, keyboard):
        host.run(desk, lambda: master.found, 40 * MS)
        self.assertEqual(master.found, FOUND)
        keyboard.type("Hello"); master.leds = 1
        host.run(desk, lambda: len(master.reports) == 10, 40 * MS)
        self.assertEqual((letters(master.reports), keyboard.leds, wire.fights), ("Hello", 1, 0))

    def one_chip(self, side):
        m, k = quick(), Keyboard(); desk, wire = host.itself(m, k, host=side)
        self.addCleanup(desk.board.close); self.session(desk, wire, m, k)
        for _ in range(MS // 10): desk.tick()            # the last ACK
        return m, wire

    def test_one_chip(self): self.one_chip(0)
    def test_one_chip_the_other_way(self): self.one_chip(1)

    def two_chips(self, ratio):
        m, k = quick(), Keyboard(); two = host.Two(m, k, ratio)
        for d in (two.a, two.b): self.addCleanup(d.board.close)
        self.session(two, two.wire, m, k)

    def test_two_chips_fast_keyboard(self): self.two_chips(1.015)
    def test_two_chips_slow_keyboard(self): self.two_chips(0.985)

    def noisy(self, seed, spacing=(3000, 40000)):
        """Short disturbances hit packets in both directions. Every key arrives, once and in order."""
        rng, hit = random.Random(seed), {"at": 100_000, "end": 0, "n": 0, "live": 0}

        def noise(t, level):
            if t >= hit["at"]:
                hit.update(at=t + rng.randrange(*spacing), end=t + rng.randrange(5, 100), level=rng.randrange(3), n=hit["n"] + 1,
                           live=hit["live"] + any(oe & 3 for _, oe in wire.ends))
            return hit["level"] if t < hit["end"] else level
        m, k = quick(every=6000), Keyboard(patience=2 * MS)
        desk, wire = host.itself(m, k, noise=noise); self.addCleanup(desk.board.close)
        host.run(desk, lambda: m.found, 90 * MS)
        self.assertEqual(m.found, FOUND)
        k.type("Noise"); host.run(desk, lambda: len(m.reports) >= 10, 60 * MS)
        for _ in range(MS): desk.tick()
        self.assertEqual(letters(m.reports), "Noise"); self.assertEqual((len(m.reports), wire.fights), (10, 0))
        self.assertGreater(hit["live"], 10)

    def test_noise_1(self): self.noisy(1)
    def test_noise_2(self): self.noisy(2)
    def test_heavy_noise(self): self.noisy(3, (1000, 9000))

    def test_sigrok_reads_the_same(self):
        """The recorded wire, read by the USB decoders of sigrok."""
        from experiments.two_channel.third_party import decode, fetch
        try: fetch("sigrok")
        except OSError as e: self.skipTest(f"no network: {e}")
        m, wire = self.one_chip(0)
        r = decode("usb_signalling+usb_packet+usb_request", 60e6,
                   {"dp": bytes(x & 1 for x in wire.log), "dm": bytes(x >> 1 for x in wire.log)}, {"signalling": "low-speed"})
        self.assertEqual(r.warnings(), [])
        reads = r.texts("usb_request", "request-setup-read"); keys = r.texts("usb_request", "request-bulk-read")
        spaced = lambda b: "".join(f" {x:02X}" for x in b)
        for body in (kb.DEVICE, kb.CONFIG, kb.REPORT, *kb.TEXTS):
            self.assertTrue(any(f"[{spaced(body)} ] : ACK" in x for x in reads), body)
        self.assertEqual(keys, [f"BULK in: [{spaced(x)} ] : ACK" for x in m.reports])
        self.assertIn("SETUP out: [ 21 09 00 02 00 00 01 00 ][ 01 ] : ACK", r.texts("usb_request", "request-setup-write"))
        self.assertEqual(len(r.texts("usb_signalling", "reset")), 2)
        self.assertGreaterEqual(len(r.texts("usb_signalling", "keep-alive")), len(wire.log) // MS - 1)


if __name__ == "__main__":
    unittest.main()
