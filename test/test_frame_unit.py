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
        "v1_protocols/dmx512_tx.asm", "v1_protocols/i2s_stereo_tx.asm")]


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class FrameUnit(unittest.TestCase):
    def test_enumeration(self):
        # Low speed allows 1.5% rate error for a device; the host itself is far tighter.
        for period in (usb.BIT, usb.BIT * 985 / 1000, usb.BIT * 1015 / 1000):
            for jitter in (0, 3):
                with self.subTest(period=float(period), jitter=jitter):
                    h = usb.enumerate_device(usb.Host(seed=7, jitter=jitter, period=period), address=93)
                    self.assertEqual(h.bus.fights, 0)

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
        self.assertEqual(len(PROGRAMS), 20)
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
    unittest.main()
