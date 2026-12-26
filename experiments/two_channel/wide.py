"""Wide output: a quad SPI flash host, a character display on a 4-bit bus, and an 8-bit bus writer.

quad flash (6 pins)
    Pins: 0 to 3 are IO0 to IO3, 4 SCK, 5 CS. SPI mode 0. A transaction is a row of
    marked frames in the transmit queue. The first byte of a frame is its kind:

        ONE_OUT, bytes         on IO0, high bit first. From CS on, IO2 and IO3 are high
        ONE_IN, 1 per byte     each byte from IO1 comes back as one byte
        FOUR_OUT, bytes        on IO0 to IO3, high half first. Then the pins are let go
        FOUR_IN, counts        16 reads sixteen bytes, 1 reads one. Each half comes back
                               as one byte, pins 3 to 0 of it: `halves` joins them
        DUMMY, 1 per two       clocks with all four pins let go
        BUSY                   alone: repeat an 8-bit read until bit 0 is 0, then give the byte
        END                    alone: raise CS and give one marked 0

    The clock waits while a queue has no byte or no room, so nothing is ever lost.
    Between transactions CS, IO2 and IO3 are high, SCK and IO0 low, and IO1 is let go.

character display (7 pins)
    HD44780 on its 4-bit bus. Pins: 0 to 3 are D4 to D7, 4 RS, 5 R/W, 6 E. A frame is one
    control byte and then any number of bytes. `START` is the start after power-on. Control: 1 the bytes are text, not
    instructions. 2 send only the high half and do not ask for the busy flag, as the
    first steps after power-on need. After each byte the program reads the busy flag
    until the display is ready. After the frame the host gets one marked 0.

8-bit bus (8 pins and 2 status outputs)
    All eight pins carry data, so the strobe has to come from another pin. While the
    host reads no register, uo_out shows the state of the chosen channel: bit 6 is high
    exactly while it waits, and bit 4 is bit 4 of the program address. So a WAIT is the
    write strobe WRX, and the place of the loop is D/CX. Frame: one command, then its data.
    The price: this channel has to stay chosen, and any register that the host reads shows on
    the same outputs. While bytes are on their way it must read nothing, and later only
    selector 15, whose bit 6 is 0. Then no flow control is needed, for the program is faster
    than the host. ui_in should pass through 0 between a pushed byte and a command, because a
    skew of its pins could read a register there. Reset the panel after the program is loaded.
    The other channel has no pin left, but `paint` lets it make the data.

Load these programs through the live commands. Load mode drives all eight pins with the
bytes of the loader, and a flash or a display on them would take those for commands.

Independent: `Flash`, `Display` and `Panel` are written from data sheets and share no code
with the programs. Flash: Winbond W25Q128FV and W25Q128JV, the stricter time of the two.
Display: Hitachi HD44780U at 2.7 to 4.5 V. Panel: Ilitek ILI9341, 8080-I with 8 bits.
"""
import random

from experiments.two_channel.streams import QUIET, Stream

NS = 1e9 / 60e6                        # one clock
SCK, CS = 4, 5
END, ONE_OUT, ONE_IN, FOUR_OUT, FOUR_IN, DUMMY, BUSY = 0, 1, 2, 4, 8, 16, 32


def quad(slow=0):
    """Clocks per SCK cycle: 3 on one pin, 2 for quad output, 3 for quad input. An answer has to
    be back 2 clocks (33 ns) after the falling edge. slow: more clocks for each cycle of a read."""
    a = Stream(); sck, cs = 1 << SCK, 1 << CS

    def high(): a.set(sck, sck, sck)
    def low(): a.set(sck, 0, sck)

    def cycles(n, *read):
        """n clock cycles. The level that is read was sampled in the clock in which SCK rose."""
        end = f"c{len(a.words)}"; a.loop(n, end); high(); low()
        for r in read: r()
        if read: a.w(slow)
        a.label(end)

    def more(to): a.event("took_last", 1, 0, to); a.goto("next")
    a.label("idle"); a.set(0x3F, cs | 12, 0x3D)              # IO1 is let go. IO2 and IO3 are high: no hold
    a.label("next"); a.take(0); a.set(cs, 0, cs)
    for name, kind in (("four_in", FOUR_IN), ("four_out", FOUR_OUT), ("dummy", DUMMY), ("one_out", ONE_OUT),
                       ("one_in", ONE_IN), ("busy", BUSY)):
        a.match(3, 0, name, bits=kind)
    a.set(cs, cs, cs); a.give(None, "value", 0, last=True); a.goto("idle")

    a.label("one_out"); a.take(0)
    a.loop(8, "one_end"); a.step(0, 1); high(); low(); a.label("one_end")
    more("one_out")
    a.label("one_in"); a.take(0); cycles(8, lambda: a.step(0, 1)); a.give(None); more("one_in")
    a.label("busy"); cycles(8, lambda: a.step(0, 1)); a.copy(0); a.match(3, 0, "busy", bits=1)
    a.give(None); a.goto("next")

    a.label("four_out"); a.take(0)
    for part in ("high", "low"): a.set_tx0(sck | 15, sck | 15, part); high()
    a.event("took_last", 1, 0, "four_out")
    a.set(sck | 15, 0, sck); a.goto("next")
    a.label("dummy"); a.set(15, 0, 0)
    a.label("two"); a.take(0); cycles(2); more("two")

    # Half a queue of room is enough for sixteen bytes, so no give inside the loop has to wait.
    def halves_in(n):
        name = f"room{n}"; a.label(name); a.event("rx_half", 0, 4095, name)
        cycles(2 * n, lambda: a.give(None, "pins")); more("four_in")
    a.label("four_in"); a.take(0); a.match(3, 16, "few", bits=16); halves_in(16)
    a.label("few"); halves_in(1)
    return a.build(), QUIET, {}


# ------------------------------------------------- transactions, as lists of frames
def counts(n): return bytes([16] * (n // 16) + [1] * (n % 16))
def halves(data): return bytes((a & 15) << 4 | b & 15 for a, b in zip(data[::2], data[1::2]))


def frame(kind, data=b""):
    if not len(data) and kind not in (BUSY, END): raise ValueError("this kind of frame needs data")
    return bytes([kind]) + bytes(data)


def simple(op, data=b"", read=0):
    """A command with everything on one pin."""
    return [frame(ONE_OUT, bytes([op]) + bytes(data))] + ([frame(ONE_IN, [1] * read)] if read else []) + [frame(END)]


def read_quad(address, n, mode=0xFF, first=True):
    """0xEB. After mode 0xA5 the next read starts with its address: first=False."""
    return [*[frame(ONE_OUT, [0xEB])] * first, frame(FOUR_OUT, address.to_bytes(3, "big") + bytes([mode])),
            frame(DUMMY, [1, 1]), *([frame(FOUR_IN, counts(n))] if n else []), frame(END)]


def program_quad(address, data, op=0x32):
    """Write enable, one page, and wait until it is done. 0x32 has the address on one pin, 0x38 on four."""
    if not 1 <= len(data) <= 256 - address % 256: raise ValueError("the flash programs 1 to 256 bytes inside one page")
    at = address.to_bytes(3, "big")
    head = [frame(ONE_OUT, bytes([op]) + at)] if op == 0x32 else [frame(ONE_OUT, [op]), frame(FOUR_OUT, at)]
    return simple(6) + head + [frame(FOUR_OUT, data), frame(END)] + until_ready()


def until_ready(): return [frame(ONE_OUT, [5]), frame(BUSY), frame(END)]


# -------------------------------------------------------------------- flash model
class Flash:
    """A serial flash. `delay`: from a falling clock at our pin to the answer at our pin, in clocks.
    Until then the pins carry random levels. Everything that breaks the data sheet goes to `faults`."""
    ID = b"\xef\x40\x18"
    # op: address pins, mode byte, dummy clocks, data pins, data goes out
    OPS = {0x9F: (0, 0, 0, 1, 1), 0x05: (0, 0, 0, 1, 1), 0x35: (0, 0, 0, 1, 1), 0x06: (0, 0, 0, 0, 0),
           0x31: (0, 0, 0, 1, 0), 0x20: (1, 0, 0, 0, 0), 0x03: (1, 0, 0, 1, 1), 0x0B: (1, 0, 8, 1, 1),
           0x6B: (1, 0, 8, 4, 1), 0xEB: (4, 1, 4, 4, 1), 0x02: (1, 0, 0, 1, 0), 0x32: (1, 0, 0, 4, 0),
           0x38: (4, 0, 0, 4, 0)}      # 0x38 is Macronix 4PP. Winbond parts use 0x32
    # ns: CS low to clock, clock to CS high, CS high after a read and after a write, output off
    LEAD, LAG, REST, REST_WRITE, OFF, SETUP, HOLD = 5, 3, 10, 50, 7, 2, 3

    def __init__(self, delay=1.0, busy=2000, seed=0):
        self.delay, self.busy_time, self.rng = delay, busy, random.Random(seed)
        self.cells, self.quad_on, self.enabled, self.ready_at = {}, False, False, 0
        self.faults, self.done, self.rises, self.straight = [], [], [], None
        self.cs, self.clk, self.io, self.now = 1, 0, (15, 0), 0
        self.up, self.down, self.moved, self.rose, self.wrote = -99, -99, [-99] * 4, -99, False
        self.out, self.wide, self.begin, self.off = None, 0, 0, None     # what the flash drives

    def fault(self, what): self.faults.append((what, self.now))
    def need(self, what, since, ns):
        if (self.now - since) * NS < ns: self.fault(what)

    def get(self, at): return self.cells.get(at & 0xFFFFFF, 0xFF)

    # ---- one transaction
    def begin_transaction(self):
        self.need("CS high too short", self.up, self.REST_WRITE if self.wrote else self.REST)
        if self.clk: self.fault("mode 0 rests low")
        self.down, self.wrote, self.got = self.now, False, bytearray()
        self.op, self.address, self.mode, self.sent = self.straight, 0, 0, 0
        self.stage, self.left, self.value = ("address", 24, 0) if self.straight else ("op", 8, 0)
        self.lanes = 4 if self.straight else 1

    def next_stage(self):
        """After the last bit of a part."""
        v, self.value = self.value, 0
        if self.stage == "op":
            self.op = v
            if v not in self.OPS or self.now < self.ready_at and v != 5:
                self.fault(f"command {v:02x}"); self.stage = "off"; return
            if 4 in (self.OPS[v][0], self.OPS[v][3]) and not self.quad_on: self.fault("quad is off")
        pins, mode, dummy, data, out = self.OPS[self.op]
        if self.stage == "op" and pins: self.stage, self.left, self.lanes = "address", 24, pins; return
        if self.stage == "address": self.address = v
        if self.stage == "address" and mode: self.stage, self.left, self.lanes = "mode", 8, 4; return
        if self.stage == "mode": self.mode = v
        if self.stage in ("address", "mode") and dummy: self.stage, self.left = "dummy", dummy; return
        if self.stage == "data": self.got.append(v)
        self.stage, self.left, self.lanes = ("send" if out else "data") if data else "off", 8, data

    def rise(self):
        self.need("CS setup", self.down, self.LEAD); self.need("clock low", self.fell, 4)
        self.rose = self.now; self.rises.append(self.now)
        if self.stage == "off": self.fault("clock after the end"); return
        if self.stage == "send": return
        if self.stage != "dummy":
            level, oe = self.io; mask = 15 if self.lanes == 4 else 1
            if oe & mask != mask: self.fault("floating input")
            if not self.quad_on and ~level & oe & 12: self.fault("write protect or hold is low")
            for k in range(self.lanes): self.need("setup", self.moved[k], self.SETUP)
            self.value = self.value << self.lanes | level & mask
        self.left -= 1 if self.stage == "dummy" else self.lanes
        if not self.left: self.next_stage()

    def fall(self):
        self.need("clock high", self.rose, 4); self.fell = self.now
        if self.stage != "send": return
        if self.left == 8:
            at = self.address + self.sent; self.sent += 1
            self.byte = {0x9F: self.ID[(self.sent - 1) % 3], 0x35: 2 * self.quad_on,
                         5: (self.now < self.ready_at) | self.enabled << 1}.get(self.op, self.get(at))
        self.left -= self.lanes; bits = self.byte >> self.left & (1 << self.lanes) - 1
        self.left = self.left or 8
        self.out, self.begin = bits if self.lanes == 4 else bits << 1, self.now
        self.wide = 15 if self.lanes == 4 else 2

    def end_transaction(self):
        self.need("CS hold", self.rose, self.LAG)
        self.up, self.off = self.now, self.now
        whole = self.stage in ("send", "off") or self.stage == "data" and self.left == 8
        if not whole: self.fault("CS rose inside a byte")
        self.done.append((self.op, self.address, bytes(self.got) if self.got else max(0, self.sent - 1)))
        self.straight = 0xEB if self.op == 0xEB and self.mode >> 4 & 3 == 2 else None
        if self.op == 6: self.enabled = True
        if self.op not in (0x31, 0x20, 0x02, 0x32, 0x38): return
        if not self.enabled: self.fault("not write enabled"); return
        if self.op == 0x31: self.quad_on = bool(self.got[0] & 2)
        elif self.op == 0x20:
            for k in range(4096): self.cells.pop(self.address & ~4095 | k, None)
        else:
            page = self.address & ~255                       # an address after the page's end wraps
            for k, b in enumerate(self.got): at = page | self.address + k & 255; self.cells[at] = self.get(at) & b
        self.enabled, self.wrote, self.ready_at = False, True, self.now + self.busy_time

    fell = -99

    def __call__(self, t, drive):
        value, oe = drive; self.now = now = t - 1            # outputs changed just after the last clock
        cs, clk, io = (value | ~oe) >> CS & 1, value >> SCK & 1, (value & oe & 15, oe & 15)
        for k in range(4):
            if (io[0] ^ self.io[0] | io[1] ^ self.io[1]) >> k & 1:
                if not self.cs and self.stage not in ("send", "dummy", "off"): self.need("hold", self.rose, self.HOLD)
                self.moved[k] = now
        self.io = io
        if cs != self.cs:
            self.cs = cs; self.begin_transaction() if not cs else self.end_transaction()
        if clk != self.clk:
            self.clk = clk
            if not cs: self.rise() if clk else self.fall()
        pins = io[0] | self.rng.getrandbits(4) & ~io[1]      # nobody drives: any level
        if self.out is not None:
            if io[1] & self.wide: self.fault("two drivers")
            seen = self.out if t >= self.begin + self.delay else self.rng.getrandbits(4)
            pins = pins & ~self.wide | seen & self.wide
            if self.off is not None and (t - self.off) * NS >= self.OFF: self.out = self.off = None
        else: self.off = None
        return pins


# ------------------------------------------------------------- character display
RS, RW, E = 4, 5, 6
TEXT, HALF = 1, 2
# The start after power-on (HD44780U, figure 24) with a little margin: wait so many ms, then queue the frame.
# It ends with two lines, the picture on, and the cursor at the first place.
START = ((41, bytes([HALF, 0x30])), (4.2, bytes([HALF, 0x30])), (.11, bytes([HALF, 0x30])), (.04, bytes([HALF, 0x20])),
         (.04, bytes([0, 0x28, 0x08, 0x01, 0x06, 0x0C])))


def display():
    """62 clocks (1.03 us) for each half of a byte, long enough at 3 V."""
    a = Stream(); rs, rw, e = 1 << RS, 1 << RW, 1 << E

    def pulse(): a.set(e, e, e); a.w(29); a.set(e, 0, e); a.w(31)
    a.set(rs | rw | e, 0, rs | rw | e)
    a.label("idle"); a.take(0); a.mark(lower=[4, 5, 6]); a.event("took_last", 0, 0, "done")
    a.match(3, TEXT, "order", bits=TEXT); a.mark([5]); a.label("order")
    a.match(3, HALF, "byte", bits=HALF); a.mark([6])
    a.label("byte"); a.take(0); a.set(rs | rw, 0, rs | rw)
    a.event("f5", 1, 0, "send"); a.set(rs, rs, rs)
    a.label("send"); a.set_tx0(15, 15, "high"); a.w(4); pulse()
    a.event("f6", 0, 0, "done")
    a.set_tx0(15, 15, "low"); pulse()
    a.set(rs | rw | 15, rw, rs | rw); a.w(3)
    a.label("poll"); a.mark([4]); a.set(e, e, e); a.w(26); a.test(3, 1, "free")      # D7 is the busy flag
    a.label("rest"); a.w(2); a.set(e, 0, e); a.w(31); pulse()                        # the low half has to follow
    a.event("f4", 0, 0, "poll")
    a.label("done"); a.event("took_last", 1, 0, "byte"); a.give(None, "value", 0, last=True); a.goto("idle")
    a.label("free"); a.mark(lower=[4]); a.goto("rest")
    return a.build(), QUIET, {}


class Display:
    """HD44780U with two lines. It starts on the 8-bit bus and hears nothing for 40 ms, as after power-on
    at 2.7 V, and is slow like the real one."""
    AS, HIGH, CYCLE, SETUP, HOLD, HOLD_RS, ANSWER, OFF = 60, 450, 1000, 195, 10, 20, 360, 5
    SLOW, SLOWER = 37e3, 1.52e6        # ns for most instructions, and for clear and home

    def __init__(self):
        self.cells, self.at, self.step = bytearray(b" " * 128), 0, 1
        self.four, self.first, self.waits, self.ready = False, None, [4.1e6, 1e5], 40e6
        self.e, self.ctl, self.d, self.rng = 0, 0, (0, 0), random.Random(5)
        self.up = self.down = self.ctl_moved = self.d_moved = -1e9
        self.faults, self.reads, self.now, self.on = [], 0, 0, False

    def fault(self, what): self.faults.append((what, round(self.now)))
    def need(self, what, since, ns):
        if self.now - since < ns: self.fault(what)

    def lines(self): return self.cells[:16].decode("latin1"), self.cells[64:80].decode("latin1")

    def order(self, v):
        self.ready = self.now + (self.SLOWER if v < 4 else self.SLOW)
        if v & 0x80: self.at = v & 127
        elif v & 0x40: self.fault("character memory is not modelled")
        elif v & 0x20:
            self.four = not v & 0x10
            if self.waits and not self.four: self.ready = self.now + self.waits.pop(0)
        elif v & 0x10: self.fault("shift is not modelled")
        elif v & 8: self.on = bool(v & 4)
        elif v & 4: self.step = 1 if v & 2 else -1
        elif v & 2: self.at = 0
        elif v: self.cells[:], self.at, self.step = b" " * 128, 0, 1

    def fall(self, rs, rw, nibble):
        self.need("E too short", self.up, self.HIGH); self.down = self.now
        if not rw:
            self.need("data setup", self.d_moved, self.SETUP)
            if self.d[1] != 15: self.fault("floating input")
        if self.four:
            if self.first is None: self.first = nibble; return
            nibble |= self.first << 4; self.first = None
        else: nibble <<= 4                                    # D0 to D3 are not connected
        if rw: self.reads += 1; return
        if self.now < self.ready: self.fault("busy")
        if rs:
            self.cells[self.at] = nibble; self.at = self.at + self.step & 127
            self.ready = self.now + self.SLOW
        else: self.order(nibble)

    def __call__(self, t, drive):
        value, oe = drive; self.now = (t - 1) * NS
        e, ctl, d = value >> E & 1, value >> RS & 3, (value & oe & 15, oe & 15)
        if ctl != self.ctl:
            self.need("RS hold", self.down, self.HOLD_RS); self.ctl_moved = self.now
            if self.e: self.fault("RS moved while E is high")
        if d != self.d:
            if not self.ctl & 2: self.need("data hold", self.down, self.HOLD)
            self.d_moved = self.now
        self.ctl, self.d = ctl, d; rs, rw = ctl & 1, ctl >> 1
        if e != self.e:
            self.e = e
            if e:
                self.need("RS setup", self.ctl_moved, self.AS); self.need("E cycle", self.up, self.CYCLE); self.up = self.now
            else: self.fall(rs, rw, d[0])
        pins = d[0] | self.rng.getrandbits(4) & ~d[1]
        if rw and (e or self.now - self.down < self.OFF):
            if oe & 15: self.fault("two drivers")
            if e and self.now + NS - self.up >= self.ANSWER:
                byte = (self.now < self.ready) << 7 | self.at
                pins = byte & 15 if self.four and self.first is not None else byte >> 4
        return pins


# ----------------------------------------------------------------- 8-bit bus
WRX, DCX = 6, 4                        # bits of uo_out


def eight(strobe=2):
    """strobe: clocks that WRX is high. A byte takes 4 clocks more."""
    a = Stream()

    def byte(): a.take(0); a.set_tx0(255, 255, "all"); a.wait(strobe)      # a waiting take is not a WAIT state
    a.set(255, 0, 255)
    a.label("command"); byte(); a.event("took_last", 0, 0, "command"); a.goto("data")
    while len(a.words) < 1 << DCX: a.halt()
    a.label("data"); byte(); a.event("took_last", 1, 0, "data"); a.goto("command")
    return a.build(), QUIET, {}


def paint(rows, width=240):
    """For the other channel: fills a window with the colour in TX0 (high) and TX1. At most 80 rows. Load it
    without a start, queue 0x2C without the mark for the bus, and start with command 15. It has no WAIT word,
    so even while this channel is chosen it makes no strobe."""
    a = Stream()

    def pixel(last=False): a.give(None, "tx0", peer=True); a.give(None, "tx1", peer=True, last=last)
    for k in range(rows):
        a.loop(width - (k + 1 == rows), f"row{k}"); pixel(); a.label(f"row{k}")
    pixel(True); a.halt()
    return a.build(), QUIET, {}


def write_bus(port, command, data=b""):
    """One command and its data. Between two kinds of host action all pins pass through 0."""
    out = bytes([command]) + bytes(data)
    for b in out[:-1]: port.push(b)
    port.hold(0); port.command(1); port.hold(0); port.push(out[-1]); port.hold(0, 20)


class Panel:
    """ILI9341 with 16-bit colour. It hears the eight pins and two status outputs of the board."""
    HIGH, LOW, CYCLE, SETUP, HOLD = 15, 15, 66, 10, 10

    board = None                       # set it before the first clock: these outputs are not on the line

    def __init__(self):
        self.wr = self.dc = self.data = 0
        self.up = self.down = self.moved = self.switched = -99
        self.faults, self.log, self.memory, self.window, self.rises = [], [], {}, [0, 239, 0, 319], []

    def __call__(self, t, drive):
        now, uo = t - 1, self.board.uo
        wr, dc, data = uo >> WRX & 1, uo >> DCX & 1, drive[0]

        def need(what, since, ns):
            if (now - since) * NS < ns: self.faults.append((what, now))
        if data != self.data: need("hold", self.up, self.HOLD); self.data, self.moved = data, now
        if dc != self.dc: need("D/CX hold", self.up, 1); self.dc, self.switched = dc, now
        if wr != self.wr:
            self.wr = wr
            if wr:
                need("low", self.down, self.LOW); need("cycle", self.up, self.CYCLE); need("setup", self.moved, self.SETUP)
                need("D/CX setup", self.switched, self.SETUP); self.up = now; self.rises.append(now)
                if drive[1] != 255: self.faults.append(("floating", now))
                self.write(dc, data)
            else: need("high", self.up, self.HIGH); self.down = now
        return 0

    def write(self, dc, byte):
        if not dc: self.log.append([byte]); self.x = self.y = None; return
        entry = self.log[-1]; entry.append(byte); n = len(entry) - 1
        if entry[0] in (0x2A, 0x2B) and n == 4:
            k = 2 * (entry[0] == 0x2B)
            self.window[k:k + 2] = entry[1] << 8 | entry[2], entry[3] << 8 | entry[4]
        if entry[0] == 0x2C and not n & 1:
            x0, x1, y0, _ = self.window
            wide, k = x1 - x0 + 1, n // 2 - 1
            self.memory[x0 + k % wide, y0 + k // wide] = entry[-2] << 8 | byte
