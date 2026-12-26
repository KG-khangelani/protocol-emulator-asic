"""New 0x24 words and host commands: moves, flags, parity, events, BRANCH_AT, channel choice. Needs Verilator.

`Model` is a clock-exact model of both channels, written from docs/specs/two-channel.md. It
knows words that take one clock, both queues and nothing of the RTL. Random programs run on
the chip and in the model at once, and every pin and every byte must agree.
"""
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.frame_unit import ethernet  # noqa: E402
from experiments.two_channel import can  # noqa: E402
from experiments.two_channel.chip import EV, Asm, Board, config, turn  # noqa: E402

PLAIN = config(30, rx_off=1)              # queues for the program, no serial receive
HALTED, FAULTED = 2, 3
needs_tools = unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")


def odd(x): return bin(x).count("1") & 1


def state(port):
    """0 run, 1 waiting, 2 halted, 3 faulted."""
    port.board.choose(port.n)
    port.hold(0, 1)
    return port.uo >> 6


class Model:
    """Two channels. A program is a list of abstract words, each one clock long, or None."""
    def __init__(self, programs, depth):
        self.depth = depth
        self.ch = [dict(words=p, pc=0, pins=0xF0, tx=[], rx=[], tx0=0, tx1=0, got=0, parity=0, flags=0, took_last=0,
                        host=1, host3=0, going=False) for p in programs]

    def room(self, n, queue):
        """Can this queue take a byte? A channel without a program takes none."""
        c = self.ch[n]
        return c["words"] is not None and len(c[queue]) < self.depth

    def events(self, n):
        c, other = self.ch[n], self.ch[1 - n]
        on = dict(tx_ready=any(last for _, last in c["tx"]), tx_level=len(c["tx"]) >= 8, rx_empty=not c["rx"],
                  host=c["host"], host3=c["host3"], tx_any=len(c["tx"]) > 0, took_last=c["took_last"],
                  rx_half=len(c["rx"]) >= self.depth // 2, peer_flag=other["flags"] >> 7 & 1,
                  peer_room=self.room(1 - n, "tx"), parity=c["parity"])
        on.update({f"f{i}": c["flags"] >> i & 1 for i in range(8)})
        return sum(bool(v) << EV[k] for k, v in on.items())

    def step(self, seen):
        """One clock. Both channels decide on the old state; bytes arrive at the end of the clock."""
        old = [(self.events(n), self.room(n, "rx"), self.room(1 - n, "tx")) for n in (0, 1)]
        arrive = []
        for n, c in enumerate(self.ch):
            if not c["going"]: continue
            event, room_here, room_there = old[n]
            op, *a = c["words"][c["pc"]]
            to = c["pc"] + 1
            if op == "set": c["pins"] = a[0]
            elif op == "halt": c["going"] = False
            elif op == "goto": to = a[0]
            elif op == "test":
                if (event >> a[0] & 1) != a[1]: to = a[2]
            elif op == "flip": c["flags"] ^= a[0]
            elif op == "mark":
                c["flags"] = c["flags"] & ~a[1] | a[0]
                if a[2]: c["parity"] = 0
            elif op == "take":
                q = c["rx"] if a[1] == "rx" else c["tx"]
                if a[1] != "copy" and not q: to = a[2]
                else:
                    b = c["got"]
                    if a[1] != "copy": b, c["took_last"] = q.pop(0)
                    c["tx1" if a[0] else "tx0"] = b
                    c["parity"] ^= odd(b)
            elif op == "give":
                source, value, last, peer, full = a
                if not (room_there if peer else room_here): to = full
                else:
                    b = dict(rx=c["got"], value=value, pins=seen[n], tx0=c["tx0"])[source]
                    arrive.append((self.ch[1 - n]["tx"] if peer else c["rx"], (b, int(last))))
                    c["parity"] ^= odd(b)
            c["pc"] = to
        for queue, byte in arrive: queue.append(byte)


def random_words(a, rng, blocks):
    """Append a random program to the assembler, and return it for the model. A jump shows on the pins."""
    words = []
    for k in range(blocks):
        kind = rng.choice(("take",) * 3 + ("give",) * 3 + ("mark", "flip", "test", "test"))
        jump, at = f"j{k}", len(words) + 3
        if kind == "take":
            reg, source = rng.getrandbits(1), rng.choice(("tx", "rx", "copy"))
            words.append(("take", reg, source, at))
            if source == "copy": a.copy(reg)
            else: a.take(reg, jump, received=source == "rx")
        elif kind == "give":
            source, value = rng.choice(("rx", "value", "pins", "tx0")), rng.getrandbits(8)
            last, peer = rng.random() < .3, rng.random() < .5
            words.append(("give", source, value, last, peer, at)); a.give(jump, source, value, last, peer)
        elif kind == "mark":
            up, clear = rng.getrandbits(4) << 4, rng.random() < .3
            down = rng.getrandbits(4) << 4 & ~up
            words.append(("mark", up, down, clear))
            a.mark([f for f in range(8) if up >> f & 1], [f for f in range(8) if down >> f & 1], clear)
        elif kind == "flip":
            f = rng.randrange(4); words.append(("flip", 1 << f)); a.frame(flip=[f])
        else:
            name, level = rng.choice(list(EV)), rng.getrandbits(1)
            words.append(("test", EV[name], level, at)); a.event(name, level, 0, jump)
        mark = (k & 3) << 4
        words += [("set", mark | 0x40), ("goto", len(words) + 3), ("set", mark | 0x80)]
        a.set(0xF0, mark | 0x40, 0xF0); a.goto(f"n{k}")
        a.label(jump); a.set(0xF0, mark | 0x80, 0xF0); a.label(f"n{k}")
    words.append(("halt",)); a.halt()
    return words


@needs_tools
class RandomMoves(unittest.TestCase):
    def test_small_queues(self):
        for seed in range(60): self.compare(seed, 3)

    def test_full_size_queues(self):
        for seed in range(100, 140): self.compare(seed, 6)

    def test_next_to_a_channel_without_a_program(self):
        for seed in range(200, 220): self.compare(seed, 4, empty=seed & 1)

    def compare(self, seed, depth_bits, empty=None):
        rng, depth = random.Random(seed), 1 << depth_bits
        board = Board(depth_bits=depth_bits)
        programs, starts = [None, None], [None, None]
        for n in (0, 1):
            if n == empty: continue
            fill, value, last = rng.choice((0, 1, depth // 2 - 1, depth - 2, depth)), rng.getrandbits(8), rng.getrandbits(1)
            tx = rng.randbytes(2)
            a = Asm()
            a.set(0xF0, 0, 0xF0)
            a.v1("SHIFT_BURST tx=4 rx=1 order=lsb period=8")          # the test connects pin 4 to pin 1
            a.loop(fill, "full"); a.give("never", "value", value, last); a.label("full")
            a.label("late"); a.event("host", 1, 4095, "late")
            a.set(0xF0, 0xF0, 0xF0); a.label("never")
            programs[n] = random_words(a, rng, 60)
            starts[n] = (fill, value, last, tx)
            board.load(n, a.build(), PLAIN, tx0=tx[0], tx1=tx[1])
        pins, mixed = [0, 0], []

        def line(t, drive):
            loop = drive[0] >> 4 & 1
            pins.append(rng.getrandbits(8) if mixed else loop << 1 | (drive[0] & 1) << 5)
            return pins[-1]
        board.lines[0] = line
        used = [n for n in (0, 1) if n != empty]
        board.start(used[0])
        model = Model(programs, depth)
        for n in used:
            fill, value, last, tx = starts[n]
            c, port = model.ch[n], board.port(n)
            for _ in range(rng.choice((0, 1, 5, depth - 1, depth))):
                b = rng.getrandbits(8), int(rng.random() < .3)
                port.push(*b); c["tx"].append(b)
            if rng.getrandbits(1): port.command(11); c["host3"] = 1
            for _ in range(200): board.tick()
            c.update(rx=[(value, last)] * fill, parity=odd(value) & fill, tx0=tx[0], tx1=tx[1], got=tx[0] << 1 & 255)
            self.assertEqual(port.look(2), c["got"])
        mixed.append(True)
        busy, commands = 400, [(rng.randrange(3), n) for n in used]
        board.ui = 0
        for gap, n in commands:                       # let the channels go a few clocks apart
            for t in range(gap + 1): self.together(board, model, pins, seed)
            self.release(board, model, pins, n, seed)
        for _ in range(busy): self.together(board, model, pins, seed)
        for n in used:
            c, port = model.ch[n], board.port(n)
            self.assertFalse(c["going"])
            self.assertEqual((state(port), port.look(1), port.look(4), port.tx_count(), port.rx_count()),
                             (HALTED, c["tx0"], c["tx1"], len(c["tx"]), min(31, len(c["rx"]))), seed)
            self.assertEqual(port.look(12) | port.look(13) << 8, model.events(n) & 0xFFFF, seed)
            self.assertEqual([port.pop() for _ in c["rx"]], [(b, last) for b, last in c["rx"]], seed)
            self.assertEqual((port.rx_count(), port.look(16)), (0, 0))
        board.close()

    def release(self, board, model, pins, n, seed):
        """Set the host flag of one channel, clock by clock beside the model."""
        for code in ([9 + n] if board.chosen != n else []) + [4]:
            board.chosen = n if code != 4 else board.chosen
            board.toggle["c"] ^= 1
            board.ui = 0x40 | board.toggle["c"] << 4 | code
            for _ in range(5): self.together(board, model, pins, seed)

    def together(self, board, model, pins, seed):
        t = len(pins)
        board.tick()
        model.step((pins[t - 2], turn(pins[t - 2])))
        for n, c in enumerate(model.ch):
            if c["words"] is None: continue
            value, oe = board.drive(n)
            if not c["going"] and c["pc"] == 0:       # the start mark: the program begins in the next clock
                c["going"] = value & 0xF0 == 0xF0
            else: self.assertEqual((oe & 0xF0, value & 0xF0), (0xF0, c["pins"]), (seed, n, board.t))


@needs_tools
class Words(unittest.TestCase):
    def on_both(self, make):
        """Run a check on channel A and on channel B. The other channel stays empty."""
        for n in (0, 1):
            with self.subTest(channel="AB"[n]): make(n)

    def one(self, n, a, cfg=PLAIN, line=None, **kw):
        """A new chip with one program, started."""
        board = Board(*((None, line) if n else (line, None)))
        port = board.port(n)
        port.load(a.build() if isinstance(a, Asm) else a, cfg, **kw)
        return port

    def test_two_parts_in_one_move_fault(self):
        def check(n):
            for parts in range(8):
                a = Asm(); a.set(0xF0, 0x50, 0xF0); a.give("on", "value", 7); a.label("on")
                a.words.append(0x88200100 | parts << 24)
                a.halt()
                port = self.one(n, a, tx0=1, tx1=2)
                for _ in range(5): port.tick()
                bad = bin(parts).count("1") > 1
                self.assertEqual(state(port), FAULTED if bad else HALTED, parts)
                self.assertEqual((port.drive[0] & 0xF0, port.drive[1]), (0x50, 0xF0))
                if bad: self.assertEqual((port.look(1), port.look(4), port.rx_count(), port.look(6)), (1, 2, 1, 2))
                port.close()
        self.on_both(check)

    def test_exact_time_choice(self):
        """The branch comes after exactly 2(d+1) clocks and depends on one sample, two clocks old."""
        def check(n):
            rng = random.Random(n)
            for clocks in (2, 4, 6, 60, 510, 512):
                pin, level = rng.randrange(4), rng.getrandbits(1)
                a = Asm()
                a.label("top"); a.set(0xF0, 0x10, 0xF0); a.branch_at(pin, level, clocks, "hit", "miss")
                a.label("hit"); a.set(0xF0, 0x20, 0xF0); a.goto("top")
                a.label("miss"); a.set(0xF0, 0x40, 0xF0); a.goto("top")
                levels = []

                def line(t, drive): levels.append(rng.getrandbits(8)); return levels[-1]
                port, seen = self.one(n, a, line=line), []
                for _ in range(40 * (clocks + 3)):
                    port.tick(); seen.append((len(levels) - 1, port.drive[0] >> 4))
                marks = [t for (t, v), (_, before) in zip(seen[1:], seen) if v == 1 and before != 1]
                result = dict(seen)
                self.assertGreater(len(marks), 35)
                for m in marks[1:-1]:
                    self.assertEqual(result[m + clocks], 1)
                    want = 2 if levels[m + clocks - 2] >> pin & 1 == level else 4
                    self.assertEqual(result[m + clocks + 1], want, (clocks, pin, level))
                port.close()
        self.on_both(check)

    def test_exact_time_choice_leaves_a_loop_and_a_partial_shift(self):
        def check(n):
            a = Asm()
            for _ in range(3): a.v1("SHIFT_STEP tx=4 rx=1 order=lsb")
            a.loop(9, "end"); a.branch_at(0, 1, 2, "end", "out"); a.wait(0); a.label("end"); a.halt()
            a.label("out"); a.loop(2, "done"); a.v1("SHIFT_BURST tx=4 rx=1 order=lsb period=2"); a.label("done"); a.halt()
            port = self.one(n, a, tx0=0xFF)
            for _ in range(60): port.tick()
            self.assertEqual((state(port), port.look(6)), (HALTED, len(a.words) - 1)); port.close()
        self.on_both(check)

    def test_the_host_goes_first(self):
        """A pop and a take, or a push and a give, in the same clock: only the host's counts."""
        def take(n):
            jumps = []
            for wait in range(30):
                a = Asm()
                for k in range(1, 9): a.give("on", "value", k)
                a.label("on"); a.label("w"); a.event("host", 1, 4095, "w"); a.wait(wait); a.set(0xF0, 0x10, 0xF0)
                a.take(0, "jump", received=True); a.halt()
                a.label("jump"); a.set(0xF0, 0x20, 0xF0); a.halt()
                port = self.one(n, a)
                for _ in range(20): port.tick()
                port.command(4); port.pop()
                for _ in range(60): port.tick()
                jumped = port.drive[0] & 0xF0 == 0x20
                self.assertEqual(port.rx_count(), 7 if jumped else 6, wait)
                self.assertEqual(port.look(16), 2 if jumped else 3)
                self.assertIn(port.look(1), (0,) if jumped else (1, 2))
                if jumped: jumps.append(wait)
                port.close()
            self.assertEqual(len(jumps), 1)
        self.on_both(take)

        def give(n):
            jumps = []
            for wait in range(60):
                a = Asm(); a.label("w"); a.event("host", 1, 4095, "w"); a.wait(wait)
                a.give("jump", "value", 0xAA, last=True, peer=True); a.halt(); a.label("jump"); a.set(0xF0, 0x20, 0xF0); a.halt()
                b = Asm(); b.label("t"); b.take(0, "t"); b.label("g"); b.give("g", "tx0"); b.goto("t")
                board = Board(); giver, other = board.port(n), board.port(1 - n)
                board.load(1 - n, b.build(), PLAIN); board.load(n, a.build(), PLAIN); board.start(n)
                giver.command(4); other.push(0x55)
                for _ in range(80): board.tick()
                got = [other.pop()[0] for _ in range(other.rx_count())]
                jumped = giver.drive[0] & 0xF0 == 0x20
                self.assertEqual(sorted(got), [0x55] if jumped else [0x55, 0xAA], wait)
                if jumped: jumps.append(wait)
                board.close()
            self.assertEqual(len(jumps), 1)
        self.on_both(give)

    def test_no_take_while_the_unit_sends(self):
        def check(n):
            line = ethernet.Line()
            a = Asm(); a.label("w"); a.event("tx_ready", 1, 4095, "w"); a.frame(send=True, payload=True, crc=1)
            a.label("busy"); a.take(1, "failed"); a.goto("took"); a.label("failed"); a.event("tx_busy", 0, 0, "busy")
            a.set(0xF0, 0x10, 0xF0); a.halt()
            a.label("took"); a.event("tx_busy", 1, 0, "late"); a.set(0xF0, 0x20, 0xF0); a.label("late"); a.halt()
            port = self.one(n, a, ethernet.CFG + b"\0", line)
            body = bytes(range(1, 13))
            for i, b in enumerate(body): port.push(b, last=i == 11)
            port.push(0x99)
            for _ in range(2000): port.tick()
            self.assertEqual([x[0] for x in ethernet.decode(line.log)], [ethernet.wire(body)])
            self.assertEqual((port.look(4), port.tx_count(), port.drive[0] & 0x20), (0x99, 0, 0)); port.close()
        self.on_both(check)

    def test_the_place_for_the_end_of_a_frame_is_kept(self):
        """The program gives bytes as fast as it can while a long frame arrives. The end mark still finds room."""
        def check(n):
            for size in (30, 130):
                line = ethernet.Line()
                a = Asm(); a.label("w"); a.event("in_frame", 1, 4095, "w"); a.label("g"); a.give("g", "value", 0xEE); a.goto("g")
                port = self.one(n, a, ethernet.CFG + b"\0", line)
                line.send(port.t * ethernet.NS + 500, ethernet.wire(bytes(size)))
                for _ in range(size * 50 + 1500): port.tick()
                self.assertEqual(port.tx_count(), 0)
                got = []
                while port.rx_count() and len(got) < 64:
                    bad = port.look(10) >> 1 & 1; got.append((*port.pop(), bad))
                ends = [i for i, x in enumerate(got) if x[1]]
                self.assertEqual((len(got), len(ends), got[ends[0]][2]), (64, 1, 1), size)
                port.close()
        self.on_both(check)

    def test_a_give_beside_a_received_byte(self):
        """A give in the very clock in which the unit stores a byte jumps, and neither byte is lost.
        A byte is stored every 48 clocks and given every 49, so every phase occurs."""
        def check(n):
            raw = ethernet.wire(bytes(range(28)))
            self.assertNotIn(0xEE, raw)
            for start in (1, 25):
                line = ethernet.Line()
                a = Asm(); a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(start)
                for k in range(28): a.label(k); a.give(k, "value", 0xEE); a.wait(47)
                a.halt()
                port = self.one(n, a, ethernet.CFG + b"\0", line)
                line.send(port.t * ethernet.NS + 500, raw)
                for _ in range(2500): port.tick()
                got = [port.pop()[0] for _ in range(60)]
                self.assertEqual(port.rx_count(), 0)
                self.assertEqual(bytes(b for b in got if b != 0xEE), raw[8:], start)
                port.close()
        self.on_both(check)

    def test_receiver_off(self):
        """Bit 1 of the last configuration byte: nothing on the line reaches the queue, and sending still works."""
        def check(n):
            for off in (0, 2):
                line = ethernet.Line()
                a = Asm(); a.give("on", "value", 0x42); a.label("on"); a.label("w"); a.event("tx_ready", 1, 4095, "w")
                a.frame(send=True, payload=True, crc=1); a.halt()
                port = self.one(n, a, ethernet.CFG + bytes([off]), line)
                raw = ethernet.wire(bytes(range(20))); line.send(port.t * ethernet.NS + 500, raw)
                for b in b"abc": port.push(b, last=b == ord("c"))
                for _ in range(2500): port.tick()
                self.assertEqual([port.pop()[0] for _ in range(port.rx_count())], [0x42] if off else [0x42, *raw[8:]])
                self.assertEqual(port.event("rx_done"), int(not off))
                self.assertEqual([x[0] for x in ethernet.decode(line.log)], [ethernet.wire(b"abc")]); port.close()
        self.on_both(check)


@needs_tools
class Host(unittest.TestCase):
    """Choosing a channel, and what the host reads."""
    IDLE = [0x40000000 | 65535] * 200

    def test_choice(self):
        board = Board(); a, b = board.ports
        self.assertEqual(board.look(14) >> 7, 0)                 # a reset picks A
        for p in (a, b): board.load(p.n, self.IDLE, PLAIN, tx0=0xA0 | p.n)
        for show in (1, 0, 1):
            board.start(show); self.assertEqual((board.look(14) >> 7, board.look(1)), (show, 0xA0 | show))
        self.assertEqual(board.read(14) >> 7, 1); self.assertEqual(board.read(1), 0xA1)   # load mode keeps the choice
        board.start(0)
        for _ in range(3):
            for p in (a, b, b, a): self.assertEqual((p.look(1), p.look(14) >> 7, p.look(7)), (0xA0 | p.n, p.n, 0x24))
        b.look(1); board.tick(0, 0, 0); self.assertEqual(board.look(14) >> 7, 0)
        board.close()

    def test_a_new_choice_forgets_half_a_byte_and_both_marks(self):
        for n in (0, 1):
            board = Board(); one, two = board.port(n), board.port(1 - n)
            for p in board.ports: board.load(p.n, self.IDLE, PLAIN)
            board.start(n)
            one.command(1); two.push(0x11); self.assertEqual((two.tx_count(), two.event("tx_ready")), (1, 0))
            one.command(2); two.push(0x22); self.assertEqual((two.tx_count(), two.look(4), one.look(4)), (2, 0, 0))
            board.choose(n); board.toggle["n"] ^= 1; board.hold(0x20 | board.toggle["n"] << 4 | 5)
            two.push(0x33, last=True); self.assertEqual((two.tx_count(), two.event("tx_ready"), one.tx_count()), (3, 1, 0))
            two.command(6); self.assertEqual((two.tx_count(), one.tx_count()), (0, 0))
            board.close()

    def test_commands_reach_only_the_chosen_channel(self):
        events = {4: ("host", 1), 5: ("host", 0), 7: ("host2", 1), 8: ("host2", 0)}
        board = Board(); state_ = [{"host": 0, "host2": 0, 3: 0, "tx": 0, "alt": 0} for _ in (0, 1)]
        for p in board.ports: board.load(p.n, self.IDLE, PLAIN)
        board.start(0); rng = random.Random(1)
        for _ in range(300):
            n = rng.getrandbits(1); port, s = board.port(n), state_[n]
            code = rng.choice((4, 5, 6, 7, 8, 11, 12, "push", "push", "alt"))
            if code == "push": port.push(rng.getrandbits(8)); s["tx"] = min(64, s["tx"] + 1)
            elif code == "alt": s["alt"] = rng.getrandbits(8); port.push(s["alt"], alt=True)
            else:
                port.command(code)
                if code == 6: s["tx"] = 0
                elif code in (11, 12): s[3] = int(code == 11)
                else: s[events[code][0]] = events[code][1]
            for p, s in zip(board.ports, state_):
                self.assertEqual((p.tx_count(), p.look(4), p.event("host"), p.event("host2")), (s["tx"], s["alt"], s["host"], s["host2"]))
                self.assertEqual(p.look(11), min(31, s["tx"]) << 3 | s[3] << 2 | s["host2"] << 1 | s["host"])
        for p in board.ports: p.command(11)
        board.start(0)
        for p in board.ports: self.assertEqual((p.look(11), p.look(15)), (0, 0))        # a stop clears them all
        board.close()

    def test_status_of_both_channels(self):
        """Selector 14, one bit at a time, in both modes."""
        board = Board(); a, b = board.ports
        for _ in range(3): board.tick(0xA7, 0)
        self.assertEqual(board.read(14), 0b00010010)              # reset: A chosen, no program, both have room
        halt = Asm(); halt.halt()
        give = Asm(); give.give("on", "value", 1); give.label("on"); give.words += self.IDLE[:3]
        board.load(0, halt.build(), PLAIN); board.start(0)
        for _ in range(9): board.tick()
        self.assertEqual(a.look(14), 0b00010110)
        board.load(1, give.build(), PLAIN); board.start(0)
        for _ in range(9): board.tick()
        self.assertEqual(a.look(14), 0b01011110); self.assertEqual(b.look(14), 0b11011110)
        self.assertEqual(a.look(14), 0b01011110)
        for k in range(1, 35):
            b.push(k); self.assertEqual(b.look(14), 0b11001110 | (k <= 32) << 4)
        for k in range(1, 35):
            a.push(k); self.assertEqual(a.look(14), 0b01001100 | (k <= 32) << 1)
        b.pop(); self.assertEqual(b.look(14), 0b11000100)
        board.close()

    def test_counts(self):
        """Selectors 10 and 11 stop at 31. Selector 15 is exact."""
        for n in (0, 1):
            a = Asm(); a.loop(40, "e"); a.give("e", "value", 5); a.label("e"); a.words += self.IDLE[:9]
            board = Board(); port = board.port(n); port.load(a.build(), PLAIN)
            for _ in range(60): board.tick()
            for k in range(40, 0, -1): self.assertEqual((port.look(10), port.pop()), (min(31, k) << 3, (5, 0)))
            self.assertEqual(port.look(10), 0)
            for k in range(70):
                self.assertEqual((port.look(11) >> 3, port.look(15)), (min(31, k), min(64, k))); port.push(k)
            self.assertEqual(port.tx_count(), 64); board.close()

    def test_pins_of_both_channels(self):
        """Both programs set random pins in every clock. Channel B is turned by four, and A wins."""
        rng = random.Random(2)
        both = [[(rng.getrandbits(8), rng.getrandbits(8)) for _ in range(200)] for _ in (0, 1)]
        board = Board()
        for n in (0, 1): board.load(n, [0xFF0000 | oe << 8 | v for v, oe in both[n]], PLAIN)
        board.start(1, run=False)
        for k, ((va, oa), (vb, ob)) in enumerate(zip(*both)):
            board.tick(0x60 | 12, 0)
            vb, ob = turn(vb), turn(ob)
            self.assertEqual(board.pins[1], oa | ob, k)
            self.assertEqual(board.pins[0] & board.pins[1], va & oa | vb & ob & ~oa, k)
        for _ in range(3): board.tick()
        self.assertEqual([state(p) for p in board.ports], [FAULTED] * 2)    # the end of the program
        board.close()

    def test_an_empty_channel_drives_nothing(self):
        for n in (0, 1):
            board = Board(); board.load(n, [0x00FFFFA5] + self.IDLE, PLAIN); board.start(1 - n)
            for _ in range(5): board.tick()
            self.assertEqual(board.pins, (turn(0xA5) if n else 0xA5, 0xFF)); board.close()
            board = Board(); board.load(n, [0x00FF0FA5] + self.IDLE, PLAIN); board.start(1 - n)
            for _ in range(5): board.tick()
            self.assertEqual(board.pins[1], 0xF0 if n else 0x0F); board.close()


class CanLine:
    """The CAN bus at one channel, clock by clock: a scripted level, and the chip's own after some delay."""
    def __init__(self, script=lambda t: 1, delay=0, heard=True):
        self.script, self.heard, self.log, self.others = script, heard, [], 0
        self.pipe = [1] * delay

    def __call__(self, t, drive):
        value, oe = drive
        self.log.append((oe & 1, value & 1, value >> 4 & 1))       # (driven by the unit, level, program's mark)
        self.others |= oe & 0xEE                                   # no pin but 0 and 4 may ever be driven
        self.pipe.append(value & 1 if oe & 1 else 1)
        own = self.pipe.pop(0)
        return (self.script(t) & (own if self.heard else 1)) << 2

    def sent(self):
        """[(start, levels per clock)] of every stretch that the unit drives."""
        out = []
        for i, (oe, v, _) in enumerate(self.log):
            if oe and (not i or not self.log[i - 1][0]): out.append((i, []))
            if oe: out[-1][1].append(v)
        return out


@needs_tools
class CanUnit(unittest.TestCase):
    """The unit's own CAN rules, seen clock by clock. The program leaves UIO0 alone, so each driven clock is the unit's."""
    HALF = 30
    BIT = 2 * HALF

    def chip(self, n, line, a, half=HALF, **kw):
        poly = can.POLY
        cfg = config(half, can=1, split=1, idle=1, a=(15, poly, 0), b=(15, poly, 0), **kw)
        board = Board(*((None, line) if n else (line, None)))
        port = board.port(n); port.load(a.build(), cfg)
        return port

    def sender(self):
        """Send every queued frame. Pin 4 shows event 17."""
        a = Asm(); a.set(0x10, 0, 0x10)
        a.label("w"); a.event("tx_ready", 1, 4095, "w"); a.frame(send=True, payload=True, crc=1)
        a.label("s"); a.event("sending", 1, 4095, "s"); a.set(0x10, 0x10, 0x10)
        a.label("e"); a.event("sending", 0, 4095, "e"); a.set(0x10, 0, 0x10); a.goto("w")
        return a

    def both(self, make):
        for n in (0, 1):
            with self.subTest(channel="AB"[n]): make(n)

    def test_every_clock_of_a_sent_frame(self):
        """Bit lengths, stuffing, the last stuffed bit and the release, also with a slow transceiver."""
        def check(n):
            rng = random.Random(n)
            frames = [can.random_frame(rng) for _ in range(12)]
            frames += [(0, False, False, 9, bytes(8)), (0x7FF, False, True, 8, b""), (0x15, True, False, 15, b"\xff" * 8)]
            for delay in (0, 25):
                line = CanLine(delay=delay); port = self.chip(n, line, self.sender()); start = len(line.log)
                for f in frames:
                    raw = can.pack(*can.as_sent(f))
                    while port.tx_count(): port.tick()
                    for i, b in enumerate(raw): port.push(b, last=i == len(raw) - 1)
                for _ in range(200 * self.BIT): port.tick()
                sent = line.sent(); self.assertEqual(len(sent), len(frames)); self.assertGreater(sent[0][0], start)
                self.assertEqual(line.others, 0)
                for f, (at, levels) in zip(frames, sent):
                    bits = can.stuffed(can.frame_bits(*f))
                    self.assertEqual(levels, [b for b in bits for _ in range(self.BIT)], f)
                    self.assertEqual([m for _, _, m in line.log[at + 4:at + len(levels)]], [1] * (len(levels) - 4))
                    self.assertEqual([m for _, _, m in line.log[at - 60:at]], [0] * 60)
                port.close()
        self.both(check)

    def test_a_dominant_bit_that_the_bus_does_not_show(self):
        """A dead transceiver: the unit lets go at the sample point of the start bit, and says so."""
        def check(n):
            line = CanLine(heard=False); a = Asm()
            a.label("w"); a.event("tx_ready", 1, 4095, "w"); a.frame(send=True, payload=True, crc=1); a.halt()
            port = self.chip(n, line, a)
            for i, b in enumerate(can.pack(0x123, b"x")): port.push(b, last=i == 3)
            for _ in range(20 * self.BIT): port.tick()
            (_, levels), = line.sent()
            self.assertEqual(set(levels), {0}); self.assertIn(len(levels), range(self.BIT * 3 // 4, self.BIT * 3 // 4 + 4))
            self.assertEqual((port.event("under"), port.event("tx_busy")), (1, 0)); port.close()
        self.both(check)

    def pulse(self, n, half, low, a=None):
        """The bus: idle, then dominant for `low` clocks."""
        def script(t): return not at[0] <= t < at[0] + low if at else 1
        at = []; idle = Asm(); idle.words = [0x40000000 | 65535] * 9
        port = self.chip(n, CanLine(script), a or idle, half)
        for _ in range(24 * half): port.tick()
        at.append(port.t + 3)
        for _ in range(low + 3 * half): port.tick()
        return port

    def test_sample_point(self):
        """A bit is taken at three quarters, counted from the falling edge of the start bit."""
        def check(n):
            for half in (8, 15, 30, 120):
                point = half + half // 2
                for low in (half, point - 1, point, point + 1, point + 2):
                    port = self.pulse(n, half, low)
                    self.assertEqual(port.event("in_frame"), int(low > point), (half, low)); port.close()
        self.both(check)

    def test_a_late_edge_moves_the_clock_by_a_quarter_bit_at_most(self):
        """The second falling edge comes 24 clocks late. The next sample is 45 - (24 - 15) = 36 clocks after it."""
        def check(n):
            for low, want in ((30, 3), (36, 3), (37, 2), (44, 2)):
                at = []

                def script(t):
                    x = t - at[0] if at else -1
                    if x < 0: return 1
                    if x < 204: return int(60 <= x < 144 or x >= 144 + low)
                    return x // 60 & 1
                a = Asm(); a.words = [0x40000000 | 65535] * 9
                port = self.chip(n, CanLine(script), a, stream=1)
                for _ in range(24 * self.HALF): port.tick()
                at.append(port.t + 3)
                for _ in range(60 * 30): port.tick()
                self.assertEqual(port.pop()[0], want, low); port.close()
        self.both(check)

    def test_the_bus_must_be_quiet_first(self):
        """After k one-level bits a start bit of another node is joined if k is ten. Alone, the unit starts after eleven."""
        def check(n):
            for k in (5, 7, 9, 10, 14):
                script = lambda t: not (at[0] <= t < at[0] + 60 or at[0] + 60 * (k + 1) <= t < at[0] + 60 * (k + 2)) if at else 1
                at, line = [], CanLine(lambda t: script(t))
                a = Asm(); a.label("w"); a.event("host", 1, 4095, "w"); a.frame(send=True, payload=True, crc=1); a.halt()
                port = self.chip(n, line, a)
                for i, b in enumerate(can.pack(0x123, b"x")): port.push(b, last=i == 3)
                for _ in range(20): port.tick()
                at.append(port.t + 3); origin = len(line.log) + 3
                for _ in range(70): port.tick()
                port.command(4)                           # the send waits from here on
                for _ in range(60 * 10 - 40): port.tick()
                self.assertEqual((line.sent(), port.event("tx_busy"), port.event("under")), ([], 1, 0))
                for _ in range(60 * 20): port.tick()
                first = line.sent()[0][0] - origin
                begin = 60 * 11 if k == 10 else 60 * 12 if k > 10 else 60 * (k + 2 + 11)
                self.assertIn(first - begin, range(0, 6), k); port.close()
        self.both(check)

    def test_a_start_bit_counts_after_ten_quiet_bits(self):
        def check(n):
            for k in range(6, 13):
                script = lambda t: not (at[0] <= t < at[0] + 60 or at[0] + 60 * (k + 1) <= t < at[0] + 60 * (k + 2)) if at else 1
                at = []; a = Asm(); a.words = [0x40000000 | 65535] * 9
                port = self.chip(n, CanLine(lambda t: script(t)), a)
                for _ in range(20): port.tick()               # too short for an idle bus: the first pulse starts no frame
                at.append(port.t + 3)
                for _ in range(60 * (k + 2)): port.tick()
                self.assertEqual(port.event("in_frame"), int(k >= 10), k); port.close()
        self.both(check)

    def test_seven_quiet_bits(self):
        """Event 16 comes at the seventh one-level sample after the last zero."""
        def check(n):
            a = Asm(); a.set(0x10, 0, 0x10); a.label("a"); a.event("quiet", 1, 4095, "a")
            a.label("b"); a.event("quiet", 0, 4095, "b"); a.set(0x10, 0x10, 0x10)
            a.label("c"); a.event("quiet", 1, 4095, "c"); a.set(0x10, 0, 0x10); a.halt()
            port = self.pulse(n, self.HALF, 60, a); line = port.board.lines[n]
            for _ in range(600): port.tick()
            marks = [i for i, x in enumerate(line.log) if x[2]]
            zero = marks[0]                                    # just after the sample of the only zero
            self.assertIn(marks[-1] + 1 - zero, range(7 * 60 - 2, 7 * 60 + 3)); port.close()
        self.both(check)

    def test_emptying_the_queue_while_the_bus_is_busy(self):
        """A send that waits for the bus ends as an underrun, and the next frame goes out whole."""
        def check(n):
            for wait in range(3, 63, 4):
                line = CanLine(lambda t: int(t > busy[0] or t // 60 & 1)); busy = [1 << 40]
                a = Asm(); a.label("w"); a.event("host", 1, 4095, "w"); a.frame("host_clear", send=True, payload=True, crc=1)
                a.goto("w"); port = self.chip(n, line, a)
                old, new = can.pack(0x123, b"old"), can.pack(0x456, b"new!")
                for i, b in enumerate(old): port.push(b, last=i == len(old) - 1)
                port.command(4)
                for _ in range(wait): port.tick()
                self.assertEqual((port.event("tx_busy"), port.tx_count()), (1, len(old) - 1))
                port.command(6)
                self.assertEqual((port.event("tx_busy"), port.event("under"), port.tx_count()), (0, 1, 0))
                busy[0] = port.t
                for i, b in enumerate(new): port.push(b, last=i == len(new) - 1)
                port.command(4)
                for _ in range(100 * self.BIT): port.tick()
                (_, levels), = line.sent()
                self.assertEqual(levels[::60], can.stuffed(can.frame_bits(0x456, False, False, 4, b"new!"))); port.close()
        self.both(check)

    def test_a_send_with_an_empty_queue(self):
        def check(n):
            line = CanLine(); a = Asm(); a.frame(send=True, payload=True, crc=1); a.halt(); port = self.chip(n, line, a)
            for _ in range(10): port.tick()
            self.assertEqual((port.event("tx_busy"), port.event("under")), (0, 1))
            for _ in range(20 * self.BIT): port.tick()
            self.assertEqual(line.sent(), []); port.close()
        self.both(check)

    def test_length_field_above_eight(self):
        """Lengths 9 to 15 mean eight data bytes. The field itself arrives unchanged."""
        def check(n):
            peer = can.Node(60.1); c = can.join(can.Bus([peer]), 1_000_000, (n,)); port = c.ports[0]
            out = [(0x100 + dlc, ext, False, dlc, bytes([dlc] * 8)) for dlc in range(8, 16) for ext in (False, True)]
            back = [(f[0] ^ 1, *f[1:]) for f in out]
            peer.queue += back
            for f in out: c.send(port, *can.as_sent(f))
            c.run(36 * 160 * 60)
            self.assertEqual((peer.got, c.got[port]), (out, back))
            self.assertEqual((peer.errors, c.records[port]), ([], [])); port.close()
        self.both(check)

    def test_every_bit_of_a_received_frame(self):
        """The bytes in the receive queue against the table of the contract, with the reserved bits at any level."""
        def check(n):
            rng = random.Random(50 + n); wire, want = [1] * 12, []
            for i in range(24):
                ext = i % 2; ident, dlc = "".join(rng.choices("01", k=29 if ext else 11)), rng.randrange(9)
                rtr, srr, r1, r0 = (str(rng.getrandbits(1)) for _ in range(4))
                data = "" if rtr == "1" else "".join(rng.choices("01", k=8 * dlc))
                size = f"{dlc:04b}"
                if ext:
                    sent = "0" + ident[:11] + srr + "1" + ident[11:] + rtr + r1 + r0 + size + data
                    kept = "000000" + ident[:11] + srr + "1" + "0000" + ident[11:] + rtr + r1 + r0 + size + data
                else:
                    sent = "0" + ident + rtr + "0" + r0 + size + data
                    kept = "000000" + ident + rtr + "0" + r0 + size + data
                bits = [int(b) for b in sent]
                wire += can.stuffed(bits + can.field(can.crc15(bits), 15)) + [1] * 13
                want += [(int(kept[k:k + 8], 2), k + 8 == len(kept)) for k in range(0, len(kept), 8)]
            a = Asm(); a.set(1, 1, 1); a.frame("drop", "ack")
            a.label("w"); a.event("rx_done", 1, 4095, "w"); a.event("rx_err", 0, 0, "bad"); a.event("crc_b", 1, 0, "bad")
            a.frame("commit", "ack"); a.goto("w")
            a.label("bad"); a.halt()
            begin, got = [1 << 40], []                         # loading takes clocks too
            port = self.chip(n, CanLine(lambda t: wire[(t - begin[0]) // 60] if 0 <= t - begin[0] < 60 * len(wire) else 1), a)
            begin[0] = port.t + 2
            for _ in range(len(wire) + 4):
                while port.rx_count(): got.append(tuple(port.pop()))
                for _ in range(60): port.tick()
            self.assertEqual([(b, bool(last)) for b, last in got], want); self.assertEqual(state(port), 1); port.close()
        self.both(check)


if __name__ == "__main__":
    unittest.main()
