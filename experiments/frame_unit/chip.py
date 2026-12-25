"""Compiled chip, a tiny assembler for the frame family, and the host controller."""
import ctypes
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from experiments.frame_unit import rtl

ROOT = rtl.ROOT
TOP = "tt_um_khangelani_protocol_emulator"
EV = {n: i for i, n in enumerate(
    "rx_done in_frame crc_a crc_b rx_err tx_busy tx_ready tx_level rx_empty host under host2 f0 f1 f2 f3".split())}


def build(out="build/frame_unit"):
    """Compile once per source content. Concurrent callers never share a directory."""
    here = Path(__file__).parent
    extra = [here / "sram.v", here / "shim.cpp"]
    text = "".join(rtl.sources().values()) + "".join(f.read_text() for f in extra)
    done = ROOT / out / hashlib.sha256(text.encode()).hexdigest()[:16]
    if not done.exists():
        (ROOT / out).mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=ROOT / out))
        files = [work / "src" / n for n in rtl.write(work / "src")] + extra
        subprocess.run(["verilator", "--cc", "--build", "-j", "4", "-O3", "--lib-create", "chip",
                        "-Wno-fatal", "-Wno-lint", "--top-module", TOP, "-CFLAGS", "-fPIC",
                        "--Mdir", str(work / "obj"), *map(str, files)], check=True, capture_output=True)
        try: work.rename(done)
        except OSError: shutil.rmtree(work)        # another caller finished first
    return done / "obj/libchip.so"


class Asm:
    """Labels are strings. Each method appends one word."""
    def __init__(self):
        self.words, self.labels = [], {}

    def label(self, name):
        assert name not in self.labels
        self.labels[name] = len(self.words)

    def set(self, m, v, oe): self.words.append((m << 16) | (oe << 8) | v)
    def wait(self, n): assert 0 <= n < 65536; self.words.append(0x40000000 | n)
    def halt(self): self.words.append(0x80000000)
    def loop(self, count, end): self.words.append(("loop", count, end))

    def wait_pin(self, pin, level, timeout, to):
        self.words.append((0xC1000000 | pin << 27 | level << 26 | timeout, 16, to))

    def event(self, name, level, timeout, to):
        assert 0 <= timeout < 4096
        self.words.append((0x88000000 | EV[name] << 23 | level << 22 | timeout, 12, to))

    def match(self, index, value, to, bits=0xFF):
        """value None compares with TX1."""
        alt = value is None
        self.words.append((0x90000000 | index << 25 | alt << 24 | bits << 8 | (value or 0), 16, to))

    def goto(self, to): self.words.append((0x88100000, 12, to))

    def frame(self, *ops, head=None, payload=False, crc=0, send=False, flip=(), raise_=(), lower=()):
        bit = dict(commit=21, drop=20, tx_commit=19, tx_rewind=18, ack=17, host_clear=16)
        w = 0x98000000 | send << 26 | (head is not None) << 25 | payload << 24 | crc << 22 | (head or 0)
        for op in ops:
            w |= 1 << bit[op]
        for f in raise_: w |= 1 << (12 + f)
        for f in lower: w |= 1 << (8 + f)
        for f in flip: w |= 0x1100 << f
        self.words.append(w)

    def build(self):
        out = []
        for pc, w in enumerate(self.words):
            if isinstance(w, tuple) and w[0] == "loop":
                w = 0x60000000 | (self.labels[w[2]] - pc - 1) << 24 | w[1]
            elif isinstance(w, tuple):
                w = w[0] | self.labels[w[2]] << w[1]
            out.append(w)
        assert len(out) <= 255
        return out


def config(half, *, manchester=0, stuff=0, split=0, idle=0, skip=0, hold=0, stream=0,
           preamble=0x55, count=0, sync=0, a=(16, 0, 0), b=(16, 0, 0)):
    flags = manchester | stuff << 1 | split << 2 | idle << 3 | skip << 4 | hold << 5 | stream << 6
    out = bytes([half, flags, preamble, sync, (b[0] - 1) << 4 | count, a[0] - 1])
    return out + b"".join(v.to_bytes(n, "big") for v, n in ((a[1], 4), (a[2], 4), (b[1], 2), (b[2], 2)))


class Chip:
    """The only access is through the public pins."""
    record = None      # a list here collects every clock of every chip, for replay.py
    def __init__(self, line=lambda t, drive: 0):
        self.lib = ctypes.CDLL(str(build()))
        self.lib.chip_new.restype = ctypes.c_void_p
        self.lib.chip_tick.argtypes = [ctypes.c_void_p] + [ctypes.c_uint] * 4
        self.lib.chip_free.argtypes = [ctypes.c_void_p]
        self.p = self.lib.chip_new()
        self.line, self.t, self.ui, self.trace = line, 0, 0, None
        self.drive = (0, 0)
        self.toggle = {"n": 0, "c": 0, "p": 0}
        for _ in range(4): self.tick(0, 0, 0)

    def close(self): self.lib.chip_free(self.p)

    def tick(self, ui=None, uio=None, rst=1):
        if ui is not None: self.ui = ui
        half = uio
        if uio is None:
            early = getattr(self.line, "half", None)   # level at the falling edge
            half = early(self.t) if early else None
            uio = self.line(self.t, self.drive)
            if half is None: half = uio
        r = self.lib.chip_tick(self.p, self.ui, half, uio, rst)
        if Chip.record is not None:
            Chip.record.append(self.ui << 40 | half << 32 | uio << 24 | r | rst << 48)
        self.t += 1
        self.uo, self.drive = r & 255, ((r >> 8) & 255, (r >> 16) & 255)
        return self.uo

    # ---- loading
    def write(self, reg, byte): self.tick(0xE0 | reg, byte)
    def read(self, reg):
        self.tick(0xA0 | reg, 0)
        return self.drive[0]

    def load(self, words, cfg, tx1=0, tx0=0, start=True):
        data = b"".join(w.to_bytes(4, "little") for w in words)
        assert self.read(7) == 0x23
        for i, b in enumerate(data):
            if i % 32 == 0: self.write(5, i // 32)
            self.tick(0xC0 | i % 32, b)
        for i, b in enumerate(data):
            if i % 32 == 0: self.write(5, i // 32)
            self.tick(0x80 | i % 32, 0); self.tick(0x80 | i % 32, 0)
            assert self.drive[0] == b, i
        for b in cfg: self.write(8, b)
        for b in cfg:                       # rotate once to read it back
            assert self.read(8) == b
            self.write(8, b)
        self.write(1, tx0)
        self.write(4, tx1)
        self.write(0, len(words))
        for _ in range(3): self.tick(0xA7, 0)   # still stopped; flush the synchronizer
        self.toggle = {"n": 0, "c": 0, "p": 0}       # the chip forgets its toggles in load mode
        if start: self.tick(0x60 | 12, 0)

    # ---- running; each host pin change is held for `gap` clocks
    gap = 5

    def hold(self, ui, n=None):
        self.ui = ui
        for _ in range(n or self.gap): self.tick()

    def command(self, code):
        self.toggle["c"] ^= 1
        self.hold(0x40 | self.toggle["c"] << 4 | code)

    def push(self, byte, last=False, alt=False):
        if last: self.command(1)
        if alt: self.command(2)
        for n in (byte & 15, byte >> 4):
            self.toggle["n"] ^= 1
            self.hold(0x20 | self.toggle["n"] << 4 | n)

    def look(self, reg):
        self.hold(0x60 | reg | (self.toggle["p"] << 3 if reg & 16 else 0), 1)
        return self.uo

    def pop(self):
        byte = self.look(16)
        last = self.look(10) >> 2 & 1
        self.toggle["p"] ^= 1
        self.hold(0x70 | self.toggle["p"] << 3)
        return byte, last

    def rx_count(self): return self.look(10) >> 3
    def event(self, name):
        i = EV[name]
        return self.look(12 + (i >> 3)) >> (i & 7) & 1
