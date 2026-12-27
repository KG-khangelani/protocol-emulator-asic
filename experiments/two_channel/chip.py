"""Compiled two-channel chip, the assembler with the new words, and the host side.

`Board` is one chip. `Board.port(n)` is one channel as a host and a line see it,
with the same calls as the single-channel `Chip` of the frame unit. Channel B's
pins are turned by four, so every line model works on both channels.
"""
import ctypes
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from experiments.frame_unit import chip as first
from experiments.two_channel import rtl
from tools.assembler import encode, operands

ROOT, TOP = rtl.ROOT, first.TOP
EV = dict(first.EV)
EV.update({n: 16 + i for i, n in enumerate(
    "quiet sending tx_any took_last rx_half peer_flag peer_room host3 f4 f5 f6 f7 parity".split())})


def build(channels=2, depth_bits=6, out="build/two_channel", shim="experiments/frame_unit/shim.cpp", flags=()):
    """Compile once per source content. Concurrent callers never share a directory."""
    extra = [ROOT / "experiments/frame_unit/sram.v", ROOT / shim]
    sources = rtl.sources(channels, depth_bits)
    text = "".join(sources.values()) + "".join(f.read_text() for f in extra) + "".join(flags)
    done = ROOT / out / hashlib.sha256(text.encode()).hexdigest()[:16]
    if not done.exists():
        (ROOT / out).mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=ROOT / out))
        (work / "src").mkdir()
        for n, t in sources.items(): (work / "src" / n).write_text(t)
        files = [work / "src" / n for n in sorted(sources)] + extra
        subprocess.run(["verilator", "--cc", "--build", "-j", "4", "-O3", "--lib-create", "chip",
                        "-Wno-fatal", "-Wno-lint", "--top-module", TOP, *flags, "-CFLAGS", "-fPIC -O2",
                        "--Mdir", str(work / "obj"), *map(str, files)], check=True, capture_output=True)
        try: work.rename(done)
        except OSError: shutil.rmtree(work)        # another caller finished first
    return done / "obj/libchip.so"


class Asm(first.Asm):
    """The frame family plus queue moves, more events, the timed branch and v1 shifts.

    From the 0x23 assembler: set(mask, value, enables), wait(n) for n + 1 clocks, halt, goto(label),
    loop(count, end) over the words up to the label `end`, wait_pin(pin, level, limit, label),
    match(byte 0 to 2, or 3 for TX0, value or None for TX1, label if different, bits) and
    frame(...): send with head, payload and crc, and "ack", "host_clear", "commit" (keep), "drop",
    "tx_commit" (forget), "tx_rewind" (resend), raise_, lower and flip for f0 to f3.
    Event names in the order of their numbers: 0 rx_done in_frame crc_a crc_b, 4 rx_err tx_busy
    tx_ready tx_level, 8 rx_empty host under host2 (the stall flag), 12 f0 to f3, 16 quiet sending
    tx_any took_last, 20 rx_half peer_flag peer_room host3, 24 f4 to f7, 28 parity."""
    def wait_pin(self, pin, level, timeout, to):
        assert 0 <= pin < 8 and 0 <= timeout < 65536
        super().wait_pin(pin, level, timeout, to)

    def event(self, name, level, timeout, to):
        i = EV[name]
        assert 0 <= timeout < 4096
        high = 0x300000 if i & 16 else 0
        self.words.append((0x88000000 | high | (i & 15) << 23 | level << 22 | timeout, 12, to))

    def take(self, reg, empty=None, received=False):
        """Next queued byte into TX0 (0) or TX1 (1). Jump to `empty` if there is none, or
        wait for one if no label is given. A wait keeps the loop and an open shift.
        received: from the receive queue, in place of the host."""
        w = 0x88200000 | 1 << 25 + reg | received << 8
        self.words.append(w | 1 << 11 if empty is None else (w, 12, empty))

    def copy(self, reg):
        """The last byte shifted in, into TX0 or TX1. MATCH index 3 can then test it."""
        self.words.append(0x88200200 | 1 << 25 + reg)

    def give(self, full=None, source="rx", value=0, last=False, peer=False):
        """A byte for the host's receive queue, or for the other channel's transmit queue.
        Jump to `full` if it does not go, or wait if no label is given. clock0 to clock2 are
        the bytes of a free 24-bit clock counter, low byte first."""
        s = "rx value pins tx0 clock0 clock1 clock2 tx1".split().index(source)
        assert source == "value" or not value
        w = 0x89200000 | (s & 3) << 22 | s >> 2 << 9 | last << 11 | peer << 10 | value
        self.words.append(w | 1 << 8 if full is None else (w, 12, full))

    def set_tx0(self, mask, oe, part="all"):
        """SET with pin values from TX0: `low` or `high` half to pins 3 to 0, or `all` eight.
        With a half, pins 7 to 4 go low where the mask has them."""
        self.words.append(dict(low=1, high=2, all=3)[part] << 24 | mask << 16 | oe << 8)

    def burst(self, tx, rx, reg, period, order="lsb"):
        """SHIFT_BURST that sends TX0 (0) or TX1 (1), whatever the last one sent."""
        self.v1(f"SHIFT_BURST tx={tx} rx={rx} order={order} period={period}")
        self.words[-1] |= 2 | reg

    def mark(self, raise_=(), lower=(), parity=False):
        """Set or clear f4 to f7. The other channel can wait for f7. parity=True clears the parity."""
        self.words.append(0x88200000 | parity << 8 | sum(1 << f for f in raise_) | sum(1 << f - 4 for f in lower))

    def branch_at(self, pin, level, clocks, hit, miss):
        """Look at one pin after exactly `clocks` clocks, then jump either way."""
        assert clocks % 2 == 0 and 2 <= clocks <= 512
        self.words.append(("branch", 0xC3000000 | pin << 27 | level << 26 | clocks // 2 - 1, hit, miss))

    def v1(self, text):
        """One v1 instruction in the source form of docs/isa.md, without labels:
        a.v1("SHIFT_BURST tx=0 rx=1 order=lsb period=16")."""
        op, _, rest = text.partition(" ")
        self.words.append(int(encode(op, operands(rest, 0), {}, 0, 255, 0)["word"], 16))

    def build(self):
        words = self.words
        for pc, w in enumerate(words):
            if isinstance(w, tuple) and w[0] == "loop":
                assert 0 <= w[1] <= 255 and 1 <= self.labels[w[2]] - pc - 1 <= 31, f"loop to {w[2]} does not fit"
        self.words = [w[1] | self.labels[w[3]] << 16 | self.labels[w[2]] << 8
                      if isinstance(w, tuple) and w[0] == "branch" else w for w in words]
        try: return super().build()
        finally: self.words = words


def config(half, *, can=0, rx_off=0, **kw):
    return first.config(half, **kw) + bytes([can | rx_off << 1])


def turn(x): return (x >> 4 | x << 4) & 255


class Board:
    """The only access is through the public pins."""
    record = None      # a list here collects every clock of every chip, for replay

    def __init__(self, line_a=None, line_b=None, channels=2, depth_bits=6):
        self.lib = ctypes.CDLL(str(build(channels, depth_bits)))
        self.lib.chip_new.restype = ctypes.c_void_p
        self.lib.chip_tick.argtypes = [ctypes.c_void_p] + [ctypes.c_uint] * 4
        self.lib.chip_free.argtypes = [ctypes.c_void_p]
        self.p = self.lib.chip_new()
        self.lines = [line_a, line_b]
        self.t, self.ui, self.uo, self.pins = 0, 0, 0, (0, 0)
        self.toggle = {"n": 0, "c": 0, "p": 0}
        self.chosen, self.background = 0, None
        self.ports = [Port(self, 0), Port(self, 1)]
        for released in (0, 0, 1, 1): self.tick(0, 0, released)      # the chip stays in reset for two more clocks

    def port(self, n): return self.ports[n]

    def close(self):
        if self.p: self.lib.chip_free(self.p)
        self.p = None

    def drive(self, n):
        return self.pins if n == 0 else tuple(map(turn, self.pins))

    def tick(self, ui=None, uio=None, rst=1):
        if ui is not None: self.ui = ui
        half = uio
        if uio is None:
            half = uio = 0
            for n, line in enumerate(self.lines):
                if line is None: continue
                early = getattr(line, "half", None)   # level at the falling edge
                h = early(self.t) if early else None
                v = line(self.t, self.drive(n))
                if h is None: h = v
                half |= turn(h) if n else h
                uio |= turn(v) if n else v
            # A pin that the chip drives reads back its own level.
            out, oe = self.pins
            half, uio = half & ~oe | out & oe, uio & ~oe | out & oe
        r = self.lib.chip_tick(self.p, self.ui, half, uio, rst)
        if Board.record is not None:
            Board.record.append(self.ui << 40 | half << 32 | uio << 24 | r | rst << 48)
        self.t += 1
        self.uo, self.pins = r & 255, ((r >> 8) & 255, (r >> 16) & 255)
        return self.uo

    # ---- loading. Both channels stop in load mode and start together.
    def write(self, reg, byte): self.tick(0xE0 | reg, byte)      # the chip lets go of the pins

    def read(self, reg):
        self.tick(0xA0 | reg, 0)
        return self.pins[0]

    def choose_loading(self, n):
        self.write(14, n); self.chosen = n
        assert self.read(14) >> 7 == n

    def load(self, n, words, cfg, tx1=0, tx0=0):
        if len(cfg) == 18: cfg = bytes(cfg) + b"\0"
        data = b"".join(w.to_bytes(4, "little") for w in words)
        assert self.read(7) == 0x24
        self.choose_loading(n)
        for i, b in enumerate(data):
            if i % 32 == 0: self.write(5, i // 32)
            self.tick(0xC0 | i % 32, b)
        for i, b in enumerate(data):
            if i % 32 == 0: self.write(5, i // 32)
            self.tick(0x80 | i % 32, 0); self.tick(0x80 | i % 32, 0)
            assert self.pins[0] == b, i
        for b in cfg: self.write(8, b)
        for b in cfg:                       # rotate once to read it back
            assert self.read(8) == b
            self.write(8, b)
        self.write(1, tx0)
        self.write(4, tx1)
        self.write(0, len(words))

    def start(self, show=0, run=True):
        """`show` picks the channel that the host talks to first."""
        self.choose_loading(show)
        # Still stopped. The pins are inputs now, so the first samples are the outside levels.
        self.tick(0xE7, 0)
        for _ in range(3): self.tick(0xE7)
        self.toggle = {"n": 0, "c": 0, "p": 0}       # the chip forgets its toggles in load mode
        if run: self.tick(0x60 | 12)

    # ---- running; each host pin change is held for `gap` clocks
    gap = 5

    def hold(self, ui, n=None):
        self.ui = ui
        for _ in range(n or self.gap): self.tick()

    def command(self, code):
        self.toggle["c"] ^= 1
        self.hold(0x40 | self.toggle["c"] << 4 | code)

    def choose(self, n):
        if self.chosen != n:
            self.chosen = n; self.command(9 + n)

    def look(self, reg):
        self.hold(0x60 | reg | (self.toggle["p"] << 3 if reg & 16 else 0), 1)
        return self.uo


class Port:
    """One channel. Same calls as the single-channel Chip."""
    def __init__(self, board, n): self.board, self.n, self.extra = board, n, 0

    t = property(lambda self: self.board.t)
    ui = property(lambda self: self.board.ui, lambda self, v: setattr(self.board, "ui", v))
    uo = property(lambda self: self.board.uo)
    toggle = property(lambda self: self.board.toggle)
    drive = property(lambda self: self.board.drive(self.n))

    def close(self): self.board.close()

    def tick(self, ui=None, uio=None, rst=1):
        b = self.board
        if b.background and ui is None: return b.background.step()
        return b.tick(ui, turn(uio) if self.n and uio is not None else uio, rst)

    def load(self, words, cfg, tx1=0, tx0=0, start=True):
        self.board.load(self.n, words, cfg, tx1, tx0)
        self.board.start(self.n, start)

    def hold(self, ui, n=None):
        self.ready()
        self.board.hold(ui, n)

    def ready(self):
        if self.board.background: self.board.background.finish()
        self.board.choose(self.n)

    def command(self, code):
        self.ready()
        self.toggle["c"] ^= 1
        self.hold(0x40 | self.toggle["c"] << 4 | code)

    def push(self, byte, last=False, alt=False):
        if last: self.command(1)
        if alt: self.command(2)
        self.ready()
        for n in (byte & 15, byte >> 4):
            self.toggle["n"] ^= 1
            self.hold(0x20 | self.toggle["n"] << 4 | n)

    def look(self, reg):
        self.ready()
        self.hold(0x60 | reg | (self.toggle["p"] << 3 if reg & 16 else 0), 1)
        return self.uo

    # ---- loading through the live commands, while the other channel runs
    def point(self, place):
        """Where the next loaded bytes go: 0x20 + a selector, or a byte of the chosen bank."""
        self.command(2); self.push(place)

    def reload(self, words, cfg, tx1=0, tx0=0, start=True, check=True):
        """A new program for this channel, with slow pin changes only. True if the chip took it."""
        if len(cfg) == 18: cfg = bytes(cfg) + b"\0"
        data = b"".join(w.to_bytes(4, "little") for w in words)
        self.command(13)
        for i, b in enumerate(data):
            if i % 32 == 0:
                self.point(0x25); self.push(i // 32); self.point(0)
            self.push(b)
        for i, b in enumerate(data if check else b""):
            if i % 32 == 0: self.point(0x25); self.push(i // 32)
            self.point(i % 32)
            if self.look(0) != b: return False
        for place, some in ((0x28, cfg), (0x21, [tx0]), (0x24, [tx1]), (0x20, [len(words)])):
            self.point(place)
            for b in some: self.push(b)
        good = self.look(9) >> 5 == 0b011
        if start: self.command(14)
        return good

    def pop(self):
        byte = self.look(16)
        last = self.look(10) >> 2 & 1
        self.toggle["p"] ^= 1
        self.hold(0x70 | self.toggle["p"] << 3)
        return byte, last

    def rx_count(self): return self.look(10) >> 3          # 31 means 31 or more
    def tx_count(self): return self.look(15) & 127         # exact
    def tx_lost(self): return self.look(15) >> 7           # a pushed byte found no place

    def event(self, name):
        i = EV[name]
        assert i < 16, "the host reads the first sixteen events"
        return self.look(12 + (i >> 3)) >> (i & 7) & 1


class Background:
    """Host work for one channel, clock by clock, while a test drives the other one.

    `work` is a generator: it calls the steps below with `yield from` and yields True
    when it is between two host actions. The other port waits for such a moment.
    """
    def __init__(self, port, work):
        self.port, self.board, self.free = port, port.board, True
        self.work = work(self)
        self.board.background = self

    def step(self):
        self.free = next(self.work, None)
        if self.free is None: self.board.background, self.free = None, True
        return self.board.tick()

    def finish(self):
        while not self.free: self.step()

    def hold(self, ui, n=Board.gap):
        self.board.ui = ui
        for _ in range(n): yield False

    def choose(self):
        b, n = self.board, self.port.n
        if b.chosen != n: b.chosen = n; yield from self.command(9 + n)

    def command(self, code):
        yield from self.choose()
        t = self.board.toggle; t["c"] ^= 1
        yield from self.hold(0x40 | t["c"] << 4 | code)

    def push(self, byte, last=False):
        yield from self.choose()
        if last: yield from self.command(1)
        t = self.board.toggle
        for n in (byte & 15, byte >> 4):
            t["n"] ^= 1
            yield from self.hold(0x20 | t["n"] << 4 | n)

    def look(self, reg):
        yield from self.choose()
        yield from self.hold(0x60 | reg | (self.board.toggle["p"] << 3 if reg & 16 else 0), 1)
        return self.board.uo

    def pop(self):
        byte = yield from self.look(16)
        marks = yield from self.look(10)
        t = self.board.toggle; t["p"] ^= 1
        yield from self.hold(0x70 | t["p"] << 3)
        return byte, marks >> 2 & 1, marks >> 1 & 1


def one_channel(n, **kw):
    """A stand-in for the single-channel Chip class, on channel n of a new board."""
    def make(line=lambda t, drive: 0):
        return Board(*((None, line) if n else (line, None)), **kw).port(n)
    return make
