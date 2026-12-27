"""New 0x24 words and host commands: moves, waits, stamps, flags, events, live loading, a host without a clock.
Needs Verilator.

`Model` is a clock-exact model of the whole chip as its pins show it, except for the serial
unit, which stays silent here. It is written from docs/specs/two-channel.md and docs/isa.md,
and follows the chip only in the open points that it lists. It reads the program words that
the host really loaded, and shares no code with the chip or its assembler. `Twin` runs the
chip and the model side by side: every clock compares all pins and uo_out, which shows the
state and the pc, or the register that the host reads. `Loose` does the same for a host with a
clock of its own, whose pins arrive one by one.
"""
import random
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.frame_unit import ethernet  # noqa: E402
from experiments.two_channel import can  # noqa: E402
from experiments.two_channel.chip import EV, Asm, Board, config  # noqa: E402

PLAIN = config(30, rx_off=1)              # queues for the program, no serial receive
RUN, WAITING, HALTED, FAULTED = range(4)
needs_tools = unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")


def odd(x): return bin(x).count("1") & 1
def turn(x): return (x >> 4 | x << 4) & 255                  # the pins of channel B


def state(port):
    """0 run, 1 waiting, 2 halted, 3 faulted."""
    port.board.choose(port.n)
    port.hold(0, 1)
    return port.uo >> 6


# Events by number. The others belong to the serial unit and are false here.
EVENTS = {6: lambda c: any(last for _, last in c.tx), 7: lambda c: len(c.tx) >= 8, 8: lambda c: not c.rx,
          9: lambda c: c.host, 11: lambda c: c.stall, 16: lambda c: c.quiet >= 7, 18: lambda c: bool(c.tx),
          19: lambda c: c.marked, 20: lambda c: len(c.rx) >= c.depth // 2, 21: lambda c: c.peer_flag,
          22: lambda c: c.peer_room and not c.push, 23: lambda c: c.host3, 28: lambda c: c.parity}
for _f in range(8): EVENTS[_f + (12 if _f < 4 else 20)] = lambda c, f=_f: c.flags >> f & 1


class Side:
    """One channel of the model. In `run`, and in all that it calls, each `yield` ends a clock."""
    def __init__(self, depth, saw):
        self.depth, self.saw = depth, saw                    # saw: what happened, to show that a test met it
        self.store, self.count, self.length, self.bank = bytearray(1024), 0, 0, 0
        self.ready = self.error = self.open = 0
        self.cfg = [0] * 19
        self.tx0 = self.tx1 = self.got = self.valid = 0
        self.stop()

    def stop(self):
        """No program, open for loading, or load mode: pins free, queues empty, flags clear."""
        self.state = self.pc = self.value = self.oe = self.turn = 0
        self.loop = self.shift = self.out = None
        self.tx, self.held, self.rx = [], [], []             # (byte, end mark). held: taken, but kept for a resend
        self.lost = self.marked = self.parity = self.flags = self.host = self.stall = self.host3 = 0
        self.age, self.level, self.sample, self.quiet = -1, 0, 0, 0
        self.program, self.fresh = self.run(), True

    # ---- the loader
    def write(self, place, byte):
        """One loader write. The place is what ui_in[5:0] is in load mode."""
        if place == 0x28: self.cfg = self.cfg[1:] + [byte]
        if place == 0x21: self.tx0, self.valid = byte, 0
        if place == 0x24: self.tx1, self.valid = byte, 0
        if place not in (*range(0x20), 0x20, 0x25): return
        if self.error and place != 0x25: self.saw.add("blocked by an error"); return
        index = self.bank * 8 + (place >> 2)                 # words fill the store in order, without a hole
        good = byte < 32 if place == 0x25 else 0 < byte <= self.count if place == 0x20 else index <= min(self.count, 254)
        if not good:
            self.saw.add(("refused", max(place, 0x1F)))
            self.error, self.bank, self.length, self.ready = 1, 0, 0, 0
        elif place == 0x25:
            if self.error: self.saw.add("error forgotten")
            self.error, self.bank, self.length, self.ready = 0, byte, 0, 0
        elif place == 0x20: self.bank, self.length, self.ready = 0, byte, 1
        else:
            if index == self.count: self.store[4 * index:4 * index + 4] = bytes(4); self.count += 1
            self.store[4 * index + (place & 3)] = byte; self.ready = 0

    def stored(self, place):
        index = self.bank * 8 + (place >> 2)
        return self.store[4 * index + (place & 3)] if index < self.count else 0

    # ---- the program
    def step(self, now, seen, pop, push, peer_room, peer_flag):
        """One clock. seen: the pins two clocks ago. pop: the host reads here. push: it writes to the other channel."""
        self.now, self.seen, self.pop, self.push, self.peer_room, self.peer_flag = now, seen, pop, push, peer_room, peer_flag
        self.out, self.fresh = None, False
        next(self.program, None)
        # NRZI samples half a bit after the last change, and then once per bit.
        half, line = self.cfg[0], seen >> (2 if self.cfg[1] & 4 else 0) & 1
        self.age = 0 if line != self.level else self.age + 1
        self.level = line
        if self.age % (2 * half) == half - 1:                # half is 2 or more here
            self.quiet = self.quiet + 1 if line == self.sample else 0
            self.sample = line

    def waiting(self): return len(self.tx) + len(self.held)

    def event(self, number): return bool(EVENTS.get(number, lambda c: False)(self))

    def next(self):
        self.pc += 1
        if self.loop and self.pc == self.loop[1]:
            self.loop[2] -= 1
            if self.loop[2]: self.pc = self.loop[0]
            else: self.loop = None
        return True

    def jump(self, to):
        if self.loop or self.shift: self.saw.add("a jump clears a loop" if self.loop else "a jump clears a shift")
        self.pc, self.loop, self.shift = to, None, None
        return True

    def run(self):
        while self.pc < self.length:
            w = int.from_bytes(self.store[4 * self.pc:4 * self.pc + 4], "little")
            kind = (self.set, self.pause, self.serial if w >> 29 & 1 else self.special, self.pin)[w >> 30]
            good = kind(w)
            if not isinstance(good, bool): good = yield from good
            if self.state == HALTED: return
            if not good: break
            yield
        self.state = FAULTED

    def set(self, w):
        if w >> 26: return False
        value, source, mask = w & 255, w >> 24 & 3, w >> 16 & 255
        if source: value = self.tx0 if source == 3 else value & 0xF0 | (self.tx0 if source == 1 else self.tx0 >> 4) & 15
        self.saw.add(("set", source))
        self.value = self.value & ~mask | value & mask
        self.oe = self.oe & ~mask | w >> 8 & mask
        return self.next()

    def pause(self, w):
        """LOOP and WAIT."""
        if w >> 29 & 1:
            body = w >> 24 & 31
            if not body or w & 0xFFFF00 or self.loop or self.pc + 1 + body > 255: return False
            if w & 255: self.loop = [self.pc + 1, self.pc + 1 + body, w & 255]
            self.pc += 1 if self.loop else 1 + body
            return True
        return False if w & 0x1FFF0000 else self.after(w & 0xFFFF)

    def after(self, clocks):
        if clocks: self.state = WAITING
        for _ in range(clocks): yield
        self.state = RUN
        return self.next()

    def until(self, test, limit):
        """Look now and in each of the next `limit` clocks. True as soon as the test holds."""
        for left in range(limit, -1, -1):
            hit = test()
            if hit or not left: break
            self.state = WAITING; yield
        self.state = RUN
        return hit

    def pin(self, w):
        number, level, how, to = w >> 27 & 7, w >> 26 & 1, w >> 24 & 3, w >> 16 & 255
        def test(): return self.seen >> number & 1 == level
        if how == 3:                                         # BRANCH_AT: one look after 2(d+1) clocks
            self.jump(self.pc); self.state = WAITING
            for _ in range(2 * (w & 255) + 1): yield
            self.state = RUN; self.saw.add(("branch", test()))
            return self.jump(w >> 8 & 255 if test() else to)
        if how != 1 and to: return False
        if (yield from self.until(test, w & 0xFFFF)): return self.next()
        if how == 1: return self.jump(to)
        if how == 0 or self.loop or self.pc > 253: return False
        self.pc += 2
        return True

    def special(self, w):
        kind = w >> 27 & 3
        if kind == 0:
            if w != 0x80000000 or self.loop or self.shift: return False
            self.state = HALTED; return True
        if kind == 1:
            if w >> 20 & 3 == 1: return self.jump(w >> 12 & 255)
            return self.move(w) if w >> 20 & 3 == 2 else self.wait_event(w)
        if kind == 2:                                        # MATCH. No byte was received, so bytes 0 to 2 are zero
            have, want = self.tx0 if w >> 25 & 3 == 3 else 0, self.tx1 if w >> 24 & 1 else w & 255
            return self.jump(w >> 16 & 255) if (have ^ want) & w >> 8 & 255 else self.next()
        assert not w >> 26 & 1, "the model has no serial unit"
        up, down = w >> 12 & 15, w >> 8 & 15
        self.flags = (self.flags ^ up & down | up & ~down) & ~(down & ~up)      # both: toggle
        if w >> 16 & 1: self.host = 0
        if w >> 19 & 1: self.held = []                       # forget
        elif w >> 18 & 1 and self.held:                      # resend
            self.saw.add("resend"); self.tx, self.held = self.held + self.tx, []
        return self.next()

    def wait_event(self, w):
        number, level = w >> 23 & 15 | w >> 17 & 16, w >> 22 & 1
        if number > 28: return False
        hit = yield from self.until(lambda: self.event(number) == level, w & 0xFFF)
        self.saw.add(("event", number, level, hit))
        return self.next() if hit else self.jump(w >> 12 & 255)

    def move(self, w):
        take, give = w >> 25 & 3, w >> 24 & 1
        if not take and not give:                            # flags. A flag that is set and cleared is set
            if w & 0xCFFE00: return False
            self.flags = self.flags & ~((w & 15) << 4) | w & 0xF0
            if w >> 8 & 1: self.parity = 0
            return self.next()
        source = w >> 8 & 3 if take else w >> 7 & 4 | w >> 22 & 3
        wait, last, peer = w >> (11 if take else 8) & 1, w >> 11 & 1, w >> 10 & 1
        if take and (take == 3 or give or source == 3 or w & 0xC004FF): return False
        if not take and source != 1 and w & 255: return False

        def possible():
            if take: return (self.tx, self.rx and not self.pop, True)[source]      # the host goes first
            return self.peer_room and not self.push if peer else len(self.rx) < self.depth
        tag = ("take", source) if take else ("give", source, peer)
        if not possible():
            self.saw.add((*tag, "waits" if wait else "jumps"))
            if take and source == 1 and self.rx: self.saw.add("a pop beats a take")
            if peer and give and self.peer_room: self.saw.add("a push beats a give")
            if not wait: return self.jump(w >> 12 & 255)
            if self.loop: self.saw.add("a wait keeps a loop")
            if self.shift: self.saw.add("a wait keeps a shift")
        while not possible(): yield                          # still the state "run"
        self.saw.add(tag)
        if take:
            byte = self.got
            if source < 2:
                byte, self.marked = item = (self.rx if source else self.tx).pop(0)
                if not source and self.cfg[1] & 32: self.held.append(item)
            if take == 1: self.tx0 = byte
            else: self.tx1 = byte
        else:
            byte = (self.got, w & 255, self.seen, self.tx0, self.now & 255, self.now >> 8 & 255, self.now >> 16, self.tx1)[source]
            if peer: self.out = byte, last
            else: self.rx.append((byte, last))
        self.parity ^= odd(byte)
        return self.next()

    # ---- the v1 serial words
    def serial(self, w):
        order, tx, rx = pins = w >> 28 & 1, w >> 25 & 7, w >> 22 & 7
        kind, s = "burst" if w >> 21 & 1 else ("step", "drive", "sample", "")[w >> 19 & 3], self.shift
        if tx == rx or not kind or s and (kind == "burst" or s["pins"] != pins or s["phases"] != (kind != "step")): return False
        if kind == "sample":
            if w & 7 or not s or not s["driven"]: return False
            self.state = WAITING if w >> 3 & 0xFFFF else RUN
            for _ in range(w >> 3 & 0xFFFF): yield
            self.state = RUN; self.hear()
            return self.next()
        mask, value, period = w >> 11 & 255, w >> 3 & 255, w >> 5 & 0xFFFF
        if kind == "step" and w & 0x1FFFFC: return False
        if kind == "drive" and (w & 4 or mask & (1 << tx | 1 << rx) or s and s["driven"]): return False
        if kind == "burst" and (period < 2 or w & 0x1C or w & 3 == 1): return False
        if not s:
            register = w >> 1 & 1
            if kind == "burst": register = w & 1 if w & 2 else self.turn; self.turn ^= 1; self.saw.add(("burst", w & 3))
            byte = self.tx1 if register else self.tx0
            bits = [byte >> k & 1 for k in (range(7, -1, -1) if order else range(8))]
            self.shift = s = dict(pins=pins, phases=kind == "drive", bits=bits, heard=[], driven=False)
        if kind != "burst": self.drive(w & 1, *((mask, value) if kind == "drive" else ()))
        if kind == "step": self.hear()
        if kind != "burst": return self.next()
        self.state = WAITING
        for k in range(8):
            self.drive(); self.hear()
            for _ in range(period - (k == 7)): yield
        self.state = RUN
        return self.next()

    def drive(self, open_drain=0, mask=0, value=0):
        (_, tx, rx), bit = self.shift["pins"], self.shift["bits"].pop(0)
        self.shift["driven"] = True
        self.value = self.value & ~(mask | 1 << tx) | value & mask | (bit and not open_drain) << tx
        self.oe = (self.oe | mask) & ~(1 << tx | 1 << rx) | (not (bit and open_drain)) << tx

    def hear(self):
        s = self.shift
        s["driven"] = False; s["heard"].append(self.seen >> s["pins"][2] & 1)
        if len(s["heard"]) == 8:
            bits = s["heard"][::-1] if s["pins"][0] else s["heard"]
            self.got, self.valid, self.shift = sum(b << k for k, b in enumerate(bits)), 1, None


class Model:
    """The chip. All decisions of a clock look at the state before it.

    The contract leaves these points open, so here the model follows the chip: a value acts in the
    fourth clock after it arrived. A word that waits for a byte shows the state "run". A named burst also turns the
    TX0 and TX1 of the others. A flag word that sets and clears one flag sets it. Command 14 does nothing
    to a channel that is not open. Both channels share the place for live loading. An empty receive
    queue reads zero. Bytes that a program takes stay counted if the configuration keeps sent frames.
    """
    def __init__(self, depth, saw=None):
        self.depth, self.saw = depth, set() if saw is None else saw
        self.sides = [Side(depth, self.saw), Side(depth, self.saw)]
        self.chosen = self.now = self.asleep = 0             # now is the clock counter
        self.levels, self.counted = [0, 0], []
        self.forget()

    def forget(self):
        """Load mode forgets everything about the live commands, except the chosen channel."""
        self.samples, self.turns = [0, 0, 0], {"n": 0, "c": 0, "p": 0}
        self.low, self.last, self.alt, self.place, self.settled = None, 0, 0, 0, 0
        for s in self.sides: s.open = 0

    @staticmethod
    def meaning(ui):
        """Kind and toggle of a live value."""
        if ui >> 5 in (1, 2): return "nc"[(ui >> 5) - 1], ui >> 4 & 1
        return ("p", ui >> 3 & 1) if ui >> 4 == 7 else (None, 0)

    def clock(self, ui, uio, rst=1):
        if not rst: self.__init__(self.depth, self.saw); self.asleep = 2; return
        if self.asleep: self.asleep -= 1; return              # the chip leaves reset at the second clock
        load, me = ui >> 7, self.sides[self.chosen]
        # A value counts once two samples in a row are equal. Two more clocks make it safe.
        kind, toggle = self.meaning(self.samples[2])
        if load or self.samples[1] != self.samples[2] or kind and toggle == self.turns[kind]: kind = None
        x, byte, mark, alt = self.samples[2] & 15, None, self.last, self.alt
        if kind: self.turns[kind] = toggle; self.counted.append(self.samples[2])
        if kind == "n":
            if self.low is None: self.low = x
            else: byte = self.low | x << 4; self.low, self.last, self.alt = None, 0, 0
        code = x if kind == "c" else None

        runs = [s.ready and not s.open and not load for s in self.sides]
        push = byte is not None and not alt and not me.open
        peer = [(push and s is me, run and s.waiting() < self.depth - 1, s.flags >> 7) for run, s in zip(runs, self.sides)]
        fits, any_rx, level = me.waiting() < self.depth - (not mark), bool(me.rx), self.levels[0]
        for n, s in enumerate(self.sides):
            if runs[n]: s.step(self.now, turn(level) if n else level, kind == "p" and s is me, *peer[1 - n])
            elif not s.fresh: s.stop()
        for n, s in enumerate(self.sides):
            if runs[n] and s.out: self.sides[1 - n].tx.append(s.out)
        if runs[self.chosen]: self.queues_and_flags(me, push and (byte, mark), fits, kind == "p" and any_rx, code)
        if byte is not None and alt and not me.open: me.tx1 = byte
        if byte is not None and me.open:
            self.settled = 0
            if alt: self.place = byte & 63
            else:
                me.write(self.place, byte)
                if self.place < 32: self.place = self.place + 1 & 31
        if code is not None: self.command(code, me)
        if load:
            self.forget()
            if ui & 0x7F == 0x6E: self.chosen = uio & 1
            elif ui & 64: me.write(ui & 63, uio)
        else: self.samples = [ui, *self.samples[:2]]
        self.levels = [self.levels[1], uio]
        self.now = self.now + 1 & 0xFFFFFF; self.settled += 1

    def queues_and_flags(self, me, push, fits, pop, code):
        if push:
            self.saw.add(("push", "last place" if fits and me.waiting() >= self.depth - 1 else "fits" if fits else "lost"))
            if fits: me.tx.append(push)
            else: me.lost = 1
        if pop: me.rx.pop(0)
        if code == 6: me.tx, me.held, me.lost = [], [], 0
        for name, up in (("host", 4), ("stall", 7), ("host3", 11)):
            if code in (up, up + 1): setattr(me, name, int(code == up))

    def command(self, code, me):
        self.saw.add(("command", code)); self.settled = 0
        if code == 1: self.last = 1
        if code == 2: self.alt = 1
        if code in (6, 9, 10, 13): self.low, self.last, self.alt = None, 0, 0
        if code in (9, 10): self.chosen = code - 9
        if code in (13, 14): me.open = int(code == 13)
        if code == 15:
            if all(s.open for s in self.sides): self.saw.add("both start")
            for s in self.sides: s.open = 0

    # ---- what the pins show
    def read(self, reg, load=False):
        """A register, or None where the contract says nothing."""
        a, b = self.sides; c = self.sides[self.chosen]
        if reg == 0:
            if load: return c.length
            if not c.open: return 0
            return c.stored(self.place) if self.place < 32 and self.settled > 1 else None      # the store needs a clock
        if reg >= 16: return c.rx[0][0] if c.rx else 0       # the contract does not name the zero
        if reg == 14: return self.chosen << 7 | b.ready << 6 | self.summary(b) << 3 | self.summary(a)
        if reg in (12, 13): return sum(c.event(8 * reg - 96 + k) << k for k in range(8))
        if reg == 10: return min(31, len(c.rx)) << 3 | (c.rx[0][1] if c.rx else 0) << 2
        if reg == 11: return min(31, c.waiting()) << 3 | c.host3 << 2 | c.stall << 1 | c.host
        if reg == 9: return c.error << 7 | c.ready << 6 | c.open << 5 | c.parity << 4 | c.flags >> 4
        return {1: c.tx0, 2: c.got, 3: c.valid, 4: c.tx1, 5: c.bank, 6: c.pc, 7: 0x24, 8: c.cfg[0], 15: c.lost << 7 | c.waiting()}[reg]

    def summary(self, c): return (c.state >= HALTED or c.open) << 2 | (c.waiting() <= self.depth // 2) << 1 | bool(c.rx)

    def shown(self, ui):
        """uo_out, the pins that the chip drives, and their levels."""
        c = self.sides[self.chosen]
        uo = self.read(ui & 31) if ui >> 5 == 3 else c.state << 6 | c.ready << 5 | c.pc & 31
        if self.asleep: return uo, 0, 0
        if ui >> 7: return (uo, 0, 0) if ui & 64 else (uo, 255, self.read(ui & 31, True) if ui & 32 else c.stored(ui & 31))
        a, b = self.sides
        return uo, a.oe | turn(b.oe), a.value & a.oe | turn(b.value) & turn(b.oe) & ~a.oe


class Twin(Board):
    """A chip and its model with a restless world on the pins. Every clock is compared."""
    def __init__(self, depth_bits=6, seed=0, saw=None, restless=.3):
        self.model, self.rng, self.seed, self.restless, self.world = None, random.Random(seed), seed, restless, 0
        super().__init__(depth_bits=depth_bits)
        self.model = Model(1 << depth_bits, saw)

    def tick(self, ui=None, uio=None, rst=1):
        if uio is None:
            if self.rng.random() < self.restless: self.world ^= self.rng.getrandbits(8) & self.rng.getrandbits(8)
            value, oe = self.pins
            uio = self.world & ~oe | value & oe              # a driven pin reads back its own level
        super().tick(ui, uio, rst)
        if not self.model: return self.uo
        self.model.clock(self.ui, uio, rst)
        uo, oe, value = want = self.model.shown(self.ui)
        if uo not in (None, self.uo) or oe != self.pins[1] or (value ^ self.pins[0]) & oe:
            raise AssertionError(f"seed {self.seed}, clock {self.t}, ui {self.ui:02x}: uo, enables, levels "
                                 f"{self.uo:02x} {self.pins[1]:02x} {self.pins[0]:02x}, the model says {want}")
        return self.uo

    def skip(self, clocks):
        """Many clocks at once, on a chip without a program."""
        assert not any(s.ready for s in self.model.sides)
        for _ in range(clocks): self.lib.chip_tick(self.p, 0, 0, 0, 1)
        self.t += clocks; self.model.now += clocks

    def hold(self, ui, n=None):
        """At least four clocks. Only a register may be read faster."""
        super().hold(ui, n or self.rng.choice((4, 4, 4, 5, 6, 9)))


class Loose(Twin):
    """A host with a clock of its own. Each pin of a new value arrives at its own moment inside one clock,
    and values follow each other after exactly four clocks, or later. Times are in clocks of the chip.
    Checks also that every value counts exactly once, in order, and acts within five clocks."""
    def __init__(self, *a, **kw):
        self.edge, self.begin, self.before = 0, 0., 0.       # the next clock edge, and two starts of host values
        self.load_mode()
        super().__init__(*a, **kw)

    def load_mode(self): self.old, self.meant, self.done, self.sent = 0, [], 0, {"n": 0, "c": 0, "p": 0}

    def one(self, ui=None, uio=None, rst=1):
        super().tick(ui, uio, rst); self.edge += 1
        if self.model and len(self.model.counted) > self.done:
            start, value = self.meant[self.done] if self.done < len(self.meant) else (0, None)
            assert self.model.counted[-1] == value and self.edge - 1 < start + 5, (self.seed, self.t, value)
            self.done += 1

    def tick(self, ui=None, uio=None, rst=1):
        """With a value for ui the host owns the clock, as load mode asks for."""
        loading = not rst or ui is not None and ui >> 7
        if self.model and loading and not self.ui >> 7: self.finish()
        self.one(ui, uio, rst)
        if ui is not None: self.old = ui
        if self.model and loading: self.load_mode(); self.old, self.model.counted = self.ui, []
        return self.uo

    def finish(self):
        for _ in range(3): self.one()
        assert self.done == len(self.meant), (self.seed, self.t, self.meant[self.done:])

    def hold(self, ui, n=None):
        rng = self.rng
        start = self.begin if self.begin > self.edge - 1 else self.edge - rng.random()
        gap = max(4, n or 0) + (rng.random() * rng.choice((1, 3, 30)) if rng.random() < .25 else 0)
        even, late = rng.random() < .5, rng.random()         # pins spread evenly, or only at both ends of the clock
        arrival = [start + (rng.random() if even else .999 * (rng.random() < late)) for _ in range(8)]
        kind, toggle = Model.meaning(ui)
        if kind and toggle != self.sent[kind]: self.sent[kind] = toggle; self.meant.append((start, ui))
        seen = None
        while self.edge < start + gap:
            now = self.edge
            self.one(sum(((ui if now >= at else self.old) >> k & 1) << k for k, at in enumerate(arrival)))
            if seen is None and now >= max(self.before + 5, *arrival): seen = self.uo
        self.begin, self.before, self.old = start + gap, start, ui
        if n == 1: self.uo = seen                            # a read, five clocks after the value before it


# ---- random programs and a random host
LIVELY = [name for name, number in EV.items() if number in EVENTS]
SOURCES = "rx value pins tx0 clock0 clock1 clock2 tx1".split()
CONFIGS = [dict(half=half, hold=hold, split=split, stuff=half & 1, stream=half & 1, idle=split)
           for half in (2, 3, 30) for hold in (0, 1) for split in (0, 1)]


class Writer:
    """A random program without a word that starts the serial unit. It is endless, but for a rare odd word."""
    def __init__(self, rng, size):
        self.rng, self.a, self.size = rng, Asm(), rng.randrange(3, size)
        for k in range(self.size):
            self.a.label(k); self.here = k
            rng.choices((self.word, self.loop, self.steps, self.phases, self.burst, self.leave), (16, 3, 2, 1, 2, 1))[0]()
            if len(self.a.words) > 200: break
        self.leave()

    def to(self):
        """A place to jump to: mostly a little further on, so that a program does not get stuck in a few words."""
        return (self.here + self.rng.randrange(1, 4) if self.rng.random() < .85 else self.rng.randrange(self.size)) % self.size

    def build(self):
        for k in range(self.size): self.a.labels.setdefault(k, 0)       # blocks that found no room
        words, rng = self.a.build(), self.rng
        for _ in range(rng.choice((0, 0, 0, 1, 2))):         # one wrong bit in one word: a fault, or another word
            i, bit = rng.randrange(len(words)), rng.randrange(32)
            if (words[i] ^ 1 << bit) & 0xFC000000 != 0x9C000000: words[i] ^= 1 << bit
        return words

    def word(self):
        rng, a, to = self.rng, self.a, self.to()
        wait_or = rng.choice((None, to, to))
        bits, more = rng.getrandbits(8), rng.getrandbits(8)
        kind = rng.choices(range(12), (6, 1, 9, 4, 5, 11, 2, 1, 3, 1, 2, 1))[0]
        if kind == 0: a.take(bits & 1, wait_or, received=bits >> 1 & 1)
        if kind == 1: a.copy(bits & 1)
        if kind == 2:
            source = rng.choice(SOURCES)
            a.give(wait_or, source, more if source == "value" else 0, last=bits & 3 == 0, peer=bits >> 2 & 1)
        if kind == 3: a.words.append(0x88200000 | (bits & 7 == 7) << 8 | more & rng.getrandbits(8))
        if kind == 4:
            a.frame(*rng.sample("commit drop tx_commit tx_rewind tx_rewind ack host_clear".split(), rng.randrange(3)),
                    raise_=[f for f in range(4) if bits >> f & 1], lower=[f for f in range(4) if more >> f & 1])
        if kind == 5: a.event(rng.choice(LIVELY if more & 7 else list(EV)), bits & 1, rng.choice((0, 0, 1, 2, 9, 40, 300)), to)
        if kind == 6: a.match(3, rng.choice((None, more)), to, bits=rng.choice((255, 1 << (bits & 7), bits)))
        if kind == 7: a.set(bits, more, rng.getrandbits(8))
        if kind == 8: a.set_tx0(bits, more, rng.choice(("low", "high", "all"))); a.words[-1] |= rng.getrandbits(8)
        if kind == 9: a.wait(rng.choice((0, 1, 2, 30)))
        if kind == 10: a.wait_pin(bits & 7, bits >> 3 & 1, rng.choice((0, 1, 5, 20)), to)
        if kind == 11: a.branch_at(bits & 7, bits >> 3 & 1, rng.choice((2, 4, 6, 40)), to, self.to())

    def loop(self):
        end = f"end{len(self.a.words)}"
        self.a.loop(self.rng.choice((0, 1, 2, 5, 90)), end)
        for _ in range(self.rng.randrange(1, 5)): self.word()
        self.a.label(end)

    def leave(self): self.a.goto(self.to())

    def pins(self):
        tx, rx = self.rng.sample(range(8), 2)
        return f"tx={tx} rx={rx} order={self.rng.choice(('lsb', 'msb'))}"

    def steps(self):
        """A byte by hand, or a part of one and a jump. Other words may stand between the bits."""
        rng, pins, left = self.rng, self.pins(), self.rng.choice((8, 8, 8, 3))
        for _ in range(left):
            self.a.v1(f"SHIFT_STEP {pins} drive={rng.choice(('push_pull', 'open_drain'))} payload={rng.choice(('TX0', 'TX1'))}")
            if rng.random() < .3: self.word()
        if left < 8: self.leave()

    def phases(self):
        rng, pins = self.rng, self.pins()
        free = 255 & ~sum(1 << int(pins[k]) for k in (3, 8))
        for _ in range(8):
            self.a.v1(f"DRIVE {pins} payload={rng.choice(('TX0', 'TX1'))} mask={rng.getrandbits(8) & free} value={rng.getrandbits(8) & free}")
            if rng.random() < .2: self.word()
            self.a.v1(f"SAMPLE {pins} delay={rng.choice((0, 1, 4))}")

    def burst(self):
        self.a.v1(f"SHIFT_BURST {self.pins()} period={self.rng.choice((2, 3, 9))}")
        self.a.words[-1] |= self.rng.choice((0, 2, 3))


class Script:
    """A host that does anything it may do, in any order: queues, marks, flags, commands, live loads, load mode, reset."""
    def __init__(self, board, rng, wild=True, sizes=(8, 16, 16, 60)):
        self.b, self.rng, self.wild, self.sizes = board, rng, wild, sizes
        self.both(*board.ports)

    def run(self, clocks):
        acts = dict(idle=20, push=25, fill=3, drain=20, command=25, noise=3 * self.wild, reload=4, restart=4, both=1, reset=.4)
        end = self.b.t + clocks
        while self.b.t < end:
            self.b.restless = self.rng.choice((0, .01, .3, .3, 1))
            act = self.rng.choices(list(acts), list(acts.values()))[0]
            port, other = self.rng.sample(self.b.ports, 2)
            side = self.b.model.sides[port.n]
            if self.rng.random() < .3 and (side.state >= HALTED or not side.ready): act = "reload"
            getattr(self, act)(port, other)

    def is_open(self, port): return self.b.model.sides[port.n].open      # the host would know this too

    def fresh(self):
        """A program, its configuration, TX1 and TX0."""
        rng = self.rng
        return Writer(rng, rng.choice(self.sizes)).build(), config(**rng.choice(CONFIGS), rx_off=1), rng.getrandbits(8), rng.getrandbits(8)

    def idle(self, port, other):
        port.look(self.rng.randrange(32))
        for _ in range(self.rng.choice((1, 10, 60))): self.b.tick()

    def push(self, port, other):
        """To an open channel these are random lengths for its program. Mark 2 would let them hit the configuration."""
        rng, alt = self.rng, 0 if self.is_open(port) else .1
        for _ in range(rng.randrange(1, 5)): port.push(rng.getrandbits(8), last=rng.random() < .3, alt=rng.random() < alt)

    def fill(self, port, other):
        for _ in range(self.b.model.depth + 2): port.push(self.rng.getrandbits(8))
        port.look(15); port.push(1, last=True); port.push(2, last=True); port.look(15)

    def drain(self, port, other):
        for _ in range(self.rng.choice((1, 3, self.b.model.depth))): port.pop()

    def command(self, port, other):
        """Every command but 13, sometimes with half a byte after it."""
        code = self.rng.choice((0, 1, 2, 3, 4, 4, 5, 6, 7, 8, 9, 10, 11, 11, 12, 14, 15))
        if code == 2 and self.is_open(port): return
        port.command(code)
        if code in (9, 10): self.b.chosen = code - 9
        if self.rng.random() < .2:
            self.b.toggle["n"] ^= 1; self.b.hold(0x20 | self.b.toggle["n"] << 4 | self.rng.getrandbits(4))

    def noise(self, port, other):
        """Values that no host should send, some for one clock only."""
        b, rng = self.b, self.rng
        if any(map(self.is_open, b.ports)): return
        for _ in range(12): b.hold(rng.getrandbits(7), rng.randrange(1, 6))
        b.hold(0, 6)
        b.toggle, b.chosen = dict(b.model.turns), b.model.chosen
        for p in filter(self.is_open, b.ports): self.reload(p, b.port(1 - p.n))

    def spoil(self, port):
        """Writes that the loader refuses: a bank, a length, a word behind a hole. Then others that are ignored."""
        rng = self.rng
        bank, place, byte = rng.choice(((0, 0x25, rng.randrange(32, 256)), (0, 0x20, 0), (0, 0x20, 255), (31, 28, 1)))
        for where, what in ((0x25, bank), (place, byte), (rng.randrange(33), rng.getrandbits(8)), (0x20, 1)): port.point(where); port.push(what)
        port.look(9)

    def reload(self, port, other):
        """A live load, sometimes with errors before it, and with work on the other channel in between."""
        rng, (words, cfg, tx1, tx0) = self.rng, self.fresh()
        data = b"".join(w.to_bytes(4, "little") for w in words)
        port.command(13)
        if rng.random() < .1: return port.command(14)        # the old program again
        if rng.random() < .4: self.spoil(port)
        for i, byte in enumerate(data):
            if i % 32 == 0: port.point(0x25); port.push(i // 32); port.point(0)
            port.push(byte)
            if i % 32 == 31 and rng.random() < .5: port.push(data[i - 31])      # the place is at the start of the bank again
            if rng.random() < .01 and not self.is_open(other):   # the place is one for both channels
                getattr(self, rng.choice(("idle", "push", "drain")))(other, port)
        for k in rng.sample(range(len(data)), 4):
            port.point(0x25); port.push(k // 32); port.point(k % 32)
            assert port.look(0) == data[k], (self.b.seed, k)
        for place, some in ((0x28, cfg), (0x21, [tx0]), (0x24, [tx1]), (0x20, [len(words)])):
            port.point(place)
            for byte in some: port.push(byte)
        assert port.look(9) >> 5 == 0b011, self.b.seed
        if rng.random() < .8: port.command(rng.choice((14, 15)))

    def restart(self, port, other):
        """The programs that are already there, in one clock or one after the other."""
        port.command(13); other.command(13)
        for p in (port, other): p.look(self.rng.randrange(1, 32))
        if self.rng.getrandbits(1): port.command(15)
        else: port.command(14); self.idle(other, port); other.command(14)

    def both(self, port, other):
        """Load mode, with random accesses first. Only the configuration is spared from them."""
        b, rng = self.b, self.rng
        junk = [x for x in (rng.getrandbits(7) for _ in range(rng.choice((0, 60)))) if x != 0x68]
        b.choose_loading(port.n)
        for x in junk: b.tick(0x80 | x, rng.getrandbits(8))
        for p in b.ports if junk or not b.model.sides[0].count else rng.sample(b.ports, rng.randrange(3)): b.load(p.n, *self.fresh())
        b.start(rng.getrandbits(1))

    def reset(self, port, other):
        """Then a chip without programs, for a while."""
        b = self.b
        for _ in range(self.rng.randrange(1, 4)): b.tick(self.rng.getrandbits(7), rst=0)
        b.chosen, b.toggle = 0, {"n": 0, "c": 0, "p": 0}
        b.hold(0)
        for p in (port, other): self.push(p, p); self.command(p, p); self.idle(p, p); self.drain(p, p)
        if self.rng.getrandbits(1): self.reload(port, other)
        else: self.both(port, other)


# What the random runs have to meet. Without this list a run that never fills a queue would pass as well.
MOVES = [("take", 0), ("take", 1)] + [("give", source, peer) for source in range(8) for peer in (0, 1)]
MET = {(*move, how) for move in MOVES for how in ("jumps", "waits")} | set(MOVES) | {("take", 2)}
MET |= {("event", number, level, hit) for number in EVENTS for level in (0, 1) for hit in (True, False)}
MET |= {("set", part) for part in range(4)} | {("burst", name) for name in (0, 2, 3)} | {("branch", hit) for hit in (True, False)}
MET |= {("push", end) for end in ("fits", "last place", "lost")} | {("refused", place) for place in (0x1F, 0x20, 0x25)}
MET |= {("command", code) for code in range(16)}
MET |= {"a pop beats a take", "a push beats a give", "a wait keeps a loop", "a wait keeps a shift", "a jump clears a loop",
        "a jump clears a shift", "blocked by an error", "error forgotten", "both start", "resend"}


# One good word of each kind and form, put together from the tables of the contract. A jump goes to word 4.
SERIAL = 0xA0000000 | 1 << 25 | 2 << 22                       # pin 1 sends, pin 2 hears
SAMPLES = [SERIAL | 2 << 19 | n << 3 for n in (0, 2)]
GOOD = [part << 24 | 0x00F0F035 for part in range(4)] + [0x40000003, 0x61000002, 0x80000000, 0x88104000]      # SET, WAIT, LOOP, HALT, jump
GOOD += [0xDC000003, 0xDE000003, 0xDD040003, 0xDF040301]                                             # WAIT_PIN and BRANCH_AT
GOOD += [0x88000000 | 8 << 23 | 4 << 12 | 3, 0x88700000 | 7 << 23 | 4 << 12 | 3]                     # WAIT_EVENT 8 and 23
GOOD += [0x9604FF05, 0x9704FF05, 0x98011200, SERIAL, SERIAL | 3, *SAMPLES, SERIAL | 1 << 19 | 0xF0 << 11 | 0x50 << 3]
GOOD += [SERIAL | 1 << 21 | 3 << 5 | name for name in (0, 2, 3)] + [0x88200000 | 1 << 8 | 0x93]
GOOD += [0x88204000 | reg << 25 | source << 8 | wait << 11 for reg in (1, 2) for source in range(3) for wait in (0, 1)]
GOOD += [0x89204000 | (s & 3) << 22 | s >> 2 << 9 | peer << 10 | wait << 8 | last << 11 | 0x3C * (s == 1)
         for s in range(8) for peer, wait, last in ((0, 0, 1), (1, 1, 0))]


def random_runs(kind, seeds, depth_bits, clocks=4000, late=0, wild=False):
    saw = set()
    for seed in seeds:
        board = kind(depth_bits, seed, saw)
        if late: board.skip(board.rng.randrange(late))
        Script(board, random.Random(seed), wild).run(clocks)
        board.close()
    return saw


@needs_tools
class RandomMoves(unittest.TestCase):
    """Random programs on both channels, random pins and a random host, clock by clock against the model."""
    def test_queues_of_8(self): self.assertEqual(MET - random_runs(Twin, range(400), 3, wild=True), set())

    def test_queues_of_16(self): random_runs(Twin, range(1000, 1200), 4, wild=True)

    def test_queues_of_64(self):
        saw = random_runs(Twin, range(2000, 2100), 6, 10000, wild=True)
        self.assertLessEqual({("push", "last place"), ("push", "lost"), "a pop beats a take", "a push beats a give"}, saw)

    def test_every_word_with_wrong_bits(self):
        """Good words of every kind with each bit changed in turn, and with two or three bits changed at random.
        Each one faults or does what the model reads in it."""
        rng, board, trials = random.Random(7), Twin(3, 7), [(w, 0) for w in GOOD]
        trials += [(w, 1 << k) for w in GOOD for k in range(32)]
        trials += [(rng.choice(GOOD), 1 << rng.randrange(32) | 1 << rng.randrange(32) | 1 << rng.randrange(32)) for _ in range(3000)]
        trials = [(w, change) for w, change in trials if (w ^ change) >> 26 != 0x27]      # the serial unit stays silent
        give, drive, mark, other = 0x8960015A, 0xA2880000, 0x00F0F0A0, 0x00F0F050
        for port in board.ports: board.load(port.n, [give, drive, 0x80000000, mark, other, 0x80000000], PLAIN)
        ends = set()
        for k in range(0, len(trials) - 1, 2):
            for port, (word, change) in zip(board.ports, trials[k:]):
                board.choose_loading(port.n); board.write(5, 0)
                before = drive if word in SAMPLES else 0x40000000
                for i, byte in enumerate(before.to_bytes(4, "little") + (word ^ change).to_bytes(4, "little")): board.tick(0xC4 + i, byte)
                board.write(1, rng.getrandbits(8)); board.write(4, rng.getrandbits(8)); board.write(0, 6)
            board.start(rng.getrandbits(1))
            for _ in range(30): board.tick()
            for port in board.ports: ends.add(state(port)); port.look(6); port.look(10); port.look(1); port.look(4)
        self.assertEqual(ends, {RUN, WAITING, HALTED, FAULTED}); board.close()

    def test_a_later_clock_counter(self): random_runs(Twin, range(3000, 3050), 3, late=1 << 18)

    def test_the_clock_counter_starts_again(self):
        """Its 24 bits are full after 0.28 s. Both channels read it across that point."""
        a = Asm(); a.label("top"); a.event("rx_empty", 1, 4095, "top")      # then no give has to wait
        for k in range(3): a.give(None, f"clock{k}", last=k == 2)
        a.goto("top")
        board = Twin(); board.skip((1 << 24) - 3000); times = [], []
        for port in board.ports: self.assertTrue(port.reload(a.build(), PLAIN, start=False))
        board.port(0).command(15)
        while board.model.now > 1 << 23 or board.model.now < 2000:
            for port, got in zip(board.ports, times):
                (low, _), (mid, _), (high, last) = (port.pop() for _ in range(3))
                mid = mid - (low == 255) & 255               # read one clock later
                high = high - (mid == 255 and low >= 254) & 255
                self.assertEqual(last, 1); got.append(low | mid << 8 | high << 16)
        for got in times:
            steps = [b - a & 0xFFFFFF for a, b in zip(got, got[1:])]
            self.assertGreater(got[0], 0xFFF000); self.assertLess(got[-1], 0x1000); self.assertLess(max(steps), 200)
        board.close()


def echo():
    """Every byte of the transmit queue comes back with its mark."""
    a = Asm(); a.label("next"); a.take(0); a.event("took_last", 0, 0, "end"); a.give(None, "tx0"); a.goto("next")
    a.label("end"); a.give(None, "tx0", last=True); a.goto("next")
    return a.build()


@needs_tools
class Unsynchronised(unittest.TestCase):
    """A host with its own clock, four clocks or more for each value, and pins that change one after the other."""
    def test_queues_of_8(self): self.assertLessEqual({("command", code) for code in range(16)}, random_runs(Loose, range(5000, 5250), 3))

    def test_queues_of_64(self): random_runs(Loose, range(6000, 6080), 6, 10000)

    def test_every_host_test_again(self):
        names = [name for name in dir(Host) if name.startswith("test_")]
        for seed in range(12):
            with mock.patch.dict(globals(), Board=lambda: Loose(6, seed, restless=0)):
                for name in names:
                    with self.subTest(name, seed=seed): getattr(Host(name), name)()

    def test_loads_and_bytes_arrive_whole(self):
        """What the author of a host sees: every load is taken, and every byte comes back once, in order, with its
        mark, while the other channel is loaded again."""
        for seed in range(16):
            rng, board = random.Random(seed), Loose(6, seed)
            for port in board.ports: self.assertTrue(port.reload(echo(), PLAIN, tx1=0x70 | port.n))
            for _ in range(6):
                busy, port = rng.sample(board.ports, 2)
                sent = [(rng.getrandbits(8), int(rng.random() < .3)) for _ in range(rng.randrange(1, 63))]
                for byte, last in sent[:20]: busy.push(byte, last=last)
                self.assertTrue(port.reload(echo(), PLAIN, tx1=0x70 | port.n), seed)
                for byte, last in sent[20:]: busy.push(byte, last=last)
                board.hold(0, 9)
                self.assertEqual([busy.pop() for _ in sent], sent, seed)
                self.assertEqual((busy.rx_count(), busy.tx_count(), busy.look(4)), (0, 0, 0x70 | busy.n))
            board.finish(); board.close()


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
        """A frame comes in stream mode, and one give waits for its turn from every clock around the first two
        stored bytes on. It lands before the first byte or after the last one, and nothing is lost."""
        def check(n):
            raw = ethernet.wire(b"abc"); seen = set()
            for start in range(60, 160):
                line = ethernet.Line(); a = Asm(); a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(start)
                a.give(None, "value", 0xEE, last=True); a.halt()
                port = self.one(n, a, ethernet.CFG + b"\0", line); line.send(port.t * ethernet.NS + 500, raw)
                for _ in range(900): port.tick()
                got = bytes(port.pop()[0] for _ in range(port.rx_count())); port.close()
                self.assertIn(got, (b"\xee" + raw[8:], raw[8:] + b"\xee"), start); seen.add(got[0])
            self.assertEqual(len(seen), 2)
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
            if code == "push": port.push(rng.getrandbits(8)); s["tx"] = min(63, s["tx"] + 1)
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
        """Selectors 10 and 11 stop at 31. Selector 15 is exact. The last place waits for an end mark, and a lost byte shows."""
        for n in (0, 1):
            a = Asm(); a.loop(40, "e"); a.give("e", "value", 5); a.label("e"); a.words += self.IDLE[:9]
            board = Board(); port = board.port(n); port.load(a.build(), PLAIN)
            for _ in range(60): board.tick()
            for k in range(40, 0, -1): self.assertEqual((port.look(10), port.pop()), (min(31, k) << 3, (5, 0)))
            self.assertEqual(port.look(10), 0)
            for k in range(70):
                self.assertEqual((port.look(11) >> 3, port.tx_count(), port.tx_lost()), (min(31, k), min(63, k), int(k > 63))); port.push(k)
            for count in (64, 64): port.push(1, last=True); self.assertEqual(port.look(15), 0x80 | count)
            port.command(6); self.assertEqual(port.look(15), 0); board.close()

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

    def test_an_acknowledge_inside_a_frame(self):
        """A program may be late with ACK. Low bits inside the frame that has begun are not a disturbed gap."""
        def check(n):
            bits = can.stuffed(can.frame_bits(0x155, False, False, 3, b"\x00\xa5\x3c")) + [1] * 12
            for wait in range(0, 60 * 20, 97):
                at = []; script = lambda t: bits[min((t - at[0]) // 60, len(bits) - 1)] if at and t >= at[0] else 1
                a = Asm(); a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(wait + 2); a.frame("ack")
                a.label("e"); a.event("rx_done", 1, 4095, "e"); a.frame("commit"); a.halt()
                port = self.chip(n, CanLine(lambda t: script(t)), a)
                for _ in range(24 * self.HALF): port.tick()
                at.append(port.t + 3)
                for _ in range(60 * len(bits)): port.tick()
                self.assertEqual((port.event("rx_done"), port.event("rx_err"), port.event("crc_a")), (1, 0, 1), wait); port.close()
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

    def test_no_byte_of_the_program_lands_inside_a_frame(self):
        """The program gives all the time. From the first stored byte of a frame to its last one no give works,
        and the reader finds the frame in one piece. Pin 4 marks every give that worked."""
        def check(n):
            for data in (b"", b"12345678"):
                a = Asm(); a.set(0x11, 1, 0x11); a.frame("drop", "ack"); a.label("w"); a.event("in_frame", 1, 4095, "w")
                a.label("g"); a.give("no", "value", 0xEE); a.set(0x10, 0x10, 0x10); a.wait(20); a.set(0x10, 0, 0x10)
                a.label("no"); a.event("rx_done", 1, 0, "g"); a.frame("commit", "ack"); a.give(None, "value", 0xEE, last=True); a.halt()
                frame = 0x2A5, False, False, len(data), data
                wire, begin = [1] * 12 + can.stuffed(can.frame_bits(*frame)) + [1] * 12, [1 << 40]
                line = CanLine(lambda t: wire[(t - begin[0]) // 60] if 0 <= t - begin[0] < 60 * len(wire) else 1)
                port = self.chip(n, line, a); begin[0] = port.t
                for _ in range(60 * len(wire)): port.tick()
                marks = [x[2] for x in line.log]; worked = sum(b > a for a, b in zip(marks, marks[1:]))
                self.assertIn(worked, range(20, 36))         # eleven bits come before the first stored byte
                raw = can.pack(*can.as_sent(frame))
                want = [(0xEE, 0)] * worked + [(b, int(i == len(raw) - 1)) for i, b in enumerate(raw)] + [(0xEE, 1)]
                self.assertEqual([port.pop() for _ in want], want); self.assertEqual(port.rx_count(), 0); port.close()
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
            back = [(f[0] + 0x40, *f[1:]) for f in out]          # two nodes must not send the same identifier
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
