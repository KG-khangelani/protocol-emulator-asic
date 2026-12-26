"""Two-channel candidate, ID 0x24: both channels, CAN, SWD, queue programs. Needs Verilator."""
import random
import re
import shutil
import subprocess
import sys
import unittest
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel import both, bridge, can  # noqa: E402


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Can(unittest.TestCase):
    def test_both_directions_at_1m(self): self.both_directions(1_000_000, 40)
    def test_both_directions_at_500k(self): self.both_directions(500_000, 20)
    def test_both_directions_at_250k(self): self.both_directions(250_000, 10)
    def test_both_directions_at_125k(self): self.both_directions(125_000, 8)

    def both_directions(self, rate, n):
            for ppm in (-4000, 4000):
                rng = random.Random(f"{rate}{ppm}")
                bit = can.CLOCK / rate
                peer = can.Node(bit * (1 + ppm / 1e6)); c = can.join(can.Bus([peer]), rate); port = c.ports[0]
                out = [can.random_frame(rng) for _ in range(n)]; back = [can.random_frame(rng) for _ in range(n)]
                peer.queue += [(f[0], f[1], f[2], f[3], f[4]) for f in back]
                for f in out: c.send(port, *can.as_sent(f))
                c.run(int(n * 2 * 150 * bit))
                self.assertEqual(peer.got, out, (rate, ppm))
                self.assertEqual(c.got[port], back, (rate, ppm))
                self.assertEqual((peer.errors, c.records[port]), ([], []))
                port.close()

    def test_arbitration_between_four_nodes(self):
        """Two peers and both channels of one chip share a bus. Every frame arrives everywhere, once."""
        rng = random.Random(3)
        bit = 60
        peers = [can.Node(bit * 1.003), can.Node(bit * 0.997)]; listener = can.Node(bit * 1.001, listen=True)
        bus = can.Bus(peers + [listener], chip_delay=3)
        c = can.join(bus, 1_000_000, (0, 1))
        all_sent = []
        for k in range(4):
            mine = []
            for _ in range(15):
                f = can.random_frame(rng)
                f = ((f[0] & ~3 | k,) + f[1:])       # identifiers differ between nodes
                mine.append(f)
            all_sent.append(mine)
        for p, mine in zip(peers, all_sent[:2]): p.queue += mine
        for p, mine in zip(c.ports, all_sent[2:]):
            for f in mine: c.send(p, *can.as_sent(f))
        c.run(60 * 150 * bit)
        self.assertEqual(sorted(listener.got), sorted(sum(all_sent, [])))
        for k, got in enumerate((peers[0].got, peers[1].got, c.got[c.ports[0]], c.got[c.ports[1]])):
            others = sum((s for i, s in enumerate(all_sent) if i != k), [])
            self.assertEqual(sorted(got), sorted(others), k)
            self.assertEqual([f for f in listener.got if f in all_sent[k]], all_sent[k])   # own order kept
        self.assertEqual((listener.errors, *c.records.values()), ([], [], []))
        c.ports[0].close()

    def noisy(self, seed, width, few=5):
        """Disturb the bus at random. No wrong frame is accepted, and every frame arrives in the end."""
        rng, bit = random.Random(seed), 60
        peer, listener = can.Node(bit * 1.002), can.Node(bit * 0.999, listen=True)
        bus = can.Bus([peer, listener])
        c = can.join(bus, 1_000_000); port = c.ports[0]
        hit = {}

        def damage(t, level):
            if t >= hit.get("at", 0):
                hit["at"] = t + rng.randrange(20 * bit, 400 * bit)
                hit["until"], hit["level"] = t + rng.randrange(*width), rng.getrandbits(1)
                hit["n"] = hit.get("n", 0) + 1
            return hit["level"] if t < hit["until"] and t < stop else level
        stop = 60 * 150 * bit
        bus.damage = damage
        out = [can.random_frame(rng, rng.getrandbits(10) << 1) for _ in range(20)]
        back = [can.random_frame(rng, rng.getrandbits(10) << 1 | 1) for _ in range(20)]
        peer.queue += back
        for f in out: c.send(port, *can.as_sent(f))
        c.run(100 * 150 * bit)

        def once(frames):                      # a repeat after damage in the last bits is allowed by CAN
            return [f for i, f in enumerate(frames) if not i or f != frames[i - 1]]
        self.assertEqual(once(peer.got), out); self.assertEqual(once(c.got[port]), back)
        # A node that only listens cannot ask for a repeat, so it may miss a frame. It never takes a wrong one.
        self.assertLessEqual(set(listener.got), set(out + back)); self.assertGreaterEqual(len(set(listener.got)), 38)
        self.assertEqual((port.tx_count(), peer.queue), (0, []))
        self.assertGreaterEqual(min(len(c.records[port]), len(peer.errors)), few)
        port.close()

    def test_noise_below_half_a_bit(self):
        for seed in range(5): self.noisy(seed, (5, 30), few=1)

    def test_noise_of_about_a_bit(self):
        for seed in range(6): self.noisy(seed + 20, (30, 90))

    def test_noise_of_several_bits(self):
        for seed in range(6): self.noisy(seed + 50, (90, 400))

    def test_alone_it_repeats_until_somebody_answers(self):
        peer = can.Node(60, listen=True); bus = can.Bus([peer])
        c = can.join(bus, 1_000_000); port = c.ports[0]
        f = (0x2A5, False, False, 3, b"abc"); c.send(port, *can.as_sent(f))
        c.run(10 * 150 * 60)
        self.assertGreater(len(c.records[port]), 5)
        self.assertEqual(set(c.records[port]), {can.NO_ACK}); self.assertGreater(port.tx_count(), 0)
        peer.listen = False
        c.run(3 * 150 * 60)
        self.assertEqual((peer.got[-1], port.tx_count()), (f, 0))
        port.close()

    def test_filter_and_full_queue(self):
        """Frames outside the filter are acknowledged but not kept. A full queue loses whole frames only."""
        rng = random.Random(9)
        peer = can.Node(60); bus = can.Bus([peer])
        c = can.join(bus, 1_000_000, accept=[(0, 0x01, 0x03), (1, 0x20, 0xF0)]); port = c.ports[0]
        frames = [can.random_frame(rng, rng.choice((0x240, 0x25F, 0x260, 0x040, 0x23F))) for _ in range(40)]
        peer.queue += frames; c.run(42 * 150 * 60)
        self.assertEqual(c.got[port], [f for f in frames if 0x240 <= f[0] <= 0x25F])
        c.got[port].clear()
        frames = [(0x240, False, False, 8, bytes([k] * 8)) for k in range(12)]
        peer.queue += frames
        for _ in range(14 * 150 * 60): port.tick()             # the host does not read
        self.assertEqual((peer.queue, peer.errors), ([], []))  # and does not disturb the bus
        c.run(20000)
        self.assertEqual(c.got[port], frames[:5])              # 11 bytes each, 64 places
        peer.queue += frames[7:]; c.run(8 * 150 * 60)
        self.assertEqual(c.got[port], frames[:5] + frames[7:])
        port.close()


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Together(unittest.TestCase):
    """Two programs at once in one chip."""
    def test_usb_on_a_and_ethernet_on_b(self): self.usb_and_ethernet(0)
    def test_usb_on_b_and_ethernet_on_a(self): self.usb_and_ethernet(1)

    def usb_and_ethernet(self, usb_on):
        for ppm, period in ((100, 1.015), (-100, 0.985)):
            r = both.run(usb_on, ppm=ppm, period=both.usb.BIT * period, seed=usb_on + 3)
            self.assertGreater(min(r["bytes_out"], r["bytes_in"]), 4000)
            self.assertLess(r["usb_reply"][1], 6.5)

    def test_can_monitor_without_a_controller(self):
        for rate, bit in ((1_000_000, 20), (500_000, 60)):
            for seed in range(3): self.assertEqual(bridge.run(rate, bit, seed=seed)["frames"], 80)


class Workflows(unittest.TestCase):
    INPUTS = """if 1:
        import os, sys, tempfile
        from pathlib import Path
        seen = set()
        def note(event, args):
            if event == "open" and isinstance(args[0], (str, os.PathLike)): seen.add(os.path.abspath(args[0]))
        sys.addaudithook(note)
        if sys.argv[1] == "check":
            from experiments.two_channel import rtl
            rtl.sources()
        else:
            from experiments.two_channel.flow import official
            with tempfile.TemporaryDirectory() as d: official.stage(Path(d))
        seen |= {m.__file__ for n, m in list(sys.modules.items()) if n.split(".")[-1] in ("rtl", "official", "route")}
        for p in seen:
            if p.startswith(os.getcwd() + "/") and "__pycache__" not in p: print(os.path.relpath(p))"""

    def test_a_changed_input_starts_them(self):
        """Every file that the chip is made from is in the path filter of both workflows."""
        for name in ("check", "gds"):
            text = (ROOT / f".github/workflows/{name}-two.yaml").read_text().split("concurrency:")[0]
            filters = re.findall(r"- '([^'!]\S*)'", text)
            files = subprocess.run([sys.executable, "-c", self.INPUTS, name], cwd=ROOT, check=True, capture_output=True, text=True)
            files = [f for f in files.stdout.split() if re.match(r"(experiments|src|info.yaml|tools/production-profile)", f)
                     and f.endswith((".v", ".vh", ".sdc", ".tcl", ".json", ".yaml", "rtl.py", "official.py", "route.py"))]
            self.assertGreater(len(files), 10)
            self.assertEqual([f for f in files if not any(fnmatch(f, x) for x in filters)], [], name)


if __name__ == "__main__":
    unittest.main()
