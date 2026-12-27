"""PS/2: the computer's side and the keyboard's side, one program each.

Pins: `clk` and `data`, 0 and 1 unless you name others. Both are only ever pulled
low, so they need pull-ups. The two programs can sit in one chip on the same pins:
channel B's pins 4 and 5 are channel A's 0 and 1.

`host`, the computer's side. Transmit queue: commands. Each one goes out after the
answer to the one before, or after its time-out. Receive queue: a byte without the
mark is a good byte from the device. A marked byte is an error code from ERRORS.
While the receive queue is full, or while the stall flag is set, the clock line is
held low, so the device keeps its bytes. A command goes out in spite of the flag.
The program starts with a low clock, so it never joins in the middle of a byte.

`device`, the keyboard's or mouse's side. Transmit queue: bytes for the computer.
They go out only while the host flag is set. A command clears the flag, so that the
answer can go in front of older bytes: read the command, empty the queue, queue the
answer and what was left, and set the flag again. A byte that the computer cut off
stays in the queue and goes out again, that byte alone. Receive queue: a command, or
a marked 1 for a damaged one, which wants the answer FE. `Keyboard` does all this.

Load a chip that is already on the cable with live loading: load mode drives all pins.

Wire timing, from A. Chapweske, "The PS/2 Mouse/Keyboard Protocol",
https://www.burtonsys.com/ps2_chapweske.htm, and the HDNS-2200 mouse data sheet:
the device makes the clock, 10 to 16.7 kHz, low and high for 30 to 50 us each. Its
data change 5 us or more after a rising edge and 5 to 25 us before a falling one.
It starts only after the clock was high for 50 us. A clock held low before the 11th
pulse means: send this byte again. The computer asks with 100 us of low clock, then
low data. The device has to start 11 pulses within 15 ms and end them within 2 ms:
eight data bits, odd parity, stop, and its acknowledge. The computer changes data up
to 22.5 us after a falling edge. The answer has to come within 20 ms.

Independent: `Bus`, `KeyboardPeer`, `ComputerPeer` and `transfers` are written from
those two texts and share no code with the programs or with `Keyboard`.
"""
from bisect import bisect_right
from collections import deque

from experiments.two_channel.chip import config
from experiments.two_channel.streams import CLOCK, QUIET, Stream

KEEP = config(20, rx_off=1, hold=1)      # a taken byte stays in the queue until the program forgets it
PARITY, FRAME, CUT, NO_CLOCK, STOPPED, REFUSED, NO_ANSWER = range(1, 8)
ERRORS = {PARITY: "wrong parity", FRAME: "wrong start or stop bit", CUT: "the clock stopped inside a byte",
          NO_CLOCK: "nothing took the command", STOPPED: "the clock stopped inside a command",
          REFUSED: "no acknowledge", NO_ANSWER: "no byte within 20 ms after a command"}
DAMAGED = 1


def us(x): return round(x * CLOCK / 1e6)


class Wires(Stream):
    """Both lines are open drain: `pull` drives low, `free` lets go."""
    def __init__(self, clk, data):
        super().__init__(); self.clk, self.data, self.c, self.d = clk, data, 1 << clk, 1 << data

    def pull(self, m): self.set(m, 0, m)
    def free(self, m): self.set(m, 0, 0)

    def bit(self, tx, rx, reg):
        """Put the next bit of TX0 on `tx` and store the level of `rx`. TX1 is FF and only lets go."""
        self.v1(f"SHIFT_STEP tx={tx} rx={rx} order=lsb drive=open_drain payload=TX{reg}")

    def put_parity(self):
        n = len(self.words)
        self.event("parity", 1, 0, f"one{n}"); self.pull(self.d); self.goto(f"put{n}")
        self.label(f"one{n}"); self.free(self.d); self.label(f"put{n}")

    def check_parity(self):
        """f4 goes up if the level of `data` does not make the parity odd."""
        n = len(self.words)
        self.event("parity", 1, 0, f"even{n}"); self.test(self.data, 0, f"bad{n}"); self.goto(f"good{n}")
        self.label(f"even{n}"); self.test(self.data, 1, f"bad{n}"); self.goto(f"good{n}")
        self.label(f"bad{n}"); self.mark([4]); self.label(f"good{n}")


def host(clk=0, data=1):
    """The computer's side. It follows clocks from 7 to 33 kHz with a rise time of up to 8 us, and ignores
    single spikes of up to 3 us on the clock line."""
    a = Wires(clk, data); C, D = a.c, a.d

    def edge(level, to):
        """The next edge of the clock. A spike or a slow edge must not count, so look again 4 us later."""
        for pause in (us(4), 0): a.until(clk, level, to, us(80)); a.w(pause)

    def first_clock(ms, to):
        """Wait up to ms milliseconds for a low clock of more than 4 us, looking every 10 us."""
        name = f"wait{ms}"; a.label(name); a.loop(ms * 100 // 8, name + "over")
        for _ in range(8): a.w(us(10) - 1); a.test(clk, 1, name + "low")
        a.label(name + "over"); a.goto(to)
        a.label(name + "low"); a.w(us(4)); a.test(clk, 0, name)

    def read(to): edge(1, to); edge(0, to); a.w(us(6))
    a.label("drop"); a.pull(C); a.w(us(110))           # a device inside a byte, also at the start, repeats all of it
    a.label("free"); a.free(C | D)
    a.label("rising"); a.until(clk, 1, "stuck"); a.w(us(5)); a.test(clk, 1, "rising")
    a.label("idle"); a.test(clk, 1, "receive"); a.event("tx_any", 0, 0, "send"); a.event("host2", 1, 0, "idle")
    a.pull(C)
    a.label("hold"); a.event("tx_any", 0, 0, "send"); a.event("host2", 0, 0, "hold"); a.goto("free")

    a.label("stuck"); a.take(0, "rising"); a.goto(NO_CLOCK)

    a.label("receive"); a.w(us(4)); a.test(clk, 0, "idle")
    a.label("start"); a.w(us(6)); a.test(data, 0, FRAME)
    a.mark(lower=[4], parity=True)
    a.loop(8, "received"); read(CUT); a.bit(clk, data, 1)
    a.label("received"); a.copy(0); read(CUT); a.check_parity()
    read(CUT); a.test(data, 1, FRAME); a.event("f4", 0, 0, PARITY)
    a.pull(C); a.give(); a.goto("free")              # waits for room, and the device waits too

    a.label("send"); a.pull(C); a.mark(parity=True); a.take(0, "free"); a.w(us(110))
    a.pull(C | D); a.w(us(10)); a.free(C)
    a.until(clk, 1, NO_CLOCK, us(80)); a.w(us(5)); first_clock(15, NO_CLOCK)
    a.loop(8, "sent"); a.bit(data, clk, 0); edge(1, STOPPED); edge(0, STOPPED)
    a.label("sent"); a.put_parity(); edge(1, STOPPED); edge(0, STOPPED)
    a.free(D); read(STOPPED); a.test(data, 0, REFUSED)
    edge(1, STOPPED); a.until(data, 1, STOPPED, us(80))
    first_clock(20, NO_ANSWER); a.goto("start")

    for code in ERRORS:
        a.label(code); a.set(C | D, 0, C); a.give(source="value", value=code, last=True); a.goto("drop")
    return a.build(), QUIET, dict(tx1=0xFF)


def device(clk=0, data=1, khz=12.5):
    """The keyboard's side. khz: 10 to 16.7. A slow rise makes the high half shorter and the low one longer,
    so stay between 10.5 and 16 with real pull-ups. The program looks at the clock line three clocks before it
    pulls it low. A computer that cuts a byte inside these 50 ns, just before the 11th pulse, loses it."""
    a = Wires(clk, data); C, D = a.c, a.d
    half = us(500 / khz); early = half * 2 // 5; late = half - early

    def low(): a.pull(C); a.w(half - 1)
    def still_high(): a.until(clk, 1, "cut", us(3))         # the computer may pull it low at any time

    def high(change):
        """The high half of a clock. The data line moves, or is read, inside it."""
        a.free(C); a.w(late - 2); still_high(); change(); a.w(early - 2); still_high()
    a.label("free"); a.free(C | D)
    a.label("low"); a.until(clk, 1, "low"); a.until(clk, 0, "idle", us(50)); a.goto("low")
    a.label("idle"); a.test(clk, 1, "low"); a.test(data, 1, "request"); a.event("host", 1, 0, "idle")
    a.mark(parity=True); a.take(0, "idle")
    a.pull(D); a.w(early - 2); still_high(); low()
    a.loop(8, "sent"); high(lambda: a.bit(data, clk, 0)); low()
    a.label("sent"); high(a.put_parity); low()
    high(lambda: a.free(D)); low()
    a.frame("tx_commit"); a.goto("free")
    a.label("cut"); a.frame("tx_rewind"); a.goto("free")

    a.label("request"); a.w(us(5)); a.test(data, 0, "low"); a.test(clk, 1, "low")
    a.mark(lower=[4], parity=True)
    a.loop(8, "received"); low(); high(lambda: a.bit(clk, data, 1))
    a.label("received"); a.copy(0); low(); high(a.check_parity)
    a.label("stop"); low(); a.free(C); a.w(late - 2); still_high(); a.test(data, 1, "no_stop")
    a.pull(D); a.w(early - 2); still_high(); low()
    a.free(C); a.w(early); a.free(D)
    a.frame("host_clear"); a.event("f4", 0, 0, "damaged"); a.give(); a.goto("free")
    a.label("damaged"); a.give(source="value", value=DAMAGED, last=True); a.goto("free")
    a.label("no_stop"); a.mark([4]); a.w(early - 2); still_high(); a.goto("stop")      # more clocks until data is high
    return a.build(), KEEP, dict(tx1=0xFF)


class Keyboard:
    """The controller next to `device`: a small part of the IBM command set. It sees bytes only.
    self_test: clocks from the answer to a reset until AA. A real keyboard takes about half a second."""
    FIRST_OF_TWO = 0xED, 0xF3

    def __init__(self, host, port, self_test=us(300)):
        self.host, self.port, self.self_test = host, port, self_test
        self.sent, self.held, self.seen = [], [], 0
        self.first = self.ready_at = None
        self.leds, self.scanning, self.commands = 0, True, []
        host.service[port] = self.serve
        port.command(4)

    def press(self, *codes):
        if self.scanning: self.held += codes

    def push(self, data):
        for b in data: self.port.push(b)
        self.sent += data

    def serve(self):
        new = self.host.got[self.port][self.seen:]; self.seen += len(new)
        for byte, damaged in new:
            n = len(self.sent) - self.port.tx_count()          # these are really out
            self.sent, self.held = self.sent[:n], self.sent[n:] + self.held
            self.port.command(6)
            self.push([0xFE] if damaged else self.answer(byte))
            self.port.command(4)
        if self.ready_at and self.port.t >= self.ready_at: self.push([0xAA]); self.ready_at = None
        if self.held and self.first is None and self.ready_at is None:      # no key inside a command or a self-test
            n = max(0, 32 - self.port.tx_count()); self.push(self.held[:n]); self.held = self.held[n:]
        return bool(new)

    def answer(self, byte):
        self.commands.append(byte)
        first, self.first = self.first, None
        if first and byte < 0xED:
            if first == 0xED: self.leds = byte
            return [0xFA]
        if byte in self.FIRST_OF_TWO: self.first = byte; return [0xFA]
        if byte == 0xFE: return self.sent[-1:]
        if byte == 0xEE: return [0xEE]
        if byte == 0xF2: return [0xFA, 0xAB, 0x83]
        if byte not in (0xF4, 0xF5, 0xF6, 0xFF): return [0xFE]
        self.held, self.scanning = [], byte != 0xF5
        if byte == 0xFF: self.leds, self.ready_at = 0, self.port.t + self.self_test
        return [0xFA]


# ------------------------------------------------------------ independent peers
class Bus:
    """The line model of one channel: two open-drain lines with pull-ups, the chip and any peers.
    rise: clocks from the moment the last one lets go until the line reads high.
    noise(t): lines that a spike turns over for the chip alone, 1 the clock and 2 the data."""
    def __init__(self, *peers, clk=0, data=1, rise=0, noise=None):
        self.pins, self.rise, self.noise = (clk, data), rise, noise
        self.mask = 1 << clk | 1 << data
        self.level = [1, 1]; self.edges = [(0, 1, 1)]          # (clock, clock line, data line) at every change
        self.up_at, self.chip, self.next, self.fault, self.t = [None, None], None, 0, 0, 0
        self.peers = [[p, p.main(), 0] for p in peers]
        for p in peers: p.bus = self

    def __call__(self, t, drive):
        value, oe = drive
        low = oe & self.mask
        if low & value: self.fault += 1                        # a driven high level is a short circuit
        if low != self.chip or t >= self.next: self.update(t, low)
        out = self.level[0] << self.pins[0] | self.level[1] << self.pins[1]
        if self.noise:
            n = self.noise(t); out ^= (n & 1) << self.pins[0] | (n >> 1) << self.pins[1]
        return out

    def update(self, t, low):
        self.t, self.chip = t, low
        moved = True
        while moved:
            moved = False
            for i, pin in enumerate(self.pins):
                held = low >> pin & 1 or any(not p.pull[i] for p, _, _ in self.peers)
                if held: self.up_at[i] = None; want = 0
                elif self.level[i]: want = 1
                else:
                    if self.up_at[i] is None: self.up_at[i] = t + self.rise
                    want = int(t >= self.up_at[i])
                if want: self.up_at[i] = None
                if want != self.level[i]:
                    self.level[i] = want; moved = True
                    if self.edges[-1][0] == t: self.edges.pop()
                    self.edges.append((t, *self.level))
            for peer in self.peers:
                if moved or t >= peer[2]:
                    before = peer[0].pull[:]; peer[2] = t + max(1, next(peer[1]))
                    moved |= before != peer[0].pull
        self.next = min([p[2] for p in self.peers] + [u for u in self.up_at if u] + [t + 60_000])


class Peer:
    """One end of the cable, a process: `yield n` sleeps until a line changes or n clocks have passed."""
    CLK, DATA = 0, 1

    def __init__(self): self.pull = [1, 1]                      # 0 pulls that line low

    def sleep(self, n):
        end = self.bus.t + n
        while self.bus.t < end: yield end - self.bus.t

    def until(self, line, level, n):
        """Wait up to n clocks for a level. True if it came."""
        end = self.bus.t + n
        while self.bus.level[line] != level:
            if self.bus.t >= end: return False
            yield end - self.bus.t
        return True

    def stays(self, line, level, n): return not (yield from self.until(line, 1 - level, n))


class KeyboardPeer(Peer):
    """A device after Chapweske. low, high: clocks of each half. move: when data change in the high half.
    `out` holds the bytes to send, `got` the commands as (byte, good). `answers[command]` follow a command.
    wrong: {name: value}, each used once. parity, stop: for the next byte. stall: (pulses, clocks) stop the clock
    in the next byte or command. deaf, refuse, mute: ignore the next request, its acknowledge, its answer."""
    def __init__(self, khz=12.5, duty=.5, move=.5, answers=None, **wrong):
        super().__init__()
        self.low = round(CLOCK / 1000 / khz * duty); self.high = round(CLOCK / 1000 / khz) - self.low
        self.move = round(self.high * move)
        self.out, self.got, self.cuts, self.wrong = deque(), [], 0, wrong
        self.answers = answers or {}

    def main(self):
        while True:
            if not (yield from self.stays(self.CLK, 1, us(50))): yield from self.until(self.CLK, 1, CLOCK); continue
            if not self.bus.level[self.DATA]:
                if self.wrong.pop("deaf", 0): yield from self.until(self.DATA, 1, CLOCK)
                else: yield from self.receive()
            elif self.out:
                if (yield from self.send(self.out[0])): self.out.popleft()
            else: yield us(20)

    def pulse(self, n):
        """Clock pulse n. False if the line was low before it, or stays low after it and it was not the last one."""
        pulses, clocks = self.wrong.get("stall", (0, 0))
        if n == pulses: del self.wrong["stall"]; yield from self.sleep(clocks)
        if not self.bus.level[self.CLK]: return False
        self.pull[self.CLK] = 0; yield from self.sleep(self.low)
        self.pull[self.CLK] = 1
        return (yield from self.until(self.CLK, 1, self.high * 2 // 3)) or n == 11

    def let_go(self, good):
        self.pull[:] = 1, 1; self.cuts += not good
        return good

    def send(self, byte):
        bits = [byte >> i & 1 for i in range(8)]
        bits = [0, *bits, 1 - sum(bits) % 2 ^ self.wrong.pop("parity", 0), 1 - self.wrong.pop("stop", 0)]
        for n, b in enumerate(bits):
            if n and not (yield from self.stays(self.CLK, 1, self.move)): return self.let_go(False)
            self.pull[self.DATA] = b
            if not (yield from self.stays(self.CLK, 1, self.high - self.move)): return self.let_go(False)
            if not (yield from self.pulse(n + 1)): return self.let_go(False)
        return self.let_go(True)

    def receive(self):
        bits = []
        while len(bits) < 10 or not bits[-1]:                   # without a stop bit the clock goes on
            if not (yield from self.pulse(len(bits) + 1)): return self.let_go(False)
            if not (yield from self.stays(self.CLK, 1, self.high // 2)): return self.let_go(False)
            bits.append(self.bus.level[self.DATA])
            if len(bits) > 9 and bits[-1]: self.pull[self.DATA] = self.wrong.pop("refuse", 0)
            if not (yield from self.stays(self.CLK, 1, self.high - self.high // 2)): return self.let_go(False)
        yield from self.pulse(11); yield from self.sleep(us(10))
        self.let_go(True)
        byte = sum(b << i for i, b in enumerate(bits[:8])); good = sum(bits[:9]) % 2 == 1 and len(bits) == 10
        self.got.append((byte, good))
        answer = self.answers.get(byte, b"\xfa") if good else b"\xfe"
        if not self.wrong.pop("mute", 0): self.out.extendleft(reversed(answer))


class ComputerPeer(Peer):
    """A computer after Chapweske. `todo` holds what to send: (byte, options of `send`). It waits for the answer to
    each. `got` lists good bytes, and (byte, "bad") or (bits, "cut"). `acks` has one word for each command.
    holds: {byte number: (falling edge, delay, length)} holds the clock low, `delay` clocks after an edge of that
    byte, once. Edge 0 is the falling data line in front of the first clock. A byte that is cut before its 11th
    edge does not count."""
    def __init__(self, look=us(15), move=us(5), holds=None):
        super().__init__(); self.look, self.move, self.holds = look, move, holds or {}
        self.todo, self.got, self.acks, self.count = deque(), [], [], 0

    def main(self):
        while True:
            if self.todo:
                byte, options = self.todo.popleft()
                yield from self.send(byte, **options)
                if self.acks[-1] == "abort": continue
                if (yield from self.until(self.CLK, 0, us(20000))): yield from self.receive()
                else: self.got.append((0, "no answer"))
            elif self.holds.get(self.count, (1,))[0] == 0 and not self.bus.level[self.DATA]:
                _, delay, length = self.holds.pop(self.count)
                yield from self.sleep(delay); yield from self.hold(length)
            elif self.bus.level[self.CLK]: yield us(200)
            else: yield from self.receive()

    def hold(self, length):
        self.pull[self.CLK] = 0; yield from self.sleep(length); self.pull[self.CLK] = 1
        yield from self.until(self.CLK, 1, us(100))

    def receive(self):
        """The clock has just fallen for the first time."""
        bits, (edge, delay, length) = [], self.holds.get(self.count, (99, 0, 0))
        for n in range(1, 12):
            yield from self.sleep(min(self.look, delay) if n == edge else self.look)
            bits.append(self.bus.level[self.DATA])
            if n == edge: yield from self.sleep(max(0, delay - self.look)); break
            if n == 11: break
            up = yield from self.until(self.CLK, 1, us(100)); down = yield from self.until(self.CLK, 0, us(100))
            if not up or not down: self.got.append((len(bits), "cut")); return
        if n == edge: del self.holds[self.count]
        if n == 11:
            byte = sum(b << i for i, b in enumerate(bits[1:9])); good = not bits[0] and sum(bits[1:10]) % 2 and bits[10]
            self.got.append(byte if good else (byte, "bad")); self.count += 1
        if n == edge: yield from self.hold(length)
        else: yield from self.until(self.CLK, 1, us(100))

    def send(self, byte, flip=0, stop_low=0, abort=None, ask=us(100)):
        """flip: send the wrong parity. stop_low: keep the stop bit low for so many more clocks. abort: after that
        many falling edges hold the clock low and give up."""
        self.pull[self.CLK] = 0; yield from self.sleep(ask)
        self.pull[self.DATA] = 0; yield from self.sleep(us(2)); self.pull[self.CLK] = 1
        yield from self.until(self.CLK, 1, us(100))
        bits = [byte >> i & 1 for i in range(8)]
        bits += [1 - sum(bits) % 2 ^ flip] + [0] * stop_low + [1]
        for n, b in enumerate(bits):
            if not (yield from self.until(self.CLK, 0, us(100 if n else 15000))): self.acks.append("no clock"); break
            if n + 1 == abort:
                self.pull[self.DATA] = 1; yield from self.hold(us(120)); self.acks.append("abort"); return
            yield from self.sleep(self.move); self.pull[self.DATA] = b
            yield from self.until(self.CLK, 1, us(100))
        else:
            taken = yield from self.until(self.CLK, 0, us(100))
            self.acks.append("ok" if taken and not self.bus.level[self.DATA] else "refused")
            yield from self.until(self.CLK, 1, us(100)); yield from self.until(self.DATA, 1, us(100))
        self.pull[:] = 1, 1


# Limits in microseconds, from the two texts named above
LIMITS = dict(low=(30, 50), high=(30, 50), setup=(5, 25), after=(5, 45), idle=(50, 1e9), ask=(100, 1e9),
              first=(0, 15000), whole=(0, 2000), move=(0, 22.5), answer=(0, 20000))


def transfers(edges):
    """What is on the wires: a list of (kind, value), and the shortest and longest of each time in LIMITS.
    kind and value: "byte", (byte, parity is odd, stop bit). "command", (byte, parity is odd, stop bit, acknowledged).
    "part", number of clock pulses of a byte or command that was cut. "hold", None: a low clock without a request."""
    times, out, seen = [e[0] for e in edges], [], {}
    falls = [b[0] for a, b in zip(edges, edges[1:]) if a[1] > b[1]]
    rises = [b[0] for a, b in zip(edges, edges[1:]) if a[1] < b[1]]
    moves = [b[0] for a, b in zip(edges, edges[1:]) if a[2] != b[2]]
    falls = falls[:len(rises)]
    short = [r - f < us(60) for f, r in zip(falls, rises)]

    def data(t): return edges[bisect_right(times, t) - 1][2]
    def before(t): return moves[bisect_right(moves, t) - 1] if moves and moves[0] <= t else 0

    def note(name, clocks):
        lo, hi = seen.get(name, (1e9, 0)); seen[name] = min(lo, clocks * 1e6 / CLOCK), max(hi, clocks * 1e6 / CLOCK)

    def value(bits): return (sum(b << i for i, b in enumerate(bits[:8])), sum(bits[:9]) % 2 == 1, *bits[9:])

    def run(i, last_too):
        """How many of the next 11 pulses are there. The computer may hold the last one of a byte."""
        n = 0
        while n < 11 and i + n < len(falls) and (short[i + n] or n == 10 and last_too): n += 1
        for k in range(i, i + n):
            if short[k]: note("low", rises[k] - falls[k])
            if k > i: note("high", falls[k] - rises[k - 1])
        return n
    i = 0
    while i < len(falls):
        f, r = falls[i], rises[i]
        if short[i]:
            n = run(i, True)
            if i: note("idle", before(f) - rises[i - 1])
            if out and out[-1][0] == "command": note("answer", f - rises[i - 1])
            for k in range(i, i + n):
                moved, rise = before(falls[k]), rises[k - 1] if k else 0
                if moved > rise: note("setup", falls[k] - moved)
                if moved > rise and k > i: note("after", moved - rise)
            out.append(("byte", value([data(t) for t in falls[i + 1:i + 11]])) if n == 11 else ("part", n))
            i += n - (n == 11 and not short[i + 10])
        elif data(r): out.append(("hold", None)); i += 1
        else:
            note("ask", before(r) - f); n = run(i + 1, False); i += 1
            if n: note("first", falls[i] - f)
            if n < 11: out.append(("part", n)); i += n; continue
            for k in range(i, i + 10):
                if falls[k] < before(rises[k]): note("move", before(rises[k]) - falls[k])
            note("whole", rises[i + 10] - falls[i])
            out.append(("command", (*value([data(t + 60) for t in rises[i:i + 10]]), not data(falls[i + 10])))); i += 11
    return out, seen


def outside(seen):
    """The times that break the published limits, which are rounded: 16.7 kHz is not quite 2 x 30 us."""
    return {n: v for n, v in seen.items() if v[0] < LIMITS[n][0] - .1 or v[1] > LIMITS[n][1] + .1}
