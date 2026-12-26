"""A small RP2350 PIO: enough of the assembler and the state machine for on_board.py.

Written from the instruction set in the RP2350 datasheet, chapter 11. The board returns
the words its own assembler made, and check.py requires them to equal these.
"""
from collections import deque

SRC_IN = dict(pins=0, x=1, y=2, null=3, isr=6, osr=7)
DST_OUT = dict(pins=0, x=1, y=2, null=3, pindirs=4, pc=5, isr=6)
DST_MOV = dict(pins=0, x=1, y=2, pindirs=3, pc=5, isr=6, osr=7)
SRC_MOV = dict(pins=0, x=1, y=2, null=3, status=5, isr=6, osr=7)
DST_SET = dict(pins=0, x=1, y=2, pindirs=4)
COND = dict(always=0, not_x=1, x_dec=2, not_y=3, y_dec=4, x_not_y=5, pin=6, not_osre=7)


class PIO:
    IN_LOW, IN_HIGH, OUT_LOW, OUT_HIGH = 0, 1, 2, 3
    SHIFT_LEFT, SHIFT_RIGHT = 0, 1
    JOIN_NONE, JOIN_TX, JOIN_RX = 0, 1, 2


class _Word:
    def __init__(self, asm): self.asm = asm
    def __getitem__(self, delay):
        assert 0 <= delay < 32
        self.asm.words[-1] = (self.asm.words[-1][0] | delay << 8, self.asm.words[-1][1])
        return self


class Program:
    def __init__(self, f, options):
        self.words, labels, self.wrap = [], {}, [0, None]
        self.options = options

        def emit(word, target=None):
            self.words.append((word, target)); return _Word(self)
        env = dict(
            label=lambda n: labels.__setitem__(n, len(self.words)),
            wrap_target=lambda: self.wrap.__setitem__(0, len(self.words)),
            wrap=lambda: self.wrap.__setitem__(1, len(self.words) - 1),
            jmp=lambda c, t=None: emit(COND[c if t is not None else "always"] << 5, t if t is not None else c),
            wait=lambda pol, src, i: emit(0x2000 | pol << 7 | dict(gpio=0, pin=1)[src] << 5 | i),
            in_=lambda src, n: emit(0x4000 | SRC_IN[src] << 5 | n & 31),
            out=lambda dst, n: emit(0x6000 | DST_OUT[dst] << 5 | n & 31),
            mov=lambda dst, src: emit(0xA000 | DST_MOV[dst] << 5 | SRC_MOV[src]),
            set=lambda dst, v: emit(0xE000 | DST_SET[dst] << 5 | v),
            nop=lambda: emit(0xA042),
            pins="pins", pindirs="pindirs", x="x", y="y", null="null", isr="isr", osr="osr",
            gpio="gpio", pin="pin", not_x="not_x", x_dec="x_dec", not_y="not_y", y_dec="y_dec")
        type(f)(f.__code__, env)()
        self.code = [w if t is None else w | labels[t] for w, t in self.words]
        if self.wrap[1] is None: self.wrap[1] = len(self.code) - 1
        assert len(self.code) <= 32


def asm_pio(**options):
    return lambda f: Program(f, options)


class Machine:
    """One state machine at the system clock. `gpio` gives the synchronized pin levels."""
    def __init__(self, program, in_base=0, out_base=0, set_base=0):
        self.p, o = program, program.options
        self.in_base, self.out_base, self.set_base = in_base, out_base, set_base
        self.autopull, self.pull = o.get("autopull", False), o.get("pull_thresh", 32)
        self.autopush, self.push = o.get("autopush", False), o.get("push_thresh", 32)
        self.in_right = o.get("in_shiftdir", 0); self.out_right = o.get("out_shiftdir", 0)
        self.n_out = len(o["out_init"]) if isinstance(o.get("out_init"), tuple) else 1
        self.n_set = len(o["set_init"]) if isinstance(o.get("set_init"), tuple) else 1
        join = o.get("fifo_join", 0)
        self.rx_depth, self.tx_depth = (8 if join == 2 else 4), (8 if join == 1 else 4)
        self.tx, self.rx, self.out, self.oe = deque(), deque(), {}, {}
        for base, key in ((out_base, "out_init"), (set_base, "set_init")):
            v = o.get(key)
            for i, s in enumerate(v if isinstance(v, tuple) else () if v is None else (v,)):
                self.out[base + i], self.oe[base + i] = s & 1, s >> 1
        self.active, self.lost = False, 0
        self.restart()

    def restart(self):
        self.pc = self.delay = self.x = self.y = self.isr = self.osr = 0
        self.isr_n, self.osr_n = 0, 32

    def step(self, gpio):
        if self.delay: self.delay -= 1; return
        w = self.p.code[self.pc]
        op, arg, delay = w >> 13, w & 255, w >> 8 & 31
        nxt = self.p.wrap[0] if self.pc == self.p.wrap[1] else self.pc + 1
        if op == 0:
            c, take = arg >> 5, True
            if c == 1: take = self.x == 0
            elif c == 2: take = self.x != 0; self.x = (self.x - 1) & 0xFFFFFFFF
            elif c == 3: take = self.y == 0
            elif c == 4: take = self.y != 0; self.y = (self.y - 1) & 0xFFFFFFFF
            else: assert c == 0
            if take: nxt = arg & 31
        elif op == 1:
            n = arg & 31
            if arg >> 5 & 3 == 1: n += self.in_base
            if gpio >> n & 1 != arg >> 7: return
        elif op == 2:
            n, src = (arg & 31) or 32, arg >> 5
            v = dict([(0, gpio >> self.in_base), (1, self.x), (2, self.y), (3, 0), (6, self.isr), (7, self.osr)])[src] & ((1 << n) - 1)
            if self.autopush and self.isr_n + n >= self.push and len(self.rx) >= self.rx_depth:
                self.lost += 1; return
            if self.in_right: self.isr = (self.isr | v << 32) >> n
            else: self.isr = (self.isr << n | v) & 0xFFFFFFFF
            self.isr_n = min(32, self.isr_n + n)
            if self.autopush and self.isr_n >= self.push:
                self.rx.append(self.isr); self.isr = self.isr_n = 0
        elif op == 3:
            n, dst = (arg & 31) or 32, arg >> 5
            if self.autopull and self.osr_n >= self.pull:
                if self.tx: self.osr, self.osr_n = self.tx.popleft(), 0
                return                              # the refill takes this cycle
            assert self.out_right
            v, self.osr, self.osr_n = self.osr & ((1 << n) - 1), self.osr >> n, self.osr_n + n
            if dst == 0:
                for i in range(self.n_out): self.out[self.out_base + i] = v >> i & 1
            elif dst == 1: self.x = v
            elif dst == 2: self.y = v
            elif dst == 4:
                for i in range(self.n_out): self.oe[self.out_base + i] = v >> i & 1
            else: assert dst == 3
        elif op == 5:
            dst, src = arg >> 5, arg & 7
            assert arg >> 3 & 3 == 0
            v = {0: gpio >> self.in_base, 1: self.x, 2: self.y, 3: 0, 6: self.isr, 7: self.osr}[src] & 0xFFFFFFFF
            if dst == 0:
                for i in range(self.n_out): self.out[self.out_base + i] = v >> i & 1
            elif dst == 1: self.x = v
            elif dst == 2: self.y = v
            elif dst == 6: self.isr, self.isr_n = v, 0
            elif dst == 7: self.osr, self.osr_n = v, 0
            else: raise AssertionError
        elif op == 7:
            self.exec_set(arg)
        else: raise AssertionError("instruction not modelled")
        # An empty output shift register refills at the end of any cycle when data is there.
        if self.autopull and self.osr_n >= self.pull and self.tx:
            self.osr, self.osr_n = self.tx.popleft(), 0
        self.pc, self.delay = nxt, delay

    def exec_set(self, arg):
        dst, v = arg >> 5, arg & 31
        if dst == 1: self.x = v
        elif dst == 2: self.y = v
        else:
            d = self.out if dst == 0 else self.oe
            for i in range(self.n_set): d[self.set_base + i] = v >> i & 1
