"""Tests of what the third round of attacks on the two-channel chip found. Needs Verilator.

Frames that a program sends in unusual ways, a receiver that its own send covers, frames that
find no room. A CAN node and a CAN monitor that start late, hear a pulse in the end of a frame,
have a slow reader or a wrong bit rate. A USB device that answers twice or not at all.
"""
import random
import shutil
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "test"))
sys.path.insert(0, str(ROOT))

from experiments.frame_unit import ethernet, usb  # noqa: E402
from experiments.two_channel import bridge, can, streams_uart, usb_host  # noqa: E402
from experiments.two_channel.chip import Asm, Board, config  # noqa: E402
from experiments.two_channel.usb_keyboard import MS  # noqa: E402
from test_two_channel_faults import HALF, play, read, usb_like  # noqa: E402

needs_tools = unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
BIT = 60                      # 1 Mbit/s


def one(n, line): return (None, line) if n else (line, None)


def packet(body): return usb.cells([b >> k & 1 for b in body for k in range(8)])


# -------------------------------------------------------------------- sending
@needs_tools
class Send(unittest.TestCase):
    HELD = config(3, manchester=1, split=1, stream=1, hold=1, count=7, sync=0xD5, a=(32, 0xEDB88320, 0xDEBB20E3))

    def sent(self, line):
        """The bodies of all Ethernet frames on the line that have a right CRC."""
        while line.log[-1] is not None: line.log.pop()
        out = []
        for f in ethernet.decode(line.log):
            if f[0] == "pulse": continue
            raw = f[0][8:]; self.assertEqual(zlib.crc32(raw[:-4]).to_bytes(4, "little"), raw[-4:]); out.append(raw[:-4])
        return out

    def test_forget_inside_a_send(self):
        """It does nothing, so a resend repeats the whole frame."""
        body = bytes(range(0x10, 0x20))
        for n in (0, 1):
            for at in (0, 100, 500, 576, 816, 1100):
                a = Asm(); a.label("w"); a.event("tx_ready", 1, 4095, "w"); a.frame(send=True, payload=True, crc=1); a.wait(at); a.frame("tx_commit")
                for k in ("one", "two"):
                    a.label(k); a.event("tx_busy", 0, 4095, k); a.wait(200)
                    if k == "one": a.frame("tx_rewind"); a.frame(send=True, payload=True, crc=1)
                a.frame("tx_commit"); a.halt()
                line = ethernet.Line(); b = Board(*one(n, line)); b.load(n, a.build(), self.HELD); b.start(n); p = b.port(n)
                for i, x in enumerate(body): p.push(x, last=i == 15)
                for _ in range(4000): b.tick()
                self.assertEqual((self.sent(line), p.tx_count()), ([body] * 2, 0), at); b.close()

    def test_event_7_counts_what_was_not_sent(self):
        """A program that sends on event 7 sends a kept frame once, and not an empty one after it."""
        a = Asm(); a.label("top"); a.event("tx_level", 1, 4095, "top"); a.frame(send=True, payload=True, crc=1)
        a.label("b"); a.event("tx_busy", 0, 4095, "b"); a.goto("top")
        for n in (0, 1):
            line = ethernet.Line(); b = Board(*one(n, line)); b.load(n, a.build(), self.HELD); b.start(n); p = b.port(n)
            for i in range(10): p.push(i, last=i == 9)
            for _ in range(4000): b.tick()
            self.assertEqual((self.sent(line), p.event("tx_level"), p.tx_count()), ([bytes(range(10))], 0, 10)); b.close()

    def test_the_first_byte_stays_out_of_the_crc(self):
        """Wherever it comes from: the program word or the queue."""
        body = b"\xc3Hello"
        for n in (0, 1):
            for head in (True, False):
                a = Asm(); a.label("w"); a.event("tx_ready", 1, 4095, "w")
                a.frame(send=True, head=body[0] if head else None, payload=True, crc=1); a.halt(); log = []

                def line(t, drive): log.append(drive[0] & 3 if drive[1] & 3 == 3 else None); return 2
                b = Board(*one(n, line)); b.load(n, a.build(), usb_like(20)); b.start(n)
                for i, x in enumerate(body[1:] if head else body): b.port(n).push(x, last=i == len(body) - 1 - head)
                for _ in range(6000): b.tick()
                self.assertEqual(usb.decode(log)[1], usb.data(body[0], body[1:]), (n, head)); b.close()

    def test_manchester_code_ends_after_a_stuffed_bit(self):
        """A frame that ends with six ones gets a zero before its end, with both idle levels."""
        half = 6
        for idle in (0, 1):
            for body in (b"\x35\x3f", b"\x35\xfc", b"\x35\xf5"):
                a = Asm(); a.label("w"); a.event("tx_ready", 1, 4095, "w"); a.frame(send=True, payload=True); a.halt()
                r = Asm(); r.label("w"); r.event("rx_done", 1, 4095, "w"); r.frame("commit"); r.halt(); log, wire = [], [0]

                def line(t, drive):
                    if drive[1] & 3 == 3: log.append(drive[0] & 3)
                    wire[0] = log[-1] & 1 if drive[1] & 3 == 3 else 0
                    return drive[0] & drive[1] & 3
                cfg = config(half, manchester=1, stuff=1, idle=idle, count=3, sync=0xD5)
                b = Board(line, lambda t, drive: wire[0]); b.load(0, a.build(), cfg); b.load(1, r.build(), cfg); b.start(0)
                for i, x in enumerate(body): b.port(0).push(x, last=i == len(body) - 1)
                for _ in range(2500): b.tick()
                want, ones = [], 0
                for c in [x >> k & 1 for x in b"\x55\x55\x55\xd5" + body for k in range(8)]:
                    want.append(c); ones = ones + 1 if c else 0
                    if ones == 6: want.append(0); ones = 0
                self.assertEqual(want[-7:] == [1] * 6 + [0], body == b"\x35\xfc")
                line = [v for c in want for v in (1 + c, 2 - c) for _ in range(half)] + [1] * (6 * half)      # low, high for a one
                self.assertEqual(bytes(log), bytes(line), (idle, body)); self.assertEqual(read(b.port(1)), [(body, False)]); b.close()


# ------------------------------------------------------------------ receiving
@needs_tools
class Receive(unittest.TestCase):
    BODY = b"\x11\x22\x33\xff\xff\xff\xff\xff\xff\x44\x55\x66"

    def test_an_own_send_spoils_the_frame(self):
        """The unit cannot hear while it drives the same pins. The frame that it covers is bad, whether
        the other side goes on or not."""
        states = packet(self.BODY)
        for n in (0, 1):
            for goes_on in (True, False):
                for at in range(10, 80, 3):
                    def write(a):
                        a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(2 * HALF * at + 7); a.frame(send=True, head=0x5A)
                        a.label("e"); a.event("rx_done", 1, 4095, "e"); a.frame("commit"); a.halt()
                    port, _ = play(n, write, states if goes_on else states[:at + 9], tail=2 * HALF * 60, skip=0)
                    frames, error = read(port), port.event("rx_err"); port.close()
                    self.assertEqual((error, [bad for _, bad in frames][:1]), (1, [True]), (n, goes_on, at))

    def test_a_short_frame_does_not_show_an_older_one(self):
        """MATCH sees zeros for the bytes that the last frame did not have."""
        for n in (0, 1):
            for size in range(4):
                def write(a):
                    a.set(0x70, 0, 0x70)
                    for k in range(2): a.label(k); a.event("rx_done", 1, 4095, k); a.frame("drop", "ack")
                    for k in range(3): a.match(k, 0, f"n{k}"); a.set(0x10 << k, 0x10 << k, 0x70); a.label(f"n{k}")
                    a.halt()
                port, _ = play(n, write, packet(b"\x11\x12\x13\x14") + ["J"] * 20 + packet(b"\x21\x22\x23"[:size]) + ["J"] * 30)
                self.assertEqual(port.drive[0] >> 4 & 7, 7 >> size << size, (n, size)); port.close()

    def test_a_frame_without_room_leaves_a_mark(self):
        """Stream mode. The next frame that finds room carries the bad bit on a byte that is not its last one."""
        for n in (0, 1):
            rng = random.Random(n); line = ethernet.Line(); b = Board(*one(n, line)); b.load(n, ethernet.firmware(), ethernet.CFG); b.start(n); p = b.port(n)
            bodies = [ethernet.frame(rng, 60) for _ in range(5)]; t = b.t * ethernet.NS + 500; ends = []
            for x in bodies: t = line.send(t, ethernet.wire(x)) + 9600; ends.append(t - 9600)
            got, part = [], []
            while b.t * ethernet.NS < t + 60000:
                if ends[0] < b.t * ethernet.NS < ends[2] + 5000 or not p.rx_count(): b.tick(); continue     # frames 1 and 2 find a full queue
                bad = p.look(10) >> 1 & 1; x, last = p.pop(); part.append((x, last, bad))
                if last: got.append(part); part = []
            whole = [ethernet.wire(x)[8:] for x in bodies]; take = [0, 3, 4]
            first = len(got[0]) - 64                    # the host was away for a while, so frame 1 may have left its end
            self.assertEqual([bytes(x[0] for x in f) for f in got if len(f) == 64], [whole[k] for k in take]); self.assertEqual(first, 0)
            self.assertEqual([[i for i, x in enumerate(f) if x[2]] for f in got if len(f) == 64], [[], [0], []], n); b.close()

    def after_a_miss(self, n, bodies, **kw):
        """The first frame finds the queue full of given bytes. Then the program empties it. All (byte, last, bad bit) that follow."""
        def write(a):
            a.loop(64, "full"); a.give(None, "value", 1, last=True); a.label("full")
            a.label("one"); a.event("rx_done", 1, 4095, "one"); a.frame("drop", "ack")
            a.loop(64, "empty"); a.take(0, received=True); a.label("empty")
            a.label("next"); a.event("rx_done", 1, 4095, "next"); a.frame("commit", "ack"); a.goto("next")
        port, _ = play(n, write, sum((packet(x) + ["J"] * 20 for x in [self.BODY, *bodies]), []), **kw); got = []
        while port.rx_count(): bad = port.look(10) >> 1 & 1; got.append((*port.pop(), bad))
        port.close(); return got

    def test_keep_mode_has_no_marks(self):
        """The program of the chip saw the frame that found no room, and dropped it."""
        for n in (0, 1):
            got = self.after_a_miss(n, [self.BODY])
            self.assertEqual((bytes(x for x, _, _ in got), [bad for _, last, bad in got if not last]), (self.BODY, [0] * 11), n)

    def test_the_mark_waits_for_a_byte_that_can_carry_it(self):
        """The bad bit on the last byte of a frame speaks of that frame. So a frame of one byte does not use up the mark."""
        for n in (0, 1):
            for ones in range(3):
                got = self.after_a_miss(n, [b"\x55"] * ones + [self.BODY] * 2, stream=1)
                self.assertEqual(bytes(x for x, _, _ in got), b"\x55" * ones + self.BODY * 2)
                self.assertEqual([k for k, (_, last, bad) in enumerate(got) if bad and not last], [ones], (n, ones))

    def test_a_give_before_the_first_byte_of_every_frame(self):
        """In both modes a given byte finds its place between the frames, also when the next frame has begun."""
        for n in (0, 1):
            for stream in (0, 1):
                def write(a):
                    for k in range(3):
                        a.label(k); a.event("in_frame", 1, 4095, k); a.give(f"n{k}", "value", 0xE0 + k, last=True); a.label(f"n{k}")
                        a.label(f"e{k}"); a.event("rx_done", 1, 4095, f"e{k}"); a.frame("commit", "ack")
                    a.halt()
                bodies = [self.BODY[k:] for k in range(3)]
                port, _ = play(n, write, sum((packet(x) + ["J"] * 20 for x in bodies), []), stream=stream)
                self.assertEqual([x for x, _ in read(port)], [y for k, x in enumerate(bodies) for y in (bytes([0xE0 + k]), x)], (n, stream)); port.close()

    def test_a_give_after_a_drop_inside_a_frame(self):
        """In keep mode the dropped frame leaves the queue at once, so a given byte need not wait for its end."""
        for n in (0, 1):
            for at in range(20, 90, 7):
                def write(a):
                    a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(2 * HALF * at + 7); a.frame("drop")
                    a.give("no", "value", 0xEE, last=True); a.label("no")
                    a.label("e"); a.event("rx_done", 1, 4095, "e"); a.frame("drop", "ack"); a.halt()
                port, _ = play(n, write, packet(self.BODY) + ["J"] * 30)
                self.assertEqual([x for x, _ in read(port)], [b"\xee"], (n, at)); port.close()

    def test_a_drop_in_stream_mode_does_nothing(self):
        """The host has the first bytes already. A give after such a drop still waits for the end of the frame."""
        for n in (0, 1):
            for at in range(4, 90, 7):
                def write(a):
                    a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(2 * HALF * at); a.frame("drop")
                    a.give(None, "value", 0xEE, last=True); a.halt()
                port, _ = play(n, write, packet(self.BODY) + ["J"] * 30, stream=1)
                got = [x for x, _ in read(port)]; port.close()
                self.assertEqual(got, [b"\xee", self.BODY] if got[0] == b"\xee" else [self.BODY, b"\xee"], (n, at))
                self.assertEqual(got[0] == b"\xee", at < 12, (n, at))

    def test_a_frame_that_lost_bytes_leaves_no_mark(self):
        """Its end found room and is bad, so the host knows already. The next frame is a clean one."""
        for n in (0, 1):
            rng = random.Random(n); line = ethernet.Line(); b = Board(*one(n, line)); b.load(n, ethernet.firmware(), ethernet.CFG); b.start(n); p = b.port(n)
            long, short = ethernet.frame(rng, 90), ethernet.frame(rng, 60); t = b.t * ethernet.NS + 500; got = []
            for x in (long, short):
                t = line.send(t, ethernet.wire(x)) + 9600; part = []
                while b.t * ethernet.NS < t - 9600 + 2000: b.tick()
                while p.rx_count(): bad = p.look(10) >> 1 & 1; part.append((*p.pop(), bad))
                got.append(part)
            self.assertEqual([len(f) for f in got], [64, 64])
            self.assertEqual([[i for i, x in enumerate(f) if x[2]] for f in got], [[63], []], n)
            self.assertEqual(bytes(x[0] for x in got[1]), ethernet.wire(short)[8:]); b.close()


# ------------------------------------------------------------------------ CAN
class Late(can.Bus):
    """A bus with a loop delay on which `ear` changes what the chip alone hears."""
    def __init__(self, nodes, delay=0, ear=None):
        super().__init__(nodes, delay); self.ear = ear

    def line(self, key):
        inner = super().line(key)
        return lambda t, drive: (self.ear(t, inner(t, drive) >> 2) << 2) if self.ear else inner(t, drive)


def frames(count, size=1, first=0x100): return [(first + k, False, False, size, bytes([k] * size)) for k in range(count)]


@needs_tools
class Can(unittest.TestCase):
    def test_a_pulse_in_the_end_of_a_frame(self):
        """One short pulse on every second clock from the sixth end bit into the gap, heard by the chip alone. The frame
        comes once: the program and the unit judge the sixth bit together. (Real nodes may take a frame twice too, if
        somebody objects in the seventh.)"""
        for n, delay in ((0, 12), (1, 20)):
            places = range(8 * BIT + 30, 12 * BIT, 2); want = frames(len(places))
            size = {k: len(can.stuffed(can.frame_bits(*f))) for k, f in enumerate(want)}
            sender = can.Node(BIT, delay=delay); bus = None; now, quiet, start, done = 0, 0, None, set()

            def ear(t, level):
                nonlocal now, quiet, start
                if start is None and not bus.level and quiet >= 10 * BIT and sender.queue: start, now = t, len(sender.sent)
                quiet = quiet + 1 if bus.level else 0
                at = t - start - size[now] * BIT if start is not None else 0
                if at > 14 * BIT: done.add(now); start = None
                return 0 if now not in done and places[now] <= at < places[now] + 90 else level      # not in a repeated frame
            bus = Late([sender, can.Node(BIT)], delay, ear); c = can.join(bus, can.CLOCK // BIT, (n,)); c.run(20 * BIT)
            for f in want:
                sender.queue.append(f); c.run(150 * BIT)
            c.run(200 * BIT); got = c.got[c.ports[0]]; c.ports[0].close()
            self.assertEqual([f for f in want if got.count(f) != 1], [], (n, delay))

    def test_a_channel_that_starts_beside_traffic(self):
        """Command 14 at any moment after an acknowledge bit. The node and the monitor wait for ten quiet bits,
        and disturb no good frame."""
        for kind, words in (("node", can.firmware), ("monitor", bridge.monitor)):
            for half in range(0, 26, 1 if kind == "node" else 3):
                peers = [can.Node(BIT), can.Node(BIT)]; bus = can.Bus(peers); b = Board(None, bus.line("chip")); port = b.port(1)
                b.load(1, words(can.CLOCK // BIT), can.cfg(can.CLOCK // BIT)); b.start(1); port.command(13); b.hold(b.ui, 700)
                peers[0].queue += frames(4)
                while not peers[1].got: b.tick()
                while bus.level: b.tick()                                  # the start bit of the second frame
                for _ in range((len(can.stuffed(can.frame_bits(*frames(2)[1]))) + 2) * BIT + half * BIT // 2): b.tick()
                port.command(14)
                for _ in range(500 * BIT): b.tick()
                self.assertEqual((peers[0].errors + peers[1].errors, peers[1].got), ([], frames(4)), (kind, half)); b.close()

    def test_foreign_frames_make_no_record(self):
        """The host is late and the queue full. Frames that the filter rejects are not LOST, and cost no place."""
        for n in (0, 1):
            for foreign in (3, 12):
                peer = can.Node(BIT); c = can.join(can.Bus([peer]), 1_000_000, (n,), accept=[(0, 0x02, 0x07)]); port = c.ports[0]
                mine = frames(5, 8, 0x400) + [(0x4AA, False, False, 3, b"abc")]
                peer.queue += mine[:5] + frames(foreign, 8) + mine[5:]
                while peer.queue: port.tick()
                c.run(400 * BIT); self.assertEqual((c.got[port], c.records[port]), (mine, [])); port.close()

    def test_a_wrong_bit_rate_does_not_block_the_bus(self):
        """After sixteen damaged frames the host silences the node, and the monitor silences itself."""
        for kind in ("node", "monitor"):
            good = [can.Node(BIT * 1.001), can.Node(BIT * .999)]; bus = can.Bus(good); slow = can.CLOCK // BIT // 2
            if kind == "node": c = can.join(bus, slow, (1,)); b = c.ports[0].board
            else:
                b = Board(None, bus.line("chip")); b.load(1, bridge.monitor(slow), can.cfg(slow)); b.start(1)
            for k, peer in enumerate(good): peer.queue += frames(20, 2, 0x100 + 0x100 * k)
            end = b.t + 6000 * BIT
            while b.t < end and any(p.queue for p in good): c.run(20 * BIT) if kind == "node" else b.tick()
            self.assertEqual([p.queue for p in good], [[], []], kind); self.assertGreater(len(good[0].errors), 7); b.close()

    def test_the_monitor_comes_back(self):
        """Sixteen frames are damaged for everybody. The monitor goes silent, hears a good frame, and answers again."""
        peers = [can.Node(BIT), can.Node(BIT)]; bus, log = can.Bus(peers), []

        def serial(t, drive): log.append(drive[0] & 1 if drive[1] & 1 else 1); return 0
        from test_two_channel_noise import Spoil
        bus.damage = Spoil(lambda k: k <= 18); b = Board(serial, bus.line("chip"))
        b.load(0, bridge.serial_out(20), config(20, rx_off=1)); b.load(1, bridge.monitor(1_000_000), can.cfg(1_000_000)); b.start(0)
        want = frames(4, 2); peers[0].queue += want
        for _ in range(3000 * BIT): b.tick()
        self.assertEqual([can.unpack(f) for f in bridge.serial_frames(log, 20)], want)
        low = [len(run) for run in "".join(map(str, bus.log)).split("1") if len(run) > 5.5 * BIT]      # error flags
        self.assertGreater(len(low), 17); b.close()

    def test_a_slow_serial_line_tells_of_losses(self):
        """Frames without room are gone, and one record in the text stands for each row of them."""
        peer = can.Node(BIT); bus, log = can.Bus([peer]), []; bit = 130

        def serial(t, drive): log.append(drive[0] & 1 if drive[1] & 1 else 1); return 0
        b = Board(serial, bus.line("chip")); want = frames(25, 8)
        b.load(0, bridge.serial_out(bit), config(20, rx_off=1)); b.load(1, bridge.monitor(1_000_000), can.cfg(1_000_000)); b.start(0)
        peer.queue += want
        while peer.queue: b.tick()
        for _ in range(1700 * bit): b.tick()
        raw = bridge.serial_frames(log, bit); got = [can.unpack(f) for f in raw if len(f) > 1]; b.close()
        self.assertEqual((got, peer.errors), ([f for f in want if f in got], [])); self.assertLess(len(got), 25)
        self.assertEqual({f for f in raw if len(f) == 1}, {bytes([can.LOST])})


# ------------------------------------------------------------------- USB, UART
class Twice(usb_host.Mouse):
    """Answers an IN with two handshakes in a row. Then it takes one OUT and refuses the next with STALL."""
    first, second = usb.ACK, usb.NAK

    def token(self, t, pid, address, endpoint):
        if pid != usb.IN: self.expect = "x"; return
        self.reply(t, self.first); self.states = self.states + ["J"] * 10 + usb.cells(usb.lsb(self.second, 8))
        self.edges = [self.start + k * self.bit for k in range(1, len(self.states) + 1)]

    def take(self, t, kind, pid, body): self.reply(t, usb.STALL if body == b"b" else usb.ACK)


class Cut(usb_host.Mouse):
    """Its second reply ends right after the sync byte."""
    count = 0

    def reply(self, t, pid, body=None, damage=False):
        super().reply(t, pid, body, damage); self.count += 1
        if self.count == 2: self.states = usb.cells([])


@needs_tools
class Usb(unittest.TestCase):
    def results(self, n, device, jobs, reset=600, time=4):
        got = []

        class Master(usb_host.Master):
            def run(self):
                for kind, toggle, body in jobs: got.append((yield from self.transact(kind, 0, toggle=toggle, body=body, once=True)))
        desk = usb_host.port(Master(), device, n, reset=reset)
        for _ in range(time * MS): desk.tick()
        left = desk.board.port(n).rx_count(); desk.board.close()
        return [x.hex() for x in got], left

    def test_two_answers_give_one_result(self):
        jobs = [(usb_host.IN, usb.DATA0, b""), *((usb_host.OUT, usb.DATA0, x) for x in (b"a", b"b", b"c"))]
        for n in (0, 1):
            for first, second in ((usb.ACK, usb.NAK), (usb.STALL, usb.NAK), (usb.NAK, usb.STALL), (usb.NAK, usb.NAK)):
                device = Twice(); device.first, device.second = first, second
                got, left = self.results(n, device, jobs)
                self.assertEqual((got[1:], left), (["d2", "1e", "d2"], 0), (first, second)); self.assertIn(got[0], ("5a", "1e", "00"))

    def test_an_answer_without_a_byte(self):
        """The program does not take it for the answer of the transaction before, and tries again."""
        jobs = [(usb_host.OUT, usb.DATA0, b"a"), (usb_host.OUT, usb.DATA1, b"b"), (usb_host.OUT, usb.DATA0, b"c")]
        for n in (0, 1):
            device = Cut(); device.take = lambda t, kind, pid, body, d=device: d.reply(t, usb.ACK)
            device.token = lambda t, pid, address, endpoint, d=device: setattr(d, "expect", "x")
            self.assertEqual(self.results(n, device, jobs), (["d2"] * 3, 0)); self.assertEqual(device.count, 4)


class Uart(unittest.TestCase):
    def test_a_damaged_character_without_room(self):
        """The code took the last place. The next good character is not the damaged one."""
        parity, lost = streams_uart.PARITY, streams_uart.LOST
        self.assertEqual(streams_uart.characters([(0x41, 0), (parity, 1), (lost, 1), (0x42, 0), (parity, 1), (0x43, 0)]),
                         [0x41, (parity, None), (lost, None), 0x42, (parity, 0x43)])


if __name__ == "__main__":
    unittest.main()
