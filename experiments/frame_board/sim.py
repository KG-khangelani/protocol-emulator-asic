"""Run the same script on a model: the wrapper and chip in Verilator, the PIO programs in
pio_model.py, both stepped at the 120 MHz system clock.

    python3 -m experiments.frame_board.sim --suite full --out build/frame_board/sim

It writes the same terminal text as a board, so check.py judges both alike.
"""
import argparse
import array
import binascii
import contextlib
import ctypes
import gc
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

from experiments.frame_board import build, pio_model

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def model(chip=None, out=ROOT / "build/frame_board/model"):
    """Compile the image's sources, once per content."""
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=out))
    files = [Path(f).resolve() for f in build.sources(work / "src", chip)] + [HERE / "sim_shim.cpp", HERE / "sim_cells.v"]
    text = "".join(f.read_text() for f in files)
    done = out / hashlib.sha256(text.encode()).hexdigest()[:16]
    if done.exists(): shutil.rmtree(work); return done / "obj/libtop.so"
    r = subprocess.run(["verilator", "--cc", "--build", "-j", "2", "-O3", "--lib-create", "top", "-Wno-fatal", "-Wno-lint",
                        "--pins-inout-enables", "--top-module", "tt_fpga_top", f"-DCHIP={build.CHIP}",
                        "-CFLAGS", "-fPIC -O2", "--Mdir", work / "obj", *files], capture_output=True, text=True)
    if r.returncode: raise SystemExit(r.stdout[-3000:] + r.stderr[-3000:])
    work.rename(done)
    return done / "obj/libtop.so"


class World:
    """All nets between the controller and the FPGA. One call of cycle() is one system clock."""
    def __init__(self, lib):
        self.lib = ctypes.CDLL(str(lib))
        self.lib.top_new.restype = ctypes.c_void_p
        self.lib.top_eval.argtypes = [ctypes.c_void_p] + [ctypes.c_uint] * 6
        self.p = self.lib.top_new()
        self.ui, self.clk, self.rst, self.stage = 0xA7, 0, 1, 0
        self.pull = 0b11000000              # UIO6 and UIO7 have pull-ups on the Raspberry Pi
        self.machines, self.time, self.fights = [], 0, 0
        self.state, self.now, self.sync = None, 0, [0, 0, 0]
        self.settle()

    def settle(self):
        host, oe, clk = self.stage << 7, 0x80, self.clk
        for m in self.machines:
            for pin, on in m.oe.items():
                if not on: continue
                if pin == 16: clk = m.out[pin]
                else: oe |= 1 << (pin - 25); host |= m.out[pin] << (pin - 25)
        key = (self.ui, host, oe, clk, self.rst)
        if key != self.state:
            r = self.lib.top_eval(self.p, self.ui, host, oe, self.pull, clk, self.rst)
            self.state = key
            self.uo, level, self.fpga_oe, fight = r & 255, r >> 8 & 255, r >> 16 & 255, r >> 24
            if fight: self.fights += 1
            self.now = clk << 16 | self.ui << 17 | level << 25

    def cycle(self, n=1):
        for _ in range(n):
            self.time += 1
            seen = self.sync.pop(0); self.sync.append(self.now)
            for m in self.machines:
                if m.active: m.step(seen)
            self.settle()


class Hw:
    """The hw_* functions of on_board.py on a World. CPU work costs a plausible number of clocks."""
    def __init__(self, world, programs):
        self.w, self.prog, self.host = world, programs, None

    def ui(self, v, cost=8): self.w.ui = v; self.w.cycle(cost)

    def tick(self):
        w = self.w
        for level in (1, 0): w.cycle(3); w.clk = level; w.settle()
        w.cycle(3)

    def names(self):
        return {n: getattr(self, n) for n in dir(self) if n.startswith("hw_")} | dict(runs=runs, pause=self.w.cycle)

    def hw_ui(self, v): self.ui(v); self.w.cycle(60)
    def hw_peek(self, v): self.ui(v); self.w.cycle(30); return self.w.uo

    def hw_write(self, sel, byte):
        self.w.stage = 1; self.ui(byte); self.tick(); self.w.stage = 0; self.ui(sel); self.tick()

    def hw_read(self, sel): self.ui(sel); self.tick(); self.tick(); return self.w.uo

    def hw_flush(self, idle, leave):
        self.w.stage = 1; self.ui(idle); self.tick(); self.w.stage = 0; self.ui(leave)
        for _ in range(3): self.tick()

    def machine(self, name, **bases):
        m = pio_model.Machine(self.prog[name], **bases); self.w.machines.append(m); return m

    def hw_run(self, code):
        self.ui(code); self.w.cycle(60)
        self.clock = self.machine("fpga_clock", set_base=16); self.clock.active = True
        self.w.cycle(2000)

    def hw_stop(self):
        w = self.w
        w.machines = [m for m in w.machines if m.p is not self.prog["fpga_clock"]]
        w.clk, w.stage = 0, 1; self.ui(0xA7); w.rst = 0
        for _ in range(4): self.tick()
        w.rst = 1; self.tick(); w.stage = 0; w.cycle(5)

    def hw_usb_open(self):
        self.host = self.machine("usb_host", in_base=30, out_base=30, set_base=30); self.host.exec_set(0x80)
        self.eye = self.machine("sample_two", in_base=30); self.w.cycle(50)

    def hw_usb_close(self):
        self.w.machines = [m for m in self.w.machines if m not in (self.host, self.eye)]; self.host = None

    def feed(self, source, target):
        while source and len(target.tx) < target.tx_depth: target.tx.append(source.pop(0))

    def capture(self, eye, words, cap, source=(), target=None, cpu=None):
        """Run until the capture is full. cpu is a generator that yields clocks to spend."""
        got, source, spend = 0, list(source), 0
        while got < words or cpu:
            self.w.cycle()
            if target: self.feed(source, target)
            while eye.rx and got < words:
                cap[4 * got:4 * got + 4] = eye.rx.popleft().to_bytes(4, "little"); got += 1
            if got == words: eye.active = False
            if cpu:
                if spend: spend -= 1
                else:
                    try: spend = next(cpu)
                    except StopIteration: cpu = None
        assert not eye.lost
        return bool(source)

    def hw_play(self, words, cap):
        h, e = self.host, self.eye
        h.tx.clear(); h.restart(); e.rx.clear(); e.restart(); h.active = e.active = True
        left = self.capture(e, len(cap) // 4, cap, array.array("I", bytes(words)), h)
        h.active = False; h.exec_set(0x80); self.w.cycle(3000)
        return True, left

    def hw_bus_reset(self, ms):
        self.host.exec_set(0); self.host.exec_set(0x83); self.w.cycle(60000)     # 0.5 ms is enough here
        low = self.w.now >> 30 & 3
        self.host.exec_set(2); self.w.cycle(80); self.host.exec_set(0x80); self.w.cycle(12000)
        return [low, self.w.now >> 30 & 3]

    def duplex(self, tx, n_rx, mcu, rx, result):
        """The loop of on_board.duplex(). Each yield is the time of that piece of code."""
        i = rounds = most = 0; least, begin = 99, self.w.time

        def put(v): self.w.ui = v
        while (i < len(tx) or len(rx) < n_rx) and rounds < 30000:       # a board stops after 200000
            yield 10; rounds += 1
            if len(rx) < n_rx:
                put(0x6A); yield 26
                a = self.w.uo; most = max(most, a >> 3); yield 6
                if a >> 3:
                    put(0x70 | mcu.pop); yield 24
                    rx.append(self.w.uo | (a & 6) << 7); yield 8
                    mcu.pop ^= 8; put(0x70 | mcu.pop); yield 48
            if i < len(tx):
                yield 6; put(0x6B); yield 26
                count = self.w.uo >> 3; yield 12
                if i > 8: least = min(least, count)
                if count < 16:
                    v = tx[i]; i += 1
                    if v & 256: mcu.com ^= 16; put(0x41 | mcu.com); yield 54
                    put(0x30 ^ mcu.nib | v & 15); yield 54
                    put(0x20 | mcu.nib | v >> 4 & 15); yield 54
        result[:] = i == len(tx), most, least, rounds, self.w.time - begin

    def hw_pulls(self, up):
        self.w.pull = 0b11000000 | (up & 3) << 4; self.w.state = None; self.w.settle()

    def hw_frames(self, wave, tx, n_rx, mcu, cap, player="wire", rest=0b100):
        self.hw_pulls(rest)
        sm = self.machine(player, in_base=30, out_base=29, set_base=29); eye = self.machine("sample_four", in_base=28)
        sm.active = eye.active = True; result, rx = [], []
        self.capture(eye, len(cap) // 4, cap, array.array("I", bytes(wave)), sm, self.duplex(tx, n_rx, mcu, rx, result))
        self.w.machines = [m for m in self.w.machines if m not in (sm, eye)]
        self.hw_pulls(0 if player == "wire" else rest)
        return rx, result[0], True, *result[1:]

    def hw_serial(self, code, wave, cap, poll):
        w = self.w; self.ui(code)
        eye = self.machine("sample_four", in_base=28); clock = self.machine("fpga_clock", set_base=16)
        sm = None
        if len(wave):
            sm = self.machine("wire", out_base=31); sm.tx.append(0x01010101); sm.active = True
        w.cycle(500); eye.active = clock.active = True

        # The CPU polls while the capture runs; here a poll interrupts the capture loop.
        source, got, words = list(array.array("I", bytes(wave))), 0, len(cap) // 4
        n = 0
        while got < words:
            w.cycle(); n += 1
            if sm and n > 2500: self.feed(source, sm)       # the board starts the wave about 20 us later
            while eye.rx and got < words:
                cap[4 * got:4 * got + 4] = eye.rx.popleft().to_bytes(4, "little"); got += 1
            if n % 3000 == 0: self.hw_peek_now(poll)
        self.hw_peek_now(poll)
        w.machines = [m for m in w.machines if m not in (sm, eye)]

    def hw_peek_now(self, poll):
        """Read registers without spending modelled time: selectors are combinational."""
        ui = self.w.ui
        real = self.space["hw_peek"]
        def quick(v): self.w.ui = v; self.w.settle(); return self.w.uo
        self.space["hw_peek"] = quick
        try: poll()
        finally: self.space["hw_peek"] = real; self.w.ui = ui; self.w.settle()


def runs(cap, samples, bits, out):
    per, mask, n = 8 // bits, (1 << bits) - 1, 0
    values = [b >> bits * k & mask for b in cap for k in range(per)][:samples]
    last, run = values[0], 0
    for v in values + [None]:
        if v == last and run < 256 >> bits: run += 1
        else: out[n] = (run - 1) << bits | last; n += 1; last, run = v, 1
    return n


def programs(folder=None):
    """Assemble the PIO programs from the text of on_board.py, and of a later chip's on_board.py."""
    text = "\n".join((f / "on_board.py").read_text() for f in (HERE, folder) if f)
    fake = types.SimpleNamespace(PIO=pio_model.PIO, asm_pio=pio_model.asm_pio)
    out = {}
    for m in re.finditer(r"^@rp2\.asm_pio\(.*?(?=^@|^PROGRAMS)", text, re.S | re.M):
        space = {"rp2": fake}; exec(m.group(0), space)
        out.update({k: v for k, v in space.items() if isinstance(v, pio_model.Program)})
    return out


def run(suite, lib, hw=Hw):
    world = World(lib); prog = programs(suite.folder); hw = hw(world, prog)
    space = dict(json=json, binascii=binascii, array=array, gc=gc, SCRIPT=suite.steps, **hw.names())
    hw.space = space
    text = io.StringIO()
    with contextlib.redirect_stdout(text):
        for f in (HERE, suite.folder):
            if f: exec(compile((f / "suite.py").read_text(), "suite.py", "exec"), space)
        space["emit"](event="start", simulated=True, pio=[p.code for p in prog.values()])
        hw.hw_stop(); space["run_script"](); hw.hw_stop()
        space["emit"](event="end", simulated=True, fights=world.fights, clocks=world.time)
    return text.getvalue()


def main(plan=None, chip=None, hw=Hw):
    from experiments.frame_board import check, plan as first
    plan = plan or first
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--suite", default="full", choices=plan.SUITES)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(); a.out.mkdir(parents=True, exist_ok=True)
    suite = plan.make(a.suite)
    text = run(suite, model(chip), hw)
    with gzip.open(a.out / "terminal.log.gz", "wt") as f: f.write(text)
    result = check.judge(text, suite)
    (a.out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    print(check.summary(result))
    sys.exit(result["status"] != "PASS")


if __name__ == "__main__":
    main()
