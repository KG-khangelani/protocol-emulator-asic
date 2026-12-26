"""JTAG host: chip firmware, the controller's side of the queue, and independent TAPs.

Pins of a channel: 0 TCK, 1 TMS, 2 TDO (input), 3 TDI. TCK and TMS sit where SWCLK and
SWDIO are in `swd.py`, as on the common debug connectors. The chip walks through the TAP
states and shifts; the controller queues commands of any length and reads the answers.
TCK rests high and simply waits whenever a queue is empty or full, also inside a scan. Arm's
probe rests high too, but IEEE 1149.1 only promises that a TAP keeps its state with TCK low.

The last byte of a command carries the "last" mark. Bits go low first.

| First byte | Then | Action |
|---|---|---|
| 0x00 RESET | | Eight clocks with TMS high, then to Run-Test/Idle |
| 0x40 CLOCKS | One byte for each step, at least one | Set TMS to bit 0 and TDI to bit 1 and give one clock, or eight with bit 3. With bit 2 also return the pins, read while TCK is high: TDO is bit 2 |
| 0x80 SCAN_DR + r-1 | TDI bytes | From Run-Test/Idle to Shift-DR, shift, and back through Update-DR |
| 0xC0 SCAN_IR + r-1 | TDI bytes | The same for the instruction register |

A scan sends r = 1 to 8 bits of its last byte, the upper ones. With 0x20 added it returns
as many TDO bytes, the last one also filled from the top. Every command returns one record:
the bytes asked for, then its last byte. That is a zero, or the last TDO byte of a scan.
Command 6 does not end a command that has begun. To give one up, use commands 13 and 14
and then RESET, for the TAP stays in the middle of its scan.

From TCK falling at the chip's pin, TDO has low + high - 3 clocks to get back to it: 50 ns
at 10 MHz, 150 ns at 5 MHz, and only 17 ns at 15 MHz.

`Tap` and `Chain` are written from the state table of IEEE 1149.1, and `ArmDap` from the
JTAG-DP rules of ADIv5. They share no code with the firmware.
"""
from experiments.two_channel import swd
from experiments.two_channel.chip import Asm
from experiments.two_channel.swd import OK, DebugPort, Link

TCK, TMS, TDO, TDI = 1, 2, 4, 8
RESET, CLOCKS, SCAN_DR, SCAN_IR, CAPTURE = 0x00, 0x40, 0x80, 0xC0, 0x20


def firmware(low=3, high=3):
    """low, high: clocks per TCK phase, at least 2. TX0 keeps the command, TX1 holds the data."""
    assert low >= 2 and high >= 2
    a, names = Asm(), iter(range(1000))
    out = TCK | TMS | TDI
    pins = "tx=3 rx=2 order=lsb"

    def rise(): a.wait(low - 2); a.set(TCK, TCK, out)

    def cycle(tms): a.set(TCK | TMS, TMS * tms, out); rise(); a.wait(high - 2)

    def repeat(n, body):
        end = f"end{next(names)}"
        a.loop(n, end); body(); a.label(end)

    def bit(tms=0):
        """TDO is taken as late as possible: up to low + high - 3 clocks may pass on its way."""
        a.v1(f"DRIVE {pins} mask={TCK | TMS} value={TMS * tms} payload=TX1")
        rise(); a.v1(f"SAMPLE {pins} delay={high - 2}")

    def filler():
        """A shift step without a clock."""
        a.v1(f"DRIVE {pins} mask=0 value=0 payload=TX1"); a.v1(f"SAMPLE {pins} delay=0")

    a.set(out | TDO, out, out)
    a.label("next"); a.take(0, "next")
    a.match(3, 0x80, "short", 0x80)
    a.match(3, 0x40, "dr", 0x40); cycle(1)
    a.label("dr"); cycle(1); repeat(2, lambda: cycle(0))
    a.label("byte"); a.take(1, "byte"); a.event("took_last", 0, 0, "tail")
    repeat(8, bit)
    a.match(3, CAPTURE, "byte", CAPTURE)
    a.label("full"); a.give("full"); a.goto("byte")

    # One piece of code for each length of the last byte. Fillers go first, so the last
    # real bit is also the eighth step, and only that one raises TMS.
    a.label("tail")
    def choose(bits, n):
        if bits < 0:
            if n < 7: repeat(7 - n, filler)
            if n: repeat(n, bit)
            bit(1); a.goto("exit"); return
        a.match(3, 1 << bits, f"no{bits}{n}", 1 << bits)
        choose(bits - 1, n | 1 << bits)
        a.label(f"no{bits}{n}"); choose(bits - 1, n)
    choose(2, 0)
    a.label("exit"); cycle(1); cycle(0)
    a.match(3, CAPTURE, "done", CAPTURE)
    a.label("answer"); a.give("answer", last=True); a.goto("next")

    a.label("short"); a.match(3, 0x40, "reset", 0x40)
    a.label("step"); a.take(0, "step")
    a.match(3, 1, "tms0", 1); a.set(TCK | TMS, TMS, out); a.goto("tdi")
    a.label("tms0"); a.set(TCK | TMS, 0, out)
    a.label("tdi"); a.match(3, 2, "tdi0", 2); a.set(TDI, TDI, out); a.goto("count")
    a.label("tdi0"); a.set(TDI, 0, out)
    a.label("count"); a.match(3, 8, "one", 8)
    def more(): rise(); a.wait(high - 2); a.set(TCK, 0, out)
    repeat(7, more)
    a.label("one"); rise(); a.wait(high - 2)
    a.match(3, 4, "end", 4)
    a.label("pins"); a.give("pins", "pins")
    a.label("end"); a.event("took_last", 1, 0, "step"); a.goto("done")

    a.label("reset"); repeat(8, lambda: cycle(1)); cycle(0)
    a.label("done"); a.give("done", "value", 0, last=True); a.goto("next")
    return a.build()


# ------------------------------------------------------------- controller side
def value(bits): return sum(b << i for i, b in enumerate(bits))


def scan(kind, n, word, capture=True):
    """The command for a scan of n bits, `word` low bit first."""
    left = -n % 8                          # empty places below the bits of the last byte
    head = word & (1 << (n - 1) // 8 * 8) - 1
    raw = head | word >> (n - 1) // 8 * 8 << (n - 1) // 8 * 8 + left
    return bytes([kind | CAPTURE * capture | 7 - left]) + raw.to_bytes((n + 7) // 8, "little")


def scanned(n, record):
    """TDO bits of a captured scan of n bits, as a number."""
    full = 8 * (len(record) - 1)
    return int.from_bytes(record[:-1], "little") | record[-1] >> (-n % 8) << full


def clocks(steps):
    """Steps of (tms, tdi, return the pins, eight times)."""
    return bytes([CLOCKS] + [m | d << 1 | r << 2 | x << 3 for m, d, r, x in steps])


class Master(Link):
    """Queued scans. results() gives one number for each scan that asked for TDO."""
    longest = float("inf")       # the program takes the bytes as they come

    def __init__(self, port):
        super().__init__(port)
        self.sizes = []

    def send(self, command):
        if len(command) == 1 and command[0] != RESET: raise ValueError("only a RESET has no more bytes")
        super().send(command)

    def reset(self): self.send(bytes([RESET])); self.sizes.append(0)

    def scan(self, kind, n, word, capture=True):
        self.send(scan(kind, n, word, capture)); self.sizes.append(n if capture else 0)

    def ir(self, n, word, capture=False): self.scan(SCAN_IR, n, word, capture)

    def dr(self, n, word=0, capture=True): self.scan(SCAN_DR, n, word, capture)

    def give_up(self): super().give_up(); self.sizes = []

    def results(self):
        records, sizes, self.sizes = self.finish(), self.sizes, []
        assert [len(r) for r in records] == [(n + 7) // 8 or 1 for n in sizes]
        return [scanned(n, r) for n, r in zip(sizes, records) if n]


# ------------------------------------------------ independent TAPs (IEEE 1149.1)
STATES = {     # state: (next with TMS 0, next with TMS 1)
    "Test-Logic-Reset": ("Run-Test/Idle", "Test-Logic-Reset"),
    "Run-Test/Idle": ("Run-Test/Idle", "Select-DR"),
    "Select-DR": ("Capture-DR", "Select-IR"), "Select-IR": ("Capture-IR", "Test-Logic-Reset"),
    **{f"{s}-{r}": (f"{a}-{r}", f"{b}-{r}") for r in ("DR", "IR") for s, a, b in (
        ("Capture", "Shift", "Exit1"), ("Shift", "Shift", "Exit1"), ("Exit1", "Pause", "Update"),
        ("Pause", "Pause", "Exit2"), ("Exit2", "Shift", "Update"))},
    "Update-DR": ("Run-Test/Idle", "Select-DR"), "Update-IR": ("Run-Test/Idle", "Select-DR"),
}


class Tap:
    """One device: a state machine, an instruction register, and a data register for each code.

    registers: {code: (length, capture(), update(value))}. Every other code is BYPASS.
    """
    def __init__(self, idcode, ir_length=4, idcode_ir=0b1110, registers=None):
        self.length, self.first = ir_length, idcode_ir
        self.registers = {idcode_ir: (32, lambda: idcode, lambda v: None), **(registers or {})}
        self.state, self.ir, self.out = "Pause-DR", 0, None       # no defined state after power-up
        self.shift, self.size, self.updates = 0, 1, []

    def rise(self, tms, tdi):
        if self.state == "Capture-DR":
            self.size, capture, _ = self.registers.get(self.ir, (1, lambda: 0, None))
            self.shift = capture()
        elif self.state == "Capture-IR": self.size, self.shift = self.length, 0b01
        elif self.state.startswith("Shift"): self.shift = self.shift >> 1 | tdi << self.size - 1
        self.state = STATES[self.state][tms]
        if self.state == "Test-Logic-Reset": self.ir = self.first

    def fall(self):
        if self.state == "Update-IR": self.ir = self.shift
        if self.state == "Update-DR":
            self.updates.append((self.ir, self.shift))
            if self.ir in self.registers: self.registers[self.ir][2](self.shift)
        self.out = self.shift & 1 if self.state.startswith("Shift") else None


class Chain:
    """Four wires and any number of TAPs, the first one next to TDI. TDO has a pull-up.

    delay: whole clocks from TCK falling at the chip's pin until the new TDO is back there.
    setup, hold, widths: as in `swd.Target`.
    """
    def __init__(self, *taps, delay=0):
        self.taps, self.pipe = taps, [1] * delay
        self.tck, self.log, self.rises = 1, [], []
        self.old, self.changed, self.setup, self.hold, self.faults = None, 0, 999, 999, []
        self.turned, self.widths, self.start = None, [999, 999], None

    def __call__(self, t, drive):
        if self.start is None: self.start = t          # the clock of log[0]
        pins, oe = drive
        if oe and oe & 15 != 11: self.faults.append((t, "drives the wrong pins", oe))
        tck = pins & 1 if oe & 1 else self.tck
        if pins & 10 != self.old:
            self.old, self.changed = pins & 10, t
            if self.rises: self.hold = min(self.hold, t - self.rises[-1])
        if tck != self.tck:
            if self.turned is not None: self.widths[self.tck] = min(self.widths[self.tck], t - self.turned)
            self.turned = t
        if tck and not self.tck:
            self.setup = min(self.setup, t - self.changed); self.rises.append(t)
            bit = pins >> 3 & 1
            for tap in self.taps:
                if isinstance(tap, ArmDap): tap.port.now = t
                bit, before = 1 if tap.out is None else tap.out, bit
                tap.rise(pins >> 1 & 1, before)
        if self.tck and not tck:
            for tap in self.taps: tap.fall()
        self.tck = tck
        out = self.taps[-1].out
        self.pipe.append(1 if out is None else out)
        level = pins & 11 | self.pipe.pop(0) << 2
        self.log.append(level)
        return level


class ArmDap(Tap):
    """An ADIv5 JTAG-DP in front of the same debug port model that `swd.Target` uses."""
    ABORT, DPACC, APACC = 0b1000, 0b1010, 0b1011

    def __init__(self, port=None):
        self.port, self.last, self.waits = port or DebugPort(idcode=0x4BA00477), 0, False
        super().__init__(self.port.idcode, 4, 0b1110, {
            self.DPACC: (35, self.capture, lambda v: self.access(0, v)),
            self.APACC: (35, self.capture, lambda v: self.access(1, v)),
            self.ABORT: (35, lambda: 0, lambda v: self.port.write(0, 0, v >> 3 & 1))})

    def capture(self):
        """The result of the access before with 010, or 001 for WAIT. Then the coming one is ignored."""
        self.waits = self.port.now < self.port.busy
        return 1 if self.waits else self.last << 3 | 2

    def access(self, ap, v):
        read, address, data = v & 1, (v >> 1 & 3) << 2, v >> 3
        if self.waits or ap and self.port.ack(1, read, address) != OK: return
        if ap and read: self.port.read(1, address); self.last = self.port.result
        elif read: self.last = 0 if address == 12 else self.port.read(0, address)
        else:
            if not ap and address == 4: self.port.sticky &= ~data
            self.port.write(ap, address, data)


def demo():
    """SWD on channel A and JTAG on channel B of one chip: python3 -m experiments.two_channel.jtag"""
    target, chain = swd.Target(delay=2), Chain(ArmDap(), Tap(0x16410041, 5, 1))
    probe, master = swd.bench((target, swd.firmware(), swd.Probe), (chain, firmware(), Master))

    def say(what, *values): print(f"{probe.port.t / 60:8.1f} us  {what}", *[f"{v:08X}" for v in values])

    say("SWD: line reset, switch from JTAG, IDCODE", probe.connect())
    probe.power_up(); say("SWD: debug port and system are powered")
    text = b"Two debug probes in one chip."
    data = [int.from_bytes(text[i:i + 4], "little") for i in range(0, len(text), 4)]
    master.reset(); master.dr(64)                        # goes on while SWD writes
    probe.store(0x20000100, data); say("SWD: wrote", *data)
    say("SWD: target memory holds", *target.port.memory[0x40:0x40 + len(data)])
    back = probe.fetch(0x20000100, len(data))
    say("SWD: read back " + repr(b"".join(w.to_bytes(4, "little") for w in back)))
    ids = master.results()[0]
    say("JTAG: IDCODEs of the chain", ids >> 32, ids & 0xFFFFFFFF)
    assert back == data and not target.faults and not chain.faults
    probe.port.close()


if __name__ == "__main__":
    demo()
