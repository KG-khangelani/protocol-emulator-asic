"""PS/2 on the two-channel chip: the computer's side and the keyboard's side. Needs Verilator.

The peers, the bus and the timing checks in ps2.py are written from published descriptions
of PS/2. sigrok's decoder is the third-party judge. Its test is skipped without a network.
"""
import random
import shutil
import sys
import unittest
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel import ps2, streams_uart as uart  # noqa: E402
from experiments.two_channel.ps2 import Bus, ComputerPeer, Keyboard, KeyboardPeer, transfers, us  # noqa: E402
from experiments.two_channel.streams import CLOCK, Host, Wire, board  # noqa: E402

START_UP = [([0xFF], [0xFA, 0xAA]), ([0xF2], [0xFA, 0xAB, 0x83]), ([0xED, 0x02], [0xFA, 0xFA]), ([0xF4], [0xFA])]
KEYS = [0x1C, 0xF0, 0x1C, 0xE0, 0x75, 0xE0, 0xF0, 0x75]        # A and arrow up, down and up again


def plug(program, channel, bus):
    """One program and its cable."""
    pair = [(program, None), (bus, None)]
    b = board(*[p[::-1] if channel else p for p in pair])
    host = Host(b.port(channel)); host.bus = bus
    return host, b.port(channel)


def wait(host, items, n, ms=20):
    """Serve until a list has n items. A failed assertion if they do not come."""
    host.run(until=lambda: len(items) >= n, limit=us(1000 * ms))


def ask(host, port, *data): host.send(port, data, last=False)
def good(*data): return [(b, 0) for b in data]


def in_time(test, bus):
    """No line was ever driven high, and every time on the bus is inside the published limits."""
    out, seen = transfers(bus.edges)
    test.assertEqual((bus.fault, ps2.outside(seen)), (0, {}))
    return out


def plant(program, right, wrong, which=0):
    """The program with one deliberate mistake. right and wrong append one word to an Asm. A label does not matter."""
    def word(f): a = ps2.Wires(0, 1); f(a); return a.words[0] if isinstance(a.words[0], tuple) else (a.words[0], 0)
    (old, shift, *_), (new, *_) = word(right), word(wrong); words = list(program[0])
    at = [i for i, w in enumerate(words) if (w ^ old) & ~(0xFF << shift if shift else 0) == 0][which]
    words[at] ^= old ^ new
    return (words, *program[1:])


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class ComputerSide(unittest.TestCase):
    def talk(self, peer, channel=0, rise=60, program=None, data=b"\x1c\xf0\x1c", ms=20):
        """Bytes from the keyboard, then commands with answers. Returns the bus."""
        bus = Bus(peer, rise=rise); host, port = plug(program or ps2.host(), channel, bus)
        peer.answers = {0xF2: b"\xfa\xab\x83"}; peer.out += data
        wait(host, host.got[port], len(data), ms); ask(host, port, 0xF2)
        wait(host, host.got[port], len(data) + 3, ms); ask(host, port, 0xF4, 0x00)
        wait(host, host.got[port], len(data) + 5, ms); host.run(us(300))
        self.assertEqual(host.got[port], good(*data, 0xFA, 0xAB, 0x83, 0xFA, 0xFA))
        self.assertEqual((peer.got, peer.cuts), ([(0xF2, True), (0xF4, True), (0x00, True)], 0))
        return bus

    def test_keyboards_of_every_legal_rate(self):
        for i, (khz, duty, move, rise) in enumerate(((10, .5, .55, 0), (12.5, .4, .7, 60), (16.7, .5, .2, 300))):
            bus = self.talk(KeyboardPeer(khz, duty, move), i % 2, rise)
            self.assertEqual(sum(k == "command" for k, _ in in_time(self, bus)), 3)

    def test_keyboards_outside_the_limits(self):
        for khz, duty in ((7, .5), (33, .5), (12.5, .2), (12.5, .8)):
            self.talk(KeyboardPeer(khz, duty), rise=480, data=b"\x5a")

    def test_every_error_has_its_code(self):
        def case(channel=0, send=(), keys=(), answers=None, **wrong):
            kb = KeyboardPeer(answers=answers, **wrong); host, port = plug(program, channel, Bus(kb, rise=60))
            kb.out += bytes(keys); ask(host, port, *send); return host, host.got[port], kb, port
        program = ps2.host()
        for channel, name, code in ((0, "parity", ps2.PARITY), (1, "stop", ps2.FRAME)):
            host, got, kb, port = case(channel, keys=[0x1C, 0x32], answers={0xFE: b"\x1c"}, **{name: 1})
            wait(host, got, 2); ask(host, port, 0xFE); wait(host, got, 3)
            self.assertEqual(got, [(code, 1), *good(0x32, 0x1C)])
        host, got, kb, port = case(keys=[0x1C, 0x32], stall=(7, us(130)))      # the keyboard repeats the byte
        wait(host, got, 3); self.assertEqual((got, kb.cuts), ([(ps2.CUT, 1), *good(0x1C, 0x32)], 1))
        host, got, kb, port = case(1, send=[0xF4, 0xF5], stall=(7, us(130)))
        wait(host, got, 2); self.assertEqual((got, kb.got), ([(ps2.STOPPED, 1), *good(0xFA)], [(0xF5, True)]))
        host, got, kb, port = case(send=[0xF4], refuse=1)
        wait(host, got, 2); self.assertEqual(got, [(ps2.REFUSED, 1), *good(0xFA)])
        for name, code, ms in (("deaf", ps2.NO_CLOCK, 15), ("mute", ps2.NO_ANSWER, 20)):
            host, got, kb, port = case(send=[0xF4, 0xF5], **{name: 1}); first = port.t
            wait(host, got, 1, 25); took = (port.t - first) / us(1000)
            self.assertTrue(ms <= took < ms + 1.5, took)
            wait(host, got, 2); self.assertEqual((got, kb.got[-1]), ([(code, 1), *good(0xFA)], (0xF5, True)))

    def test_a_stuck_clock_is_reported_once(self):
        """Between bytes, and from the start on with a command waiting."""
        class Stuck(ps2.Peer):
            def main(self):
                yield from self.sleep(self.start); self.pull[0] = 0; yield from self.sleep(us(2500)); self.pull[0] = 1
                while True: yield CLOCK
        for start, commands, code in ((us(300), [], ps2.FRAME), (us(20), [0xF5], ps2.NO_CLOCK)):
            stuck, kb = Stuck(), KeyboardPeer(); stuck.start = start
            host, port = plug(ps2.host(), 0, Bus(stuck, kb)); ask(host, port, *commands)
            host.run(us(3000)); self.assertEqual(host.got[port], [(code, 1)])
            ask(host, port, 0xF4); wait(host, host.got[port], 2)
            self.assertEqual((host.got[port], kb.got), ([(code, 1), *good(0xFA)], [(0xF4, True)]))

    def test_a_full_queue_holds_the_keyboard(self):
        data = random.Random(1).randbytes(70); kb = KeyboardPeer(33); kb.out += data
        host, port = plug(ps2.host(), 1, Bus(kb)); host.reading = False
        host.run(us(28_000)); self.assertEqual((len(kb.out), host.bus.level[0]), (70 - 65, 0))
        host.reading = True; wait(host, host.got[port], 70); self.assertEqual(host.got[port], good(*data))

    def test_the_stall_flag_holds_the_keyboard(self):
        kb = KeyboardPeer(answers={0xEE: b"\xee"}); host, port = plug(ps2.host(), 0, Bus(kb, rise=60))
        port.command(7); host.run(us(60)); kb.out += b"\x1c"; host.run(us(1500))
        self.assertEqual((host.got[port], host.bus.level), ([], [0, 1]))
        ask(host, port, 0xEE); wait(host, host.got[port], 1); host.run(us(1500))
        self.assertEqual((host.got[port], host.bus.level), (good(0xEE), [0, 1]))        # the command went out
        port.command(8); wait(host, host.got[port], 2); self.assertEqual(host.got[port], good(0xEE, 0x1C))


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class KeyboardSide(unittest.TestCase):
    def talk(self, peer, channel=0, rise=60, program=None, keys=(0x1C, 0xF0, 0x1C), command=0xF2, ms=20):
        """Keys, then a command. Returns the bus."""
        bus = Bus(peer, rise=rise); host, port = plug(program or ps2.device(), channel, bus)
        keyboard = Keyboard(host, port); keyboard.press(*keys)
        wait(host, peer.got, len(keys), ms); peer.todo.append((command, {}))
        answer = {0xF2: [0xFA, 0xAB, 0x83]}.get(command, [0xFA])
        wait(host, peer.got, len(keys) + len(answer), ms); host.run(us(300))
        self.assertEqual((peer.got, peer.acks, keyboard.commands), ([*keys, *answer], ["ok"], [command]))
        return bus

    def test_clock_and_data_keep_the_published_times(self):
        for i, (khz, rise, look, move) in enumerate(((10, 0, 1, 0), (12.5, 60, 15, 5), (16.7, 0, 25, 22))):
            bus = self.talk(ComputerPeer(us(look), us(move)), i % 2, rise, ps2.device(khz=khz))
            self.assertEqual([k for k, _ in in_time(self, bus)], ["byte"] * 3 + ["command"] + ["byte"] * 3)

    def test_a_byte_cut_at_any_clock_comes_again(self):
        """Every byte is cut once: after each of the falling edges, soon after it or late, and in the start bit."""
        rng = random.Random(2); holds = {}
        for n, edge in enumerate((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 11, 11)):
            latest = {0: 14, 11: 50}.get(edge, 79)
            holds[n] = edge, us(rng.uniform(0, latest)), us(rng.choice((100, 130, 400)))
        data = list(rng.randbytes(len(holds) + 1)); peer = ComputerPeer(holds=holds)
        host, port = plug(ps2.device(), 0, Bus(peer, rise=60)); Keyboard(host, port).press(*data)
        wait(host, peer.got, len(data), 40); host.run(us(1200)); self.assertEqual((peer.got, peer.holds), (data, {}))

    def test_an_answer_goes_before_a_cut_byte(self):
        peer = ComputerPeer(holds={1: (6, 500, us(110))}); host, port = plug(ps2.device(), 1, Bus(peer, rise=60))
        keyboard = Keyboard(host, port); keyboard.press(0x1C, 0x32, 0x21); wait(host, peer.got, 1)
        peer.todo += [(0xED, {}), (0x05, {})]; wait(host, peer.got, 5)
        self.assertEqual((peer.got, keyboard.leds, peer.holds), ([0x1C, 0xFA, 0xFA, 0x32, 0x21], 5, {}))

    def test_damaged_commands_are_refused(self):
        peer = ComputerPeer(); host, port = plug(ps2.device(), 0, Bus(peer, rise=60)); keyboard = Keyboard(host, port)
        peer.todo += [(0xF4, dict(flip=1)), (0xF4, dict(stop_low=3)), (0xEE, {}), (0xFE, {})]
        wait(host, peer.got, 4); self.assertEqual((peer.got, peer.acks), ([0xFE, 0xFE, 0xEE, 0xEE], ["ok"] * 4))
        self.assertEqual(host.got[port], [(ps2.DAMAGED, 1)] * 2 + good(0xEE, 0xFE))
        keyboard.press(0x1C, 0x32, 0x21); wait(host, peer.got, 5)
        for edge in (1, 5, 10): peer.todo.append((0xF4, dict(abort=edge)))
        wait(host, peer.got, 7); host.run(us(1200))              # an aborted command is no command
        self.assertEqual((peer.got[4:], len(host.got[port])), ([0x1C, 0x32, 0x21], 4))


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Together(unittest.TestCase):
    runs = {}

    def one_chip(self, swapped):
        """Both programs on the same two pins. The keyboard is set up and types. Returns the bus."""
        if swapped in self.runs: return self.runs[swapped]
        bus = Bus(clk=0, data=1, rise=60)
        pair = (ps2.device(khz=16), ps2.host(4, 5)) if swapped else (ps2.host(), ps2.device(4, 5, 10.5))
        b = board(pair, (bus, None)); host = Host(b.port(0), b.port(1))
        port, other = host.ports[::-1] if swapped else host.ports
        keyboard = Keyboard(host, other); got = host.got[port]; want = []
        keyboard.press(0x29); wait(host, got, 1); want += good(0x29)
        for commands, answer in START_UP:
            ask(host, port, *commands); want += good(*answer); wait(host, got, len(want))
        self.assertEqual((keyboard.leds, keyboard.commands), (2, [c for commands, _ in START_UP for c in commands]))
        keyboard.press(*KEYS); want += good(*KEYS); wait(host, got, len(want)); host.run(us(200))
        self.assertEqual(got, want)
        self.runs[swapped] = bus
        return bus

    def test_start_up_in_one_chip(self):
        for swapped in (False, True):
            kinds = [k for k, _ in in_time(self, self.one_chip(swapped))]
            self.assertEqual((kinds[0], kinds.count("command"), kinds.count("byte")), ("hold", 5, 1 + 8 + len(KEYS)))
            self.assertEqual(len(kinds), 1 + 5 + 9 + len(KEYS))

    def test_sigrok_reads_the_same(self):
        try:
            from experiments.two_channel.third_party import decode, fetch
            fetch("sigrok")
        except OSError as e: self.skipTest(f"no download: {e}")
        bus = self.one_chip(False); levels = bytearray(), bytearray()
        edges = [*bus.edges, (bus.edges[-1][0] + 600, 1, 1)]
        for a, b in zip(edges, edges[1:]):                                    # one sample per microsecond
            for i in (0, 1): levels[i].extend(bytes([a[i + 1]]) * (b[0] // 60 - a[0] // 60))
        r = decode("ps2", 1e6, dict(clk=levels[0], data=levels[1]))
        want = transfers(bus.edges)[0][1:]                                    # without the low clock at the start
        self.assertEqual([int(w[-2:], 16) for w in r.texts("ps2", "word")], [v[0] for _, v in want])
        self.assertEqual([len(r.texts("ps2", "parity-" + n)) for n in ("ok", "err")], [len(want), 0])
        last = r.texts("ps2", "bit")[10::11]                                  # a high stop bit, or a low acknowledge
        self.assertEqual(last, ["1" if k == "byte" else "0" for k, _ in want])

    def test_beside_a_uart(self):
        """The PS/2 program is loaded while the other channel sends, and while the keyboard is inside a byte."""
        for n in (0, 1):
            data = random.Random(n).randbytes(100); wire = Wire(); keys = KEYS + [0x2C, 0xF0, 0x2C]
            peer = ComputerPeer() if n else KeyboardPeer(); peer.out = deque(keys)
            programs, lines = [None, uart.transmit(520, 0)], [Bus(peer, rise=60), wire]
            if n: programs.reverse(); lines.reverse()
            b = board(programs, lines); port, other = b.port(n), b.port(1 - n); host = Host(port, other)
            host.send(other, data, last=False); host.run(us(200))
            words, settings, registers = ps2.device() if n else ps2.host()
            self.assertTrue(port.reload(words, settings, **registers))
            if n: Keyboard(host, port).press(*keys)
            host.run(us(12_000))
            got = good(*peer.got) if n else host.got[port]
            self.assertEqual(got, good(*keys[-len(got):])); self.assertGreater(len(got), len(keys) - 2 - (not n))
            self.assertEqual(bytes(v for _, v in uart.hear(wire.pin(uart.TXD), 520, 0)), data)

    def test_spikes_on_the_clock_line(self):
        def spikes(seed):
            rng, at = random.Random(seed), [us(5), us(6)]

            def noise(t):
                if t > at[1]: at[0] = t + us(rng.uniform(50, 150)); at[1] = at[0] + us(rng.uniform(.05, 3))
                return int(at[0] <= t < at[1])
            return noise
        data = list(random.Random(3).randbytes(8))
        kb = KeyboardPeer(); kb.out += data; host, port = plug(ps2.host(), 0, Bus(kb, rise=60, noise=spikes(4)))
        wait(host, host.got[port], 8); ask(host, port, 0xF4); wait(host, host.got[port], 9)
        self.assertEqual((host.got[port], kb.got, kb.cuts), (good(*data, 0xFA), [(0xF4, True)], 0))
        pc = ComputerPeer(); host, port = plug(ps2.device(), 0, Bus(pc, rise=60, noise=spikes(5)))
        Keyboard(host, port).press(*data); wait(host, pc.got, 8); pc.todo.append((0xEE, {})); wait(host, pc.got, 9)
        self.assertEqual((pc.got, host.got[port]), ([*data, 0xEE], good(0xEE)))

    def test_planted_mistakes_are_noticed(self):
        """One wrong word in a program must fail the same checks that the right program passes."""
        host, device = ps2.host(), ps2.device()

        def parity(level): return lambda a: a.event("parity", level, 0, "")

        def computer(p): in_time(self, ComputerSide.talk(self, KeyboardPeer(), program=p, data=b"\x1c", ms=6))

        def keyboard(p, holds=None):
            peer = ComputerPeer(holds=holds)
            in_time(self, KeyboardSide.talk(self, peer, program=p, keys=[0x1C], command=0xF4, ms=5))

        def cut(p): keyboard(p, {0: (5, 900, us(110))})
        passed = set()
        for check, program, right, wrong, which in (
                (computer, host, lambda a: a.w(us(110)), lambda a: a.w(us(60)), 1),                    # a short request
                (computer, host, parity(1), parity(0), 0),                                          # refuses good bytes
                (computer, host, parity(1), parity(0), 1),                                          # sends even parity
                (keyboard, device, parity(1), parity(0), 0),
                (keyboard, device, lambda a: a.pull(a.d), lambda a: a.free(a.d), 2),                # no acknowledge
                (keyboard, device, lambda a: a.until(0, 0, "", us(50)), lambda a: a.until(0, 0, "", us(20)), 0),
                (cut, device, lambda a: a.frame("tx_rewind"), lambda a: a.frame("tx_commit"), 0)):  # forgets a cut byte
            if check not in passed: check(program); passed.add(check)
            with self.assertRaises(AssertionError): check(plant(program, right, wrong, which))


if __name__ == "__main__":
    unittest.main()
