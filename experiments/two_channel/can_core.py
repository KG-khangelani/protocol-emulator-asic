"""A real CAN controller as the other node: the OpenCores CAN core, compatible with the SJA1000.

Independent: the whole controller is third-party Verilog, fetched and compiled as it is. For tests
with a damaged bus one line of it is repaired, see `REPAIR`. Ours are the clock around it
(can_core.cpp) and `host`, the small driver program that a microcontroller next to an SJA1000 would
run. The registers are those of the SJA1000 data sheet. A `Core` sits on `can.Bus` like `can.Node`.

`compare` flips one bit of a frame and gives the bus traffic that follows. Two cores without a chip
give the reference: what a CAN node must do.
"""
import ctypes
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from experiments.two_channel import can
from experiments.two_channel.third_party import ROOT, fetch

CLOCK = can.CLOCK
MODE, COMMAND, STATUS, INTERRUPT, ENABLE, TIMING0, TIMING1 = 0, 1, 2, 3, 4, 6, 7
LOST_AT, ERROR_CODE, RX_ERRORS, TX_ERRORS, FRAME, DIVIDER = 11, 12, 14, 15, 16, 31

# The core counts received data bytes, and a frame that breaks off inside its data field leaves the
# count as it is. The data of the next good frame then lands in the wrong places. Two such cores
# without our chip show it too. `repaired` clears the count at every start bit.
REPAIR = "else if (sample_point & go_rx_crc_lim)\n    byte_cnt", "else if (sample_point & go_rx_crc_lim | go_rx_id1)\n    byte_cnt"


def build(repaired=False, out="build/can_core"):
    """Compile once per source content. Concurrent callers never share a directory."""
    rtl, shim = fetch("can") / "rtl/verilog", Path(__file__).with_name("can_core.cpp")
    text = {f.name: f.read_text(encoding="latin-1") for f in sorted(rtl.glob("*.v"))}
    if repaired:
        old, new = REPAIR
        assert text["can_bsp.v"].count(old) == 1
        text["can_bsp.v"] = text["can_bsp.v"].replace(old, new)
    text["timescale.v"] = (rtl.parents[1] / "bench/verilog/timescale.v").read_text()
    text["can_core.cpp"] = shim.read_text()
    done = ROOT / out / hashlib.sha256("".join(text.values()).encode()).hexdigest()[:16]
    if not done.exists():
        (ROOT / out).mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=ROOT / out))
        for n, s in text.items(): (work / n).write_text(s)
        subprocess.run(["verilator", "--cc", "--build", "-j", "2", "-O3", "--no-timing", "--lib-create", "core",
                        "--language", "1364-2001", "-Wno-fatal", "-Wno-lint", "-Wno-style", "-DCAN_WISHBONE_IF",
                        "--top-module", "can_top", f"-I{work}", "-CFLAGS", "-fPIC -O2", "--Mdir", str(work / "obj"),
                        *(str(work / n) for n in text if n != "timescale.v")], check=True, capture_output=True)
        try: work.rename(done)
        except OSError: shutil.rmtree(work)        # another caller finished first
    return done / "obj/libcore.so"


class Core:
    """queue, sent and got hold frames as `can.Node` does. errors holds the error codes that the core caught."""
    pipe = ()

    def __init__(self, rate, ppm=0, clock=24_000_000, segments=(8, 3), jump=2, listen=False, basic=False,
                 repaired=False):
        """segments: time quanta before and after the sample point, without the first one."""
        prescale, rest = divmod(clock, 2 * rate * (1 + sum(segments)))
        assert not rest and 1 <= prescale <= 64
        self.lib = ctypes.CDLL(str(build(repaired)))
        self.lib.core_new.restype, self.lib.core_new.argtypes = ctypes.c_void_p, [ctypes.c_double]
        self.lib.core_free.argtypes = [ctypes.c_void_p]
        self.lib.core_tick.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.lib.core_access.argtypes = [ctypes.c_void_p] + [ctypes.c_uint] * 3
        self.p = self.lib.core_new(clock / CLOCK / (1 + ppm / 1e6))    # ppm > 0: long bits, as in can.Node
        self.timing = (jump - 1) << 6 | prescale - 1, (segments[1] - 1) << 4 | segments[0] - 1
        self.listen, self.basic = listen, basic
        self.queue, self.sent, self.got, self.errors, self.lost = [], [], [], [], []
        self.counters, self.peak, self.bus_off, self.overruns = (0, 0), (0, 0), 0, 0
        self.out, self.program = 1, self.host()
        next(self.program)

    def close(self):
        if self.p: self.lib.core_free(self.p)
        self.p = None

    def tick(self, level):
        r = self.lib.core_tick(self.p, level)
        self.out = r & 1
        if not r & 2: self.program.send(r >> 8)        # the register port is free: the next access
        return self.out

    # ---- the driver. Every `yield` waits for one register access.
    def write(self, register, value):
        self.lib.core_access(self.p, register, 1, value); yield

    def read(self, register):
        self.lib.core_access(self.p, register, 0, 0)
        return (yield)

    def host(self):
        yield
        yield from self.write(DIVIDER, 0 if self.basic else 0x80)
        for register, value in zip((TIMING0, TIMING1), self.timing): yield from self.write(register, value)
        for r in ((5,) if self.basic else range(20, 24)): yield from self.write(r, 0xFF)     # accept every frame
        if not self.basic: yield from self.write(ENABLE, 0xFF)
        start = 0 if self.basic else 2 * self.listen
        yield from self.write(MODE, start)
        busy = False
        while True:
            status = yield from self.read(STATUS)
            if status & 1:
                self.got.append((yield from self.receive()))
                yield from self.write(COMMAND, 4)                  # free the buffer
            if status & 2:
                self.overruns += 1; yield from self.write(COMMAND, 8)
            if busy and status & 4:
                busy = False
                if status & 8: self.sent.append(self.queue.pop(0))
            elif self.queue and status & 4:
                yield from self.send(self.queue[0]); busy = True
                yield from self.write(COMMAND, 1)
            if self.basic: continue
            cause = yield from self.read(INTERRUPT)
            if cause & 0x80: self.errors.append((yield from self.read(ERROR_CODE)))
            if cause & 0x40: self.lost.append((yield from self.read(LOST_AT)))
            self.counters = ((yield from self.read(RX_ERRORS)), (yield from self.read(TX_ERRORS)))
            self.peak = tuple(map(max, self.peak, self.counters))
            if (yield from self.read(MODE)) & 1:                   # after bus-off the core waits for its host
                self.bus_off += 1; busy = False
                yield from self.write(MODE, start)

    def send(self, frame):
        ident, ext, rtr, dlc, data = frame
        if self.basic:
            assert not ext
            raw, at = [ident >> 3, (ident & 7) << 5 | rtr << 4 | dlc, *data], 10
        else:
            head = (ident << 3).to_bytes(4, "big") if ext else (ident << 5).to_bytes(2, "big")
            raw, at = [ext << 7 | rtr << 6 | dlc, *head, *data], FRAME
        for i, b in enumerate(raw): yield from self.write(at + i, b)

    def receive(self):
        if self.basic:
            a, b = (yield from self.read(20)), (yield from self.read(21))
            ident, ext, rtr, dlc, at = a << 3 | b >> 5, False, bool(b & 16), b & 15, 22
        else:
            info = yield from self.read(FRAME)
            ext, rtr, dlc = bool(info & 128), bool(info & 64), info & 15
            ident = 0
            for i in range(4 if ext else 2): ident = ident << 8 | (yield from self.read(FRAME + 1 + i))
            ident, at = (ident >> 3, FRAME + 5) if ext else (ident >> 5, FRAME + 3)
        data = bytearray()
        for i in range(0 if rtr else min(dlc, 8)): data.append((yield from self.read(at + i)))
        return ident, ext, rtr, dlc, bytes(data)


# ------------------------------------------------------------------- scenarios
class Ear:
    """A node that may hear something else than the bus level."""
    pipe = ()

    def __init__(self, node, bus): self.node, self.bus = node, bus

    out = property(lambda self: self.node.out)

    def tick(self, level):
        return self.node.tick(self.bus.hurt(self.bus.t, self.node, level) if self.bus.hurt else level)


class Bus(can.Bus):
    """hurt(t, who, level) gives the level that one node hears. `who` is the node or the chip's channel.
    `chip` holds what channel A sends."""
    hurt = None

    def __init__(self, nodes, **kw):
        super().__init__([Ear(n, self) for n in nodes], **kw)
        self.chip = bytearray()

    def line(self, key):
        heard = super().line(key)

        def one(t, drive):
            level = heard(t, drive) >> 2
            if not key: self.chip.append(drive[0] & 1 if drive[1] & 1 else 1)
            return (self.hurt(t, key, level) if self.hurt else level) << 2
        return one


def start(nodes, rate, channels=(0,), **kw):
    """A running chip on a bus with the nodes, after everybody has joined. Returns (bus, controller)."""
    bus = Bus(nodes, **kw)
    c = can.join(bus, rate, channels)
    c.run(40 * CLOCK // rate)
    return bus, c


def compare(sender, receiver, frame, flip, who, rate=1_000_000, bits=200):
    """Send one frame between "core" and "chip". `who` hears bit number `flip` of it inverted: "sender",
    "receiver" or "both". Returns the bus as a string of bits from the start bit to the last zero, the
    received frames, and True if the sender counts the frame as sent."""
    bit = CLOCK // rate
    cores = {n: Core(rate, repaired=True) for n, kind in (("sender", sender), ("receiver", receiver)) if kind == "core"}
    port = None
    if len(cores) == 1:
        bus, c = start(cores.values(), rate); port = c.ports[0]
        def tick(): return c.step(port) or port.tick()
    else:
        bus = Bus(cores.values()); line, clock = bus.line(1), iter(range(1 << 30))
        def tick(): line(next(clock), (1, 1))
        for _ in range(40 * bit): tick()
    if sender == "chip": c.send(port, *can.as_sent(frame))
    else: cores["sender"].queue.append(frame)
    while bus.level: tick()
    first, at = bus.t, len(bus.log) - 1
    victims = [cores.get(n, 0) for n in ("sender", "receiver") if who in (n, "both")]

    def hurt(t, node, level): return level ^ (node in victims and (t - first) // bit == flip)
    bus.hurt = hurt
    while bus.t < first + bits * bit: tick()
    levels = "".join(str(x) for x in bus.log[at + bit * 6 // 10::bit]).rstrip("1")
    got = c.got[port] if receiver == "chip" else cores["receiver"].got
    done = not port.tx_count() if sender == "chip" else bool(cores["sender"].sent)
    if port: port.close()
    for core in cores.values(): core.close()
    return levels, got, done
