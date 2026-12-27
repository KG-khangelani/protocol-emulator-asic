"""Prototype frame unit: USB and Ethernet service, damage, and v1 programs. Needs Verilator."""
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.frame_unit import ethernet, usb  # noqa: E402
from experiments.frame_unit.chip import Asm, Chip, config  # noqa: E402
from tools.assembler import assemble  # noqa: E402
from tools.od128_sim import Od128Chip  # noqa: E402

PROGRAMS = sorted((ROOT / "programs/od128-sram-v1").glob("*.asm")) + [
    ROOT / "experiments" / x for x in (
        "manchester/manchester_rx.asm", "manchester/manchester_tx.asm",
        "protocol_pack/jtag_tap_scan.asm", "protocol_pack/ps2_rx.asm", "protocol_pack/ws2812b_tx.asm",
        "v1_protocols/dmx512_tx.asm", "v1_protocols/i2s_stereo_tx.asm",
        "spi_target/watchdog/target.asm")] + [ROOT / "evidence/E0061-onewire-board-controls/board.asm"]


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class FrameUnit(unittest.TestCase):
    def test_enumeration(self):
        # Low speed allows 1.5% rate error for a device; the host itself is far tighter.
        for period in (usb.BIT, usb.BIT * 985 / 1000, usb.BIT * 1015 / 1000):
            for jitter in (0, 3):
                with self.subTest(period=float(period), jitter=jitter):
                    h = usb.enumerate_device(usb.Host(seed=7, jitter=jitter, period=period), address=93)
                    self.assertEqual(h.bus.fights, 0)

    def test_configuration(self):
        """After the address: read a configuration descriptor, select it, and read the choice back."""
        h = usb.enumerate_device(usb.Host(), address=9)
        mcu = usb.Controller(h.chip)
        descriptor = bytes([9, 2, 34, 0, 1, 1, 0, 0x80, 50, 9, 4, 0, 0, 1, 3, 1, 1, 0,
                            9, 0x21, 0x11, 1, 0, 1, 0x22, 63, 0, 7, 5, 0x81, 3, 8, 0, 10])

        def request(body):
            self.assertEqual(h.setup(9, bytes(body)), usb.ACK)
            self.assertEqual(mcu.take()[1:9], bytes(body))

        def read(want):
            got, pid = b"", usb.DATA1
            for i in range(0, len(want), 8):
                self.assertEqual(h.get(9), (usb.NAK, b""))
                mcu.answer(want[i:i + 8])
                self.assertEqual(h.get(9), (pid, want[i:i + 8]))
                got += want[i:i + 8]; pid ^= usb.DATA0 ^ usb.DATA1
            self.assertEqual(h.out(9, usb.DATA1, b""), usb.ACK)
            self.assertEqual(mcu.take(), bytes([usb.DATA1, 0, 0]))
        request([0x80, 6, 0, 2, 0, 0, 34, 0]); read(descriptor)
        request([0, 9, 1, 0, 0, 0, 0, 0]); mcu.answer(b"")
        self.assertEqual(h.get(9), (usb.DATA1, b""))
        request([0x80, 8, 0, 0, 0, 0, 1, 0]); read(b"\x01")

    def test_damaged_token_gets_no_reply(self):
        h = usb.Host()
        good = usb.cells(usb.token(usb.IN, 0, 0))
        for i in range(8, len(good) - 3):
            def damage(s, i=i):
                s = list(s); s[i] = "K" if s[i] == "J" else "J"; return s
            self.assertIsNone(h.get(0, mutate=damage), i)
            self.assertEqual(h.get(0), (usb.NAK, b""), i)

    def test_damaged_data_is_never_delivered(self):
        h, rng = usb.Host(), random.Random(5)
        mcu, body = usb.Controller(h.chip), rng.randbytes(8)
        n = len(usb.cells(usb.data(usb.DATA0, body)))
        for i in range(8, n - 3):
            def damage(s, i=i):
                s = list(s); s[i] = "K" if s[i] == "J" else "J"; return s
            self.assertIsNone(h.setup(0, body, damage), i)
            self.assertEqual(mcu.take(), b"", i)
        self.assertEqual(h.setup(0, body), usb.ACK)
        self.assertEqual(mcu.take()[1:9], body)

    def test_framing_errors_with_a_good_crc(self):
        h = usb.Host(); mcu = usb.Controller(h.chip)

        def send(bits, mutate=None):
            h.packet(usb.token(usb.SETUP, 0, 0)); h.idle(100)
            r = h.reply(h.packet(bits, mutate)); h.idle(100)
            return r and usb.byte(r)
        # Four extra bits, covered by a correct CRC
        f = [b for x in bytes(8) for b in usb.lsb(x, 8)] + [1, 0, 1, 0]
        self.assertIsNone(send(usb.lsb(usb.DATA0, 8) + f + usb.crc_bits(f, 0x8005, 16)))
        self.assertEqual(mcu.take(), b"")
        # Four extra bits after a packet that was good so far
        self.assertIsNone(send(usb.data(usb.DATA0, bytes(range(8))) + [0, 1, 0, 1]))
        self.assertEqual(mcu.take(), b"")
        # A stuffed bit sent as a one: every payload bit and the CRC are still right
        body = bytes([0xFF, 0, 1, 2, 3, 4, 5, 6])
        flip = {"J": "K", "K": "J"}

        def damage(s):
            same = [i for i in range(16, len(s)) if s[i - 6:i] == [s[i - 7]] * 6 and s[i] == flip.get(s[i - 1])]
            i = same[0]
            return s[:i] + [flip.get(x, x) for x in s[i:-3]] + s[-3:]
        self.assertIsNone(send(usb.data(usb.DATA0, body), damage))
        self.assertEqual(mcu.take(), b"")
        self.assertEqual(send(usb.data(usb.DATA0, body)), usb.ACK)
        self.assertEqual(mcu.take()[1:9], body)

    def test_unit_does_not_hear_itself(self):
        bus = usb.Bus(); c = Chip(bus)
        a = Asm(); a.wait(400); a.frame(send=True, head=usb.NAK)
        a.label("busy"); a.event("tx_busy", 0, 4095, "busy"); a.wait(400); a.halt()
        c.load(a.build(), usb.CFG)
        for _ in range(2000):
            c.tick()
            if c.t % 16 == 0: self.assertEqual((c.event("in_frame"), c.event("rx_done")), (0, 0))
        self.assertEqual(usb.byte(usb.decode(bus.log)[1]), usb.NAK)
        c.close()

    def test_underrun_is_reported_and_has_no_crc(self):
        line = ethernet.Line(); c = Chip(line)
        a = Asm(); a.label("top"); a.event("tx_level", 1, 4095, "top")
        a.frame(send=True, payload=True, crc=1); a.label("busy"); a.event("tx_busy", 0, 4095, "busy"); a.halt()
        c.load(a.build(), ethernet.CFG)
        body = bytes(range(1, 11))
        for b in body: c.push(b)                       # no end mark
        for _ in range(1500): c.tick()
        self.assertEqual((c.event("under"), c.look(10) & 1), (1, 1))
        sent = [x[0] for x in ethernet.decode(line.log)]
        self.assertEqual(sent, [bytes([0x55] * 7 + [0xD5]) + body])
        c.command(6)
        self.assertEqual(c.look(11) >> 3, 0)
        c.close()

    def test_host_pins_may_change_in_any_order(self):
        # An unsynchronized host: each changed pin may reach the chip one clock early or late.
        rng = random.Random(4)
        line = ethernet.Line(); c = Chip(line)
        a = Asm(); a.label("top"); a.event("tx_ready", 1, 4095, "top")
        a.frame(send=True, payload=True, crc=1); a.label("busy"); a.event("tx_busy", 0, 4095, "busy"); a.halt()
        c.load(a.build(), ethernet.CFG)

        def skewed(ui, n=None):
            early = rng.getrandbits(8)
            c.tick(c.ui & ~early | ui & early)
            c.ui = ui
            for _ in range(n or 4): c.tick()
        c.hold = skewed
        body = rng.randbytes(12)
        for i, b in enumerate(body): c.push(b, last=i == len(body) - 1)
        for _ in range(1500): c.tick()
        self.assertEqual([x[0] for x in ethernet.decode(line.log)], [ethernet.wire(body)])
        c.close()

    def test_stretched_last_bit(self):
        # Hubs may lengthen the last bit before the end of a packet.
        for stretch in (0, 10, 18, 20, 24, 30, 36):
            h = usb.Host(); mcu = usb.Controller(h.chip); h.bus.stretch = stretch
            for body in (bytes(8), bytes([255] * 8), bytes(range(8)), bytes([0x80] * 8)):
                self.assertEqual(h.setup(0, body), usb.ACK, stretch)
                self.assertEqual(mcu.take()[1:9], body)
                mcu.answer(b"ok")
                self.assertEqual(h.get(0), (usb.DATA1, b"ok"))

    def test_second_reset(self):
        h = usb.enumerate_device(usb.Host(), address=5)
        c = h.chip
        self.assertEqual(c.event("f3"), 0)
        h.bus.reset = True; h.idle(12000); h.bus.reset = False; h.idle(200)
        self.assertEqual(c.event("f3"), 1)
        usb.Controller(c).bus_reset()
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK)      # address 0 answers, 5 does not
        self.assertIsNone(h.setup(5, bytes(8)))
        usb.Controller(c).take()
        usb.enumerate_device(h, address=77)

    def test_keep_alive_is_not_a_reset(self):
        def pulse(h, idle, gap):
            h.idle(idle)
            h.bus.reset = True; h.idle(80); h.bus.reset = False; h.idle(40 * gap)
        h = usb.Host(); mcu = usb.Controller(h.chip)
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
        pid = usb.DATA1
        for k in range(700):                            # all phases of the idle loop
            pulse(h, 4100 + 6 * k + k % 7, 2 + k % 3)
            mcu.answer(b"x")
            self.assertEqual(h.get(0), (pid, b"x"), k)
            self.assertEqual(h.chip.event("f3"), 0, k)
            pid ^= usb.DATA0 ^ usb.DATA1
        self.assertLess(max(h.gaps), 3.5)

    def test_quick_retry(self):
        for wait in (120, 400, 700, 1000, 1300):
            h = usb.Host(); mcu = usb.Controller(h.chip)
            h.packet(usb.token(usb.SETUP, 0, 0)); h.idle(wait)       # its data packet is lost
            self.assertEqual(h.setup(0, bytes(8)), usb.ACK, wait); mcu.take()
            mcu.answer(b"abc")
            for _ in range(3):                                       # no acknowledgement, retry at once
                r = h.reply(h.packet(usb.token(usb.IN, 0, 0)))
                self.assertEqual(r, usb.data(usb.DATA1, b"abc"), wait); h.idle(wait)
            self.assertEqual(h.get(0), (usb.DATA1, b"abc"))

    def test_new_setup_never_gets_an_old_reply(self):
        h = usb.Host(); mcu = usb.Controller(h.chip)
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
        mcu.answer(b"A" * 8); self.assertEqual(h.get(0), (usb.DATA1, b"A" * 8))
        mcu.answer(b"B" * 8); h.chip.command(4)
        self.assertEqual(h.out(0, usb.DATA1, b""), usb.ACK)          # status stage, left unread
        self.assertEqual(h.setup(0, bytes(range(8))), usb.ACK)       # still accepted
        for _ in range(3): self.assertEqual(h.get(0), (usb.NAK, b""))
        self.assertEqual(mcu.take(), bytes([usb.DATA1, 0, 0]))
        self.assertEqual(mcu.take()[1:9], bytes(range(8)))
        self.assertEqual(h.get(0), (usb.NAK, b""))
        mcu.answer(b"new"); self.assertEqual(h.get(0), (usb.DATA1, b"new"))

    def test_replies_queued_around_an_acknowledgement(self):
        h = usb.Host(); mcu = usb.Controller(h.chip); c = h.chip
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
        def late(first, then):
            """Queue `then` after the packet is sent and before it is acknowledged."""
            first(); r = h.reply(h.packet(usb.token(usb.IN, 0, 0))); then(); h.packet(usb.lsb(usb.ACK, 8)); h.idle(100)
            return r
        self.assertEqual(late(lambda: mcu.answer(b""), lambda: mcu.answer(b"XY")), usb.data(usb.DATA1, b""))
        self.assertEqual(h.get(0), (usb.DATA0, b"XY"))
        self.assertEqual(late(lambda: mcu.answer(b"OLD"), lambda: (c.command(6), mcu.answer(b"NEW"))),
                         usb.data(usb.DATA1, b"OLD"))
        self.assertEqual(h.get(0), (usb.DATA0, b"NEW"))
        # A full packet with an empty one queued behind it
        mcu.answer(b"12345678"); mcu.answer(b"")
        self.assertEqual(h.get(0), (usb.DATA1, b"12345678"))
        self.assertEqual(h.get(0), (usb.DATA0, b""))
        self.assertEqual(h.get(0), (usb.NAK, b""))

    def test_stall_until_the_next_setup(self):
        h = usb.Host(); mcu = usb.Controller(h.chip)
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
        h.chip.command(7)
        self.assertEqual(h.get(0), (usb.STALL, b""))
        self.assertEqual(h.out(0, usb.DATA1, b"x"), usb.STALL)
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
        self.assertEqual(h.get(0), (usb.NAK, b""))

    def test_ethernet_overflow_never_joins_frames(self):
        rng = random.Random(6)
        for stop in (8, 14, 15, 16, 17, 20, 40, 100):      # byte times without reading, up to the frame end
            line = ethernet.Line(); c = Chip(line); c.load(ethernet.firmware(), ethernet.CFG)
            bodies = [ethernet.frame(rng, 60) for _ in range(3)]
            t = c.t * ethernet.NS + 500; ends = []
            for b in bodies:
                t = line.send(t, ethernet.wire(b)) + 9600; ends.append(t - 9600)
            frames, part = [], []
            while c.t * ethernet.NS < t + 2000:
                now = c.t * ethernet.NS
                if ends[0] - 800 * stop < now < ends[0] + 500: c.tick(); continue
                if c.rx_count():
                    bad = c.look(10) >> 1 & 1
                    b, last = c.pop(); part.append(b)
                    if last: frames.append((bytes(part), bad)); part = []
            whole = [ethernet.wire(b)[8:] for b in bodies]
            self.assertEqual([len(frames), frames[1:]], [3, [(w, 0) for w in whole[1:]]], stop)
            self.assertEqual(frames[0][1], int(frames[0][0] != whole[0]), stop)
            if stop <= 14: self.assertEqual(frames[0][0], whole[0], stop)      # it fits
            if stop >= 17: self.assertNotEqual(frames[0][0], whole[0], stop)   # it cannot fit
            c.close()

    def test_ethernet_extra_bits_before_the_end(self):
        body = ethernet.frame(random.Random(1), 60)
        for extra in range(8):
            line = ethernet.Line(); c = Chip(line); c.load(ethernet.firmware(), ethernet.CFG)
            line.send(c.t * ethernet.NS + 500, ethernet.wire(body), extra=extra)
            got, bad = [], None
            for _ in range(700):
                while c.rx_count(): bad = c.look(10) >> 1 & 1; got.append(c.pop()[0])
                for _ in range(4): c.tick()
            self.assertEqual((bytes(got), bad), (ethernet.wire(body)[8:], 0), extra)
            c.close()

    def test_ethernet_late_controller(self):
        line = ethernet.Line(); c = Chip(line); c.load(ethernet.firmware(), ethernet.CFG)
        body = bytes(range(200))
        for b in body[:50]:
            while c.look(11) >> 3 >= 14: pass
            c.push(b)
        for _ in range(2500): c.tick()
        for b in body[50:62]: c.push(b)
        for _ in range(3000): c.tick()                   # nothing more may be sent
        self.assertEqual(c.event("under"), 1)
        c.command(6); c.command(4)
        for i, b in enumerate(body[:60]):
            while c.look(11) >> 3 >= 14: pass
            c.push(b, last=i == 59)
        for _ in range(2000): c.tick()
        sent = [x[0] for x in ethernet.decode(line.log) if x[0] != "pulse"]
        self.assertEqual(sent, [bytes([0x55] * 7 + [0xD5]) + body[:50], ethernet.wire(body[:60])])
        c.close()

    def test_manchester_at_other_speeds(self):
        rng = random.Random(8)
        for half in (3, 5, 10, 16, 20):
            cfg = bytes([half]) + ethernet.CFG[1:]
            bit = 2 * half * ethernet.NS
            line = ethernet.Line(); c = Chip(line); c.load(ethernet.firmware(), cfg)
            body = ethernet.frame(rng, 60)
            line.send(c.t * ethernet.NS + 5 * bit, ethernet.wire(body), bit=bit, jitter=0.13 * bit, rng=rng)
            got, bad = [], None
            while c.t < 2 * half * 700:
                while c.rx_count(): bad = c.look(10) >> 1 & 1; got.append(c.pop()[0])
                for _ in range(4): c.tick()
            self.assertEqual((bytes(got), bad), (ethernet.wire(body)[8:], 0), half)
            c.close()

    def test_empty_queue_command_and_reload_forget_marks(self):
        a = Asm(); a.halt()
        c = Chip(); c.load(a.build(), usb.CFG, tx1=5)
        c.push(9, alt=True); self.assertEqual((c.look(4), c.look(11) >> 3), (9, 0))   # not queued
        c.push(5, alt=True)
        for i in range(20): c.push(i)
        self.assertEqual(c.look(11) >> 3, 16)                               # the queue is full
        c.command(1); c.command(6); c.push(0xAA)
        self.assertEqual((c.look(11) >> 3, c.event("tx_ready")), (1, 0))
        c.command(2); c.command(6); c.push(0xAB, last=True)
        self.assertEqual((c.look(11) >> 3, c.event("tx_ready"), c.look(4)), (1, 1, 5))
        c.toggle["n"] ^= 1; c.hold(0x20 | c.toggle["n"] << 4 | 5)          # half a byte
        c.command(6); c.push(0x3C, alt=True)
        self.assertEqual(c.look(4), 0x3C)
        c.command(4); c.load(a.build(), usb.CFG); c.push(1, last=True)
        self.assertEqual((c.look(11) >> 3, c.event("tx_ready"), c.event("host")), (1, 1, 0))
        c.close()

    def test_slow_controller_usb(self):
        """The controller reads late. The host gets NAK, never silence or stale data."""
        for n in range(9):
            h = usb.Host(); mcu = usb.Controller(h.chip); body = bytes(range(n))
            self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
            h.chip.command(7); self.assertEqual(h.get(0), (usb.STALL, b""))
            self.assertEqual(h.setup(0, bytes([n] * 8)), usb.ACK)         # ends the stall
            for _ in range(3): self.assertEqual(h.out(0, usb.DATA1, body), usb.NAK, n)
            self.assertEqual(mcu.take()[1:9], bytes([n] * 8))
            self.assertEqual(h.out(0, usb.DATA1, body), usb.ACK, n)
            for _ in range(2): self.assertEqual(h.out(0, usb.DATA0, body), usb.NAK, n)
            self.assertEqual(mcu.take()[1:-2], body)
            self.assertEqual(h.out(0, usb.DATA0, body), usb.ACK, n)
            self.assertEqual(mcu.take()[1:-2], body)

    def test_old_reply_dropped_for_a_control_write(self):
        h = usb.Host(); mcu = usb.Controller(h.chip)
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
        mcu.answer(b"OLD"); self.assertEqual(h.get(0, ack=False), (usb.DATA1, b"OLD"))
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK)
        self.assertEqual(h.out(0, usb.DATA1, b"xyz"), usb.NAK); mcu.take()
        self.assertEqual(h.out(0, usb.DATA1, b"xyz"), usb.ACK); mcu.take()
        mcu.answer(b""); self.assertEqual(h.get(0), (usb.DATA1, b""))

    def test_full_queue_never_acknowledges_a_lost_packet(self):
        h = usb.Host(); mcu = usb.Controller(h.chip)
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK)
        for _ in range(3): self.assertIsNone(h.setup(0, bytes(range(8))))  # a known limit: 11 + 11 bytes
        self.assertEqual(mcu.take()[1:9], bytes(8))
        self.assertEqual(h.setup(0, bytes(range(8))), usb.ACK)
        self.assertEqual(mcu.take()[1:9], bytes(range(8)))

    def test_longest_packet_from_a_slow_host(self):
        for ppm in (-15000, 0, 15000):
            h = usb.Host(period=usb.BIT * (1 + ppm / 1e6)); mcu = usb.Controller(h.chip)
            self.assertEqual(h.setup(0, b"\xff" * 8), usb.ACK, ppm)
            self.assertEqual(mcu.take()[1:9], b"\xff" * 8)

    def test_emptying_the_queue_during_a_send(self):
        for wait in range(100, 2400, 150):
            h = usb.Host(); mcu = usb.Controller(h.chip)
            self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
            mcu.answer(b"A" * 8); h.packet(usb.token(usb.IN, 0, 0)); mark = len(h.bus.log); h.idle(wait)
            h.chip.command(6); mcu.answer(b"BC"); h.idle(6000); r = usb.decode(h.bus.log[mark:])[1]
            for k in range(1, 9): self.assertNotEqual(r, usb.data(usb.DATA1, b"A" * k + b"BC"), wait)
            self.assertEqual(h.get(0), (usb.DATA1, b"BC"), wait)

    def test_emptying_the_queue_after_the_last_byte_was_taken(self):
        """The frame is then complete, so it goes out whole. Earlier, it is cut."""
        body, whole, cut = bytes(range(1, 9)), 0, 0
        for wait in range(0, 1200, 40):
            line = ethernet.Line(); c = Chip(line)
            a = Asm(); a.label("top"); a.event("tx_ready", 1, 4095, "top")
            a.frame(send=True, payload=True, crc=1); a.label("busy"); a.event("tx_busy", 0, 4095, "busy"); a.halt()
            c.load(a.build(), ethernet.CFG)
            for i, b in enumerate(body): c.push(b, last=i == 7)
            for _ in range(wait): c.tick()
            c.command(6)
            for _ in range(1500): c.tick()
            sent = [x[0] for x in ethernet.decode(line.log)]
            if c.event("under"):
                cut += 1
                self.assertTrue(ethernet.wire(body)[:-4].startswith(sent[0]), wait)
            elif sent:
                whole += 1; self.assertEqual(sent, [ethernet.wire(body)], wait)
            c.close()
        self.assertGreater(min(whole, cut), 2)

    def test_corrupt_ethernet_frame_is_marked(self):
        body = ethernet.frame(random.Random(4), 60)
        for at in (8, 30, 67):
            raw = bytearray(ethernet.wire(body)); raw[at] ^= 0x10
            self.assertEqual(self.receive_one(bytes(raw)), (bytes(raw[8:]), 1), at)
        self.assertEqual(self.receive_one(ethernet.wire(body)), (ethernet.wire(body)[8:], 0))

    def receive_one(self, raw, shift=None):
        """Bytes and bad mark of one frame. shift: (bit, ns) delays every later edge."""
        line = ethernet.Line(); c = Chip(line); c.load(ethernet.firmware(), ethernet.CFG)
        start = c.t * ethernet.NS + 500
        line.send(start, raw)
        if shift:
            line.edges = [(x + (shift[1] if x > start + 100 * shift[0] + 20 else 0), v) for x, v in line.edges]
        got, bad = [], None
        for _ in range(700):
            while c.rx_count(): bad = c.look(10) >> 1 & 1; got.append(c.pop()[0])
            for _ in range(4): c.tick()
        c.close()
        return bytes(got), bad

    def test_phase_slip_never_gives_a_wrong_byte_marked_good(self):
        raw = ethernet.wire(ethernet.frame(random.Random(2), 60))
        for ns in (30, 35, 40, 45, 50, 60):
            for bit in range(160, 168):
                got, bad = self.receive_one(raw, (bit, ns))
                if bad == 0: self.assertEqual(got, raw[8:], (ns, bit))

    def test_ethernet_recovers_twice_from_one_underrun(self):
        line = ethernet.Line(); c = Chip(line); c.load(ethernet.firmware(), ethernet.CFG)
        rng = random.Random(3)

        def push(data, end):
            for i, b in enumerate(data):
                while c.look(11) >> 3 >= 14: pass
                c.push(b, last=end and i == len(data) - 1)
        push(rng.randbytes(20), False)
        while not c.event("under"): c.tick()
        c.command(6); push(b"1234567890", False); c.command(4)           # at once: the gap must stay
        for _ in range(100): c.tick()
        c.command(6); c.command(4)                                       # once too often
        for _ in range(4000): c.tick()
        c.command(6); c.command(4)
        for _ in range(4000): c.tick()
        good, cut = rng.randbytes(60), rng.randbytes(100)
        push(good, True)
        for _ in range(6000): c.tick()
        push(cut[:20], False)
        for _ in range(4000): c.tick()
        push(cut[20:32], False)
        for _ in range(4000): c.tick()
        log = ethernet.decode(line.log)
        frames = [x for x in log if x[0] != "pulse"]
        self.assertIn(ethernet.wire(good), [x[0] for x in frames])
        self.assertEqual(frames[-1][0][8:], cut[:20])                    # and nothing after it
        idle = 0
        gaps, seen = [], False
        for v in line.log:
            if v is None: idle += 1
            else:
                if seen and idle: gaps.append(idle)
                seen, idle = True, 0
        self.assertGreaterEqual(min(gaps), 570)
        c.close()

    def test_link_pulses_continue_after_an_underrun(self):
        line = ethernet.Line(); c = Chip(line); c.load(ethernet.firmware(), ethernet.CFG)
        for b in bytes(20): c.push(b)
        for _ in range(2_100_000): c.tick()
        self.assertGreaterEqual(sum(x[0] == "pulse" for x in ethernet.decode(line.log)), 2)
        c.close()

    def test_sent_packet_is_not_offered_again(self):
        h = usb.Host(); mcu = usb.Controller(h.chip)
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
        mcu.answer(b"abc"); self.assertEqual(h.chip.event("tx_ready"), 1)
        self.assertEqual(h.reply(h.packet(usb.token(usb.IN, 0, 0))), usb.data(usb.DATA1, b"abc"))
        self.assertEqual((h.chip.event("tx_ready"), h.chip.look(11) >> 3), (0, 3))

    def test_drop_and_keep_leave_streamed_bytes_alone(self):
        raw = ethernet.wire(b"twelve bytes")
        for op in ("drop", "commit"):
            for wait in range(770, 850):
                a = Asm(); a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(wait); a.frame(op); a.halt()
                line = ethernet.Line(); c = Chip(line); c.load(a.build(), ethernet.CFG)
                line.send(c.t * ethernet.NS + 200, raw)
                got = []
                for _ in range(1100): c.tick()
                while c.rx_count(): got.append(c.pop())
                self.assertEqual(got, [(b, i == 15) for i, b in enumerate(raw[8:])], (op, wait))
                c.close()

    def test_random_traffic(self):
        h, rng = usb.Host(seed=11, jitter=3), random.Random(11)
        mcu, up, down = usb.Controller(h.chip), 1, 1
        self.assertEqual(h.setup(0, bytes(8)), usb.ACK); mcu.take()
        for k in range(60):
            body = rng.choice((bytes([255] * 8), rng.randbytes(rng.randint(1, 8))))
            if k & 1:
                mcu.answer(body)
                if rng.random() < .3:
                    self.assertEqual(h.get(0, ack=False)[1], body)
                self.assertEqual(h.get(0), ((usb.DATA0, usb.DATA1)[up], body)); up ^= 1
            else:
                pid = (usb.DATA0, usb.DATA1)[down]
                self.assertEqual(h.out(0, pid, body), usb.ACK)
                self.assertEqual(mcu.take()[1:-2], body)
                if rng.random() < .3:                 # host missed the ACK and repeats
                    self.assertEqual(h.out(0, pid, body), usb.ACK)
                    self.assertEqual(mcu.take(), b"")
                down ^= 1

    def test_other_devices_are_ignored(self):
        h = usb.Host()
        for address in (1, 2, 64, 127): self.assertIsNone(h.get(address))
        for endpoint in (1, 2, 8, 15): self.assertIsNone(h.get(0, endpoint=endpoint))
        self.assertEqual(h.get(0), (usb.NAK, b""))

    def test_ethernet_full_duplex(self):
        for ppm, jitter, seed in ((0, 0, 1), (100, 15, 2), (-100, 15, 3)):
            ethernet.run(seed=seed, sizes=(60, 61, 333, 1514, 60), ppm=ppm, jitter=jitter)

    def test_ethernet_damage_is_flagged(self):
        rng = random.Random(9)
        body = ethernet.wire(ethernet.frame(rng, 60))
        for k in rng.sample(range(64, 8 * len(body)), 60):
            bad = bytearray(body); bad[k // 8] ^= 1 << (k % 8)
            line = ethernet.Line(); c = Chip(line); c.load(ethernet.firmware(), ethernet.CFG)
            line.send(c.t * ethernet.NS + 500, bytes(bad))
            got = []
            for _ in range(700):
                for _ in range(c.rx_count()): got.append(c.pop()[0])
                for _ in range(4): c.tick()
            self.assertEqual(bytes(got), bytes(bad[8:]))
            self.assertEqual((c.event("rx_done"), c.event("crc_a")), (1, 0), k)
            c.close()

    def test_v1_programs_are_edge_identical(self):
        self.assertEqual(len(PROGRAMS), 22)
        for path in PROGRAMS:
            image = assemble(path.read_text())
            words = [int(w, 16) if isinstance(w, str) else w for w in image["words"]]
            for seed in range(3):
                rng = random.Random(f"{path.name}{seed}")
                tx = rng.randbytes(2)
                new, old = Chip(), Od128Chip()
                new.load(words, config(3), tx0=tx[0], tx1=tx[1], start=False)
                old.load_program(image, payloads={"TX0": tx[0], "TX1": tx[1]})
                for _ in range(3): old.tick(ui_in=0xA7, uio_in=0)
                pins = 0
                for n in range(15000):
                    if rng.random() < (.2, .02, .002)[seed]: pins ^= 1 << rng.randrange(8)
                    r = old.tick(ui_in=0, uio_in=pins)
                    new.tick(0, pins)
                    self.assertEqual((new.uo, *new.drive), (r["uo_out"], r["uio_out"], r["uio_oe"]),
                                     (path.name, seed, n))
                new.close()


if __name__ == "__main__":
    if not shutil.which("verilator"): sys.exit("Verilator is not on PATH, so nothing was tested")
    unittest.main()
