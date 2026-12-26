"""1-Wire master for one channel: reset with presence, bytes out, bytes in, and ROM search, at
standard speed and at overdrive speed in one program.

Pins: 0 DQ, open drain, with an outside pull-up. Pin 1 only satisfies the shift words. This
program never drives it.

Each frame in the transmit queue is a command byte and its data. It gives one frame back,
whose last byte is a status. Commands can wait in the queue. Between them DQ is released.

    RESET            status PRESENT, NOBODY, or SHORT if the line is low when it must be high
    WRITE, bytes     status DONE
    READ, 0xFF...    one byte back for each 0xFF, and DONE
    SEARCH, 0 or 1   one step of the ROM search for each byte: read a bit and its inverse, choose,
                     and write the choice. If devices disagree, the byte decides. Back come 0 or 1,
                     the choice of all devices, or 2 or 3, a choice between them, and DONE, or
                     NOBODY as soon as no device answers

FAST added to a command means overdrive speed. A command with data needs at least one byte.
Any other command gives UNKNOWN.
`Bus` is the host's part: the search over all devices, and the CRC-8, which the chip's CRC
units cannot compute, for they see only frames of the serial unit.

Independent: `Device` and `Line` below are written from the 1-Wire data sheets.
"""
from experiments.two_channel.streams import CLOCK, QUIET, Stream

DQ, SPARE = 0, 1
M = 1 << DQ
RESET, WRITE, READ, SEARCH, FAST = 0, 1, 2, 3, 4
DONE, PRESENT, NOBODY, SHORT, UNKNOWN = 0, 1, 0xE0, 0xE1, 0xE2
US = CLOCK // 1_000_000

# In us. One: low time of a 1 and of a read. Look: when a read samples. Zero: low time of a 0. Slot: with the
# recovery. Then the reset: low time, when it looks for a device, and the end of the reset, both from the release.
TIMES = [(6, 14, 62, 70, 480, 68, 490), (1.2, 1.8, 7.5, 10, 70, 8, 50)]


def master(times=TIMES):
    a = Stream()

    def pull(): a.set(M, 0, M)
    def release(): a.set(M, 0, 0)

    def status(code): a.give(source="value", value=code, last=True); a.goto("idle")

    a.label("idle"); release()
    a.label("wait"); a.take(0)
    for fast in (0, 1):
        for op in (RESET, WRITE, READ, SEARCH):
            other = f"not{op}{fast}"
            a.match(3, op + FAST * fast, other); a.goto(f"{op}{fast}"); a.label(other)
    a.label("unknown"); a.event("took_last", 0, 0, "refuse"); a.take(0); a.goto("unknown")
    a.label("refuse"); status(UNKNOWN)
    for fast, row in enumerate(times):
        one, look, zero, slot, low, seek, end = [round(t * US) for t in row]

        def step(name): return f"{name}{fast}"

        def read(other):
            """A read slot up to the look at the line. Jump if it is 0. The slot has slot - look - 1 clocks left."""
            pull(); a.w(one - 1); release(); a.w(look - one - 1); a.test(DQ, 1, other)

        def write(bit):
            n = one if bit else zero
            pull(); a.w(n - 1); release(); a.w(slot - n - 1)

        a.label(step(RESET))
        a.until(DQ, 1, "short", 60 * US)
        pull(); a.w(low - 1); release(); a.w(seek - 1)
        a.test(DQ, 0, step("nobody"))
        a.w(end - seek - 1); a.test(DQ, 1, "short"); a.goto("present")
        a.label(step("nobody")); a.w(end - seek - 1); a.goto("nobody")

        a.label(step(WRITE)); a.take(0)
        a.loop(8, step("written"))
        pull(); a.w(one - 1)
        a.drive(DQ, SPARE, "lsb", od=True); a.sample(DQ, SPARE, "lsb", zero - one - 1)     # a 1 releases the line
        release(); a.w(slot - zero - 1)
        a.label(step("written"))
        a.event("took_last", 1, 0, step(WRITE)); a.goto("done")

        a.label(step(READ)); a.take(0)
        a.loop(8, step("read"))
        pull(); a.w(one - 1)
        a.drive(SPARE, DQ, "lsb", od=True); a.sample(SPARE, DQ, "lsb", look - one)         # also releases DQ
        a.w(slot - look - 1)
        a.label(step("read")); a.give()
        a.event("took_last", 1, 0, step(READ)); a.goto("done")

        a.label(step(SEARCH)); a.take(0)
        read(step("zero")); a.w(slot - look - 1)
        read(step("one")); a.goto("gone")                # two ones: nobody is there
        a.label(step("one")); a.w(slot - look - 1); a.give(source="value", value=1)
        a.label(step("write one")); write(1); a.goto(step("next"))
        a.label(step("zero")); a.w(slot - look - 1)
        read(step("both")); a.w(slot - look - 1); a.give(source="value", value=0)
        a.label(step("write zero")); write(0)
        a.label(step("next")); a.event("took_last", 1, 0, step(SEARCH)); a.goto("done")
        a.label(step("both")); a.w(slot - look - 1)
        a.match(3, 1, step("choose zero"), bits=1); a.give(source="value", value=3); a.goto(step("write one"))
        a.label(step("choose zero")); a.give(source="value", value=2); a.goto(step("write zero"))
    a.label("gone"); a.w(max(row[3] for row in times) * US)
    a.label("skip"); a.event("took_last", 0, 0, "nobody"); a.take(0); a.goto("skip")
    a.label("nobody"); status(NOBODY)
    a.label("present"); status(PRESENT)
    a.label("short"); status(SHORT)
    a.label("done"); status(DONE)
    return a.build(), QUIET, {}


# ---------------------------------------------------------------------- host
def crc8(data):
    """0 over a ROM with its CRC. x^8 + x^5 + x^4 + 1, low bit first."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8): crc = crc >> 1 ^ (0x8C if crc & 1 else 0)
    return crc


class Bus:
    """The host's part. `host` is a streams.Host that serves `port`."""
    def __init__(self, host, port): self.host, self.port, self.fast = host, port, 0

    def ask(self, command, data=b""):
        """(bytes, status) of one command."""
        got = self.host.got[self.port]; before = len(got)
        self.host.send(self.port, [command + self.fast, *data])
        self.host.run(until=lambda: len(got) > before and got[-1][1])
        reply = [b for b, _ in got[before:]]
        return bytes(reply[:-1]), reply[-1]

    def reset(self):
        """True if a device answers."""
        status = self.ask(RESET)[1]
        if status == SHORT: raise OSError("the line is shorted")
        return status == PRESENT

    def write(self, *data): self.ask(WRITE, data)
    def read(self, n): return self.ask(READ, b"\xff" * n)[0]

    def overdrive(self):
        """Every device that can goes to overdrive speed, until the next reset at standard speed."""
        self.fast = 0; found = self.reset()
        self.write(0x3C); self.fast = FAST
        return found

    def search(self, command=0xF0):
        """The ROMs of all devices as 8 bytes each. Raises ValueError if one fails its CRC.
        command 0xEC finds only the devices in alarm. It is normal that none answers."""
        found, rom, turn = [], 0, 64             # turn: the last place where a 0 was taken and a 1 was left
        while turn is not None:
            if not self.reset(): return found
            self.write(command)
            wanted = [rom >> i & 1 if i < turn else i == turn for i in range(64)]
            steps, status = self.ask(SEARCH, wanted)
            if status == NOBODY and command == 0xEC and not found and not steps: return found
            if status == NOBODY: raise OSError("a device left during the search")
            rom = sum((v & 1) << i for i, v in enumerate(steps))
            data = rom.to_bytes(8, "little")
            if crc8(data): raise ValueError(f"bad CRC in {data.hex()}")
            found.append(data)
            turn = max((i for i, v in enumerate(steps) if v == 2), default=None)
        return found


# --------------------------------------------------------------- other side
# Limits of the data sheets in us, standard and overdrive. A device waits, answers a reset, holds a 0 and
# samples a written bit somewhere inside these pairs.
PAUSE, PRESENCE, HOLD, WINDOW = ((15, 60), (2, 6)), ((60, 240), (8, 24)), ((15, 60), (2, 6)), ((15, 60), (2, 6))
RESET_LOW, SLOT, RECOVERY = ((480, 960), (48, 80)), ((60, 120), (6, 16)), 1


class Device:
    """A slave with a ROM and nine bytes of memory, like a DS18B20. lazy: 0 is the earliest the data sheet
    allows for every time, 1 the latest."""
    def __init__(self, code, lazy=0.5, fast=True, scratch=b"\x50\x05\x4b\x46\x7f\xff\x0c\x10"):
        self.rom = code + bytes([self.check(code)])
        self.lazy, self.can, self.scratch = lazy, fast, bytearray(scratch)
        self.fast, self.speed, self.pull, self.deaf, self.due = False, False, (0, 0), 0, None
        self.program, self.next, self.alarm = None, "off", False

    @staticmethod
    def check(data):
        """The CRC as the shift register of the data sheet: stages 1 to 8, the feedback into 1, 5 and 6."""
        r = [0] * 8
        for bit in (byte >> i & 1 for byte in data for i in range(8)):
            back = bit ^ r[7]
            r = [back, r[0], r[1], r[2], r[3] ^ back, r[4] ^ back, r[5], r[6]]
        return sum(b << 7 - i for i, b in enumerate(r))

    def time(self, pair):
        early, late = pair[self.fast]
        return round((early + self.lazy * (late - early)) * 60)

    def take(self):
        """Eight bits from the master. `yield None` reads a bit, `yield 0` or `yield 1` sends one."""
        value = 0
        for i in range(8): value |= (yield None) << i
        return value

    def life(self):
        """From one reset to the next."""
        command = yield from self.take()
        bits = [byte >> i & 1 for byte in self.rom for i in range(8)]
        if command in (0x3C, 0x69):
            if not self.can: return
            self.fast = True
        if command == 0xF0 or command == 0xEC and self.alarm:
            for bit in bits:
                yield bit
                yield 1 - bit
                if (yield None) != bit: return
        elif command in (0x55, 0x69):
            for bit in bits:
                if (yield None) != bit: return
        elif command == 0x33:
            for bit in bits: yield bit
        elif command not in (0xCC, 0x3C): return
        command = yield from self.take()
        if command == 0x4E:
            for i in (2, 3, 4): self.scratch[i] = yield from self.take()
        elif command == 0xBE:
            for byte in self.scratch + bytes([self.check(self.scratch)]):
                for i in range(8): yield byte >> i & 1

    def go_on(self, *bit):
        try: self.next = self.program.send(*bit) if bit else next(self.program)
        except StopIteration: self.next = "off"

    def fell(self, t):
        self.speed = self.fast                   # a slot keeps the speed that it began with
        if t < self.deaf or self.next == "off": return
        if self.next is None: self.due = t + self.time(WINDOW)
        else:
            if self.next == 0: self.pull = (t, t + self.time(HOLD))
            self.go_on()

    def rose(self, t, low):
        """After a low time of `low` clocks."""
        if low >= RESET_LOW[0][0] * 60: self.fast = False
        elif not self.speed or low < RESET_LOW[1][0] * 60: return
        start = t + self.time(PAUSE)
        self.pull = (start, start + self.time(PRESENCE)); self.deaf = t + RESET_LOW[self.fast][0] * 60
        self.due, self.program = None, self.life()
        self.go_on()

    def sample(self, level): self.due = None; self.go_on(level)


class Line:
    """The wire, its pull-up and the devices. After the last one lets go, the level needs `rise` us.
    `faults` collects what the master did against the data sheets."""
    def __init__(self, *devices, rise=0.2):
        self.devices, self.short, self.faults = devices, False, []
        self.rise, self.level, self.up, self.wake, self.drive = round(rise * 60), 1, 0, 0, None
        self.fell, self.rose, self.pulled, self.ready, self.fast = 0, -9999, None, 0, False

    def __call__(self, t, drive):
        if t < self.wake and drive == self.drive: return self.level
        value, oe = self.drive = drive
        if oe & value & 1: self.faults.append((t, "drives high"))
        if oe & 1 and self.pulled is None: self.start(t)
        elif not oe & 1 and self.pulled is not None: self.stop(t)
        for d in self.devices:
            if d.due == t: d.sample(self.level)
        if oe & 1 or self.short or any(d.pull[0] <= t < d.pull[1] for d in self.devices): self.up = None
        elif self.up is None: self.up = t + self.rise
        level = int(self.up is not None and t >= self.up)
        if level != self.level:
            self.level = level
            if level: self.rose = t
            else: self.fell = t
            for d in self.devices: d.rose(t, t - self.fell) if level else d.fell(t)
        times = [self.up, *(x for d in self.devices for x in (d.due, *d.pull))]
        self.wake = min((x for x in times if x is not None and x > t), default=1 << 60)
        return level

    def hold(self, short):
        """Short the wire to ground, or end that."""
        self.short, self.wake = short, 0

    def start(self, t):
        self.pulled, self.fast = t, any(d.fast for d in self.devices)
        if t < self.ready: self.faults.append((t, "slot too early"))
        if t - self.rose < RECOVERY * 60: self.faults.append((t, "recovery too short"))

    def stop(self, t):
        low, reset, (short, long) = (t - self.pulled) / 60, RESET_LOW[self.fast], SLOT[self.fast]
        if low >= reset[0]:
            self.ready = t + reset[0] * 60
            if low > reset[1] and not (self.fast and low >= RESET_LOW[0][0]):
                self.faults.append((t, f"reset of {low:.1f} us"))
        else:
            self.ready = self.pulled + short * 60
            if not (1 <= low < HOLD[self.fast][0] or short <= low <= long):
                self.faults.append((t, f"low for {low:.1f} us"))
        self.pulled = None
