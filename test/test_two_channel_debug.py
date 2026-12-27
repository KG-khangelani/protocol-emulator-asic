"""SWD and JTAG hosts on the two-channel candidate. Needs Verilator.

Judges: the target models in swd.py and jtag.py, written from the standards; Arm's own
CMSIS-DAP probe code, which first checks those models and then has to make the same bits
as the chip; the OpenCores TAP in Verilog; and sigrok's decoders. Third-party files are
downloaded into build/third_party/. Tests that need them are skipped without a network.
"""
import ctypes
import hashlib
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel import jtag, swd  # noqa: E402
from experiments.two_channel.swd import (AP, CONNECT, CTRL, DP, DRW, FAULT, IDR, LINE_RESET, NO_ACK, OK, RAW, RDBUFF,  # noqa: E402
                                         RESUME, SELECT, SKIPPED, TAR, WAIT, DebugPort, Probe, SwdError, Target)

BASE = 0x20000000
ARM = "https://raw.githubusercontent.com/ARM-software/CMSIS_5/5.9.0/CMSIS/DAP/Firmware/"
ARM_FILES = {
    "Source/SW_DP.c": "13f6a1deb70f042d5ea7e4a223f6e204db26b43f0cec5e1521149364695af480",
    "Source/JTAG_DP.c": "245efe319ea4acda024b14a386e7872746c2999c1f2d518364d4f7a5565669d1",
    "Include/DAP.h": "e9556557a11310a9603a3fea3873d6ab2ea7397a5c44de61881acbf047683fe0",
}
TAP = ("https://codeload.github.com/freecores/jtag/tar.gz/1a0d7572ddbde137c3c7d0a80928f8894c3e6d7d",
       "42d1eee8a6cc0cff92b992b875bcb11654bb077bdcbc079d6c34776c2d70dbaa")


def third_party():
    try:
        from experiments.two_channel import third_party as t
        t.fetch("sigrok")
    except OSError as e: raise unittest.SkipTest(f"no download: {e}")
    return t


def compiled(name, files, command):
    """Build a shared library once per content. files: {name: text}. command(folder) gives the arguments."""
    done = ROOT / "build" / name / hashlib.sha256("".join(files.values()).encode()).hexdigest()[:16]
    if not done.exists():
        done.parent.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=done.parent))
        for n, text in files.items(): (work / n).write_text(text)
        subprocess.run(command(work), check=True, capture_output=True)
        try: work.rename(done)
        except OSError: shutil.rmtree(work)        # another caller finished first
    return done


# ---------------------------------------------- Arm's CMSIS-DAP probe code, with its pins on a line model
PINS_H = """
#include <stdint.h>
#define __CC_ARM
#define __STATIC_FORCEINLINE static inline
#define DAP_SWD 1
#define DAP_JTAG 1
#define DAP_JTAG_DEV_CNT 4
extern uint32_t out, oe, (*line)(uint32_t, uint32_t);
static inline uint32_t pin(uint32_t mask, uint32_t on) { out = on ? out | mask : out & ~mask; return line(out, oe); }
static inline void PIN_SWCLK_TCK_SET(void) { pin(1, 1); }
static inline void PIN_SWCLK_TCK_CLR(void) { pin(1, 0); }
static inline void PIN_SWDIO_TMS_SET(void) { pin(2, 1); }
static inline void PIN_SWDIO_TMS_CLR(void) { pin(2, 0); }
static inline void PIN_SWDIO_OUT(uint32_t bit) { pin(2, bit & 1); }
static inline uint32_t PIN_SWDIO_IN(void) { return line(out, oe) >> 1 & 1; }
static inline void PIN_SWDIO_OUT_ENABLE(void) { oe |= 2; line(out, oe); }
static inline void PIN_SWDIO_OUT_DISABLE(void) { oe &= ~2u; line(out, oe); }
static inline void PIN_TDI_OUT(uint32_t bit) { pin(8, bit & 1); }
static inline uint32_t PIN_TDO_IN(void) { return line(out, oe) >> 2 & 1; }
static inline uint32_t TIMESTAMP_GET(void) { return 0; }
"""
SETUP_C = """
#include "DAP_config.h"
#include "DAP.h"
DAP_Data_t DAP_Data;
uint32_t out = 3, oe = 3, (*line)(uint32_t, uint32_t);
void setup(uint32_t (*f)(uint32_t, uint32_t), uint32_t pins, uint32_t ir_length) {
  line = f; oe = pins; DAP_Data.fast_clock = 1; DAP_Data.clock_delay = 1;
  DAP_Data.swd_conf.turnaround = 1;
  DAP_Data.jtag_dev.count = 1; DAP_Data.jtag_dev.ir_length[0] = ir_length;
}
"""


class ArmProbe:
    """The reference host. One call of the line model for every change of a pin."""
    def __init__(self, line, jtag=False):
        try: got = [third_party().fetch(Path(n).name, ARM + n, h).read_text() for n, h in ARM_FILES.items()]
        except OSError as e: raise unittest.SkipTest(f"no download: {e}")
        files = dict(zip(("SW_DP.c", "JTAG_DP.c", "DAP.h"), got))
        files.update({"DAP_config.h": PINS_H, "cmsis_compiler.h": "", "setup.c": SETUP_C})
        folder = compiled("arm_probe", files, lambda w: ["gcc", "-O1", "-shared", "-fPIC", "-o", str(w / "probe.so")] +
                          [str(w / n) for n in ("SW_DP.c", "JTAG_DP.c", "setup.c")])
        # A private copy, because the library keeps its pins in global variables.
        with tempfile.NamedTemporaryFile(suffix=".so") as f:
            f.write((folder / "probe.so").read_bytes()); f.flush()
            self.lib = ctypes.CDLL(f.name)
        self.t = 0

        def tick(value, oe):
            self.t += 1
            return line(self.t, (value, oe))
        self.keep = ctypes.CFUNCTYPE(ctypes.c_uint, ctypes.c_uint, ctypes.c_uint)(tick)
        self.lib.setup(self.keep, 11 if jtag else 3, 4)

    def switch(self):
        for n, data in ((51, b"\xff" * 7), (16, b"\x9e\xe7"), (51, b"\xff" * 7), (8, b"\0")):
            self.lib.SWJ_Sequence(n, data)

    def transfer(self, ap, read, address, value=0, call="SWD_Transfer"):
        word = ctypes.c_uint32(value)
        ack = getattr(self.lib, call)(ap | read << 1 | (address >> 2) << 2, ctypes.byref(word))
        return ack & 0xFF, word.value


# ------------------------------------------------------------- the OpenCores TAP, as it is
TAP_CPP = """
#include "Vtap_top.h"
#include "verilated.h"
double sc_time_stamp() { return 0; }
extern "C" {
void* tap_new() {
  auto* t = new Vtap_top; t->tck_pad_i = 1; t->trst_pad_i = 0; t->eval();
  t->trst_pad_i = 1; t->eval(); t->trst_pad_i = 0; t->eval(); return t;
}
unsigned tap_pins(void* p, unsigned pins) {      // TDO, or its pull-up
  auto* t = static_cast<Vtap_top*>(p);
  t->tms_pad_i = pins >> 1 & 1; t->tdi_pad_i = pins >> 3 & 1; t->eval();
  t->tck_pad_i = pins & 1; t->eval();
  return t->tdo_padoe_o ? t->tdo_pad_o : 1;
}
}
"""


class RealTap:
    """Third-party Verilog behind the same four wires as `jtag.Chain`."""
    IDCODE = 0x149511C3

    def __init__(self, delay=0):
        try: rtl = third_party().fetch("jtag", *TAP) / "tap/rtl/verilog"
        except OSError as e: raise unittest.SkipTest(f"no download: {e}")
        files = {n: (rtl / n).read_text(errors="replace") for n in ("tap_top.v", "tap_defines.v")}
        files.update({"timescale.v": "`timescale 1ns/1ns\n", "tap.cpp": TAP_CPP})
        folder = compiled("jtag_tap", files, lambda w: [
            "verilator", "--cc", "--build", "-j", "2", "--no-timing", "--lib-create", "tap", "-Wno-fatal", "-Wno-lint",
            "-Wno-style", "--top-module", "tap_top", f"-I{w}", "-CFLAGS", "-fPIC -O2", "--Mdir", str(w / "obj"),
            str(w / "tap_top.v"), str(w / "tap.cpp")])
        self.lib = ctypes.CDLL(str(folder / "obj/libtap.so"))
        self.lib.tap_new.restype = ctypes.c_void_p
        self.lib.tap_pins.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.p, self.pipe, self.log = self.lib.tap_new(), [1] * delay, []

    def __call__(self, t, drive):
        self.pipe.append(self.lib.tap_pins(self.p, drive[0] if drive[1] else 11))
        level = drive[0] & 11 | self.pipe.pop(0) << 2
        self.log.append(level)
        return level


def one(channel, job): return swd.bench(*((None, job) if channel else (job, None)))[0]


def wires(log, **pins): return {n: bytes(x >> p & 1 for x in log) for n, p in pins.items()}


def words(rng, n): return [rng.getrandbits(32) for _ in range(n)]


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Swd(unittest.TestCase):
    def start(self, target=None, channel=0, connect=True, **kw):
        t = target or Target()
        p = one(channel, (t, swd.firmware(**kw), Probe))
        self.addCleanup(p.port.close)
        half = kw.get("low", 3)                            # on every path no clock phase may be shorter
        self.addCleanup(lambda: self.assertGreaterEqual(min(t.widths), half))
        if connect: self.assertEqual(p.connect(), t.port.idcode)
        return p, t

    def session(self, channel, half, delay, n=80):
        """Connect, power up, write memory and read it back, with the slowest answers this speed allows."""
        rng = random.Random(f"{channel}{half}")
        p, t = self.start(Target(DebugPort(power_delay=900), delay), channel, low=half, high=half)
        p.power_up()
        data = words(rng, n)
        p.store(BASE + 0x3F0, data)                        # crosses the 1 KiB limit of the address counter
        self.assertEqual(t.port.memory[0xFC:0xFC + n], data)
        self.assertEqual(p.fetch(BASE + 0x3F0, n), data)
        self.assertEqual(t.faults, [])
        for _ in range(100 * half): p.port.tick()
        self.assertEqual((t.widths, min(t.setup, t.hold)), ([half, half], half))

    def test_15_mhz(self):
        for ch in (0, 1): self.session(ch, 2, 2)

    def test_10_mhz(self):
        for ch in (0, 1): self.session(ch, 3, 5)

    def test_5_mhz(self):
        for ch in (0, 1): self.session(ch, 6, 11)

    def test_1_mhz(self):
        for ch in (0, 1): self.session(ch, 30, 59, 6)

    def test_100_khz(self): self.session(0, 300, 599, 1)

    def test_transfers_follow_each_other_without_a_gap(self):
        p, t = self.start(); p.power_up(); p.setup(BASE)
        for w in range(40): p.write(AP, DRW, w)
        for _ in range(40): p.read(DP, RDBUFF)
        a, at = len(t.starts), p.port.t
        p.results()
        steps = {y - x for x, y in zip(t.starts[a + 2:], t.starts[a + 3:])}
        self.assertEqual(steps, {46})
        self.assertLess(p.port.t - at, 82 * 330)            # 276 clocks of bits, the rest is overhead

    def test_idle_cycles_then_rest(self):
        p, t = self.start()
        for _ in range(3000): p.port.tick()
        n = len(t.rises)
        for _ in range(3000): p.port.tick()
        self.assertEqual(len(t.rises), n)
        self.assertEqual(t.wire[t.starts[-1] + 46:], [(0, True)] * 8)

    def test_sigrok_reads_the_same(self):
        s = third_party(); rng = random.Random(4)
        for ch in (0, 1):
            p, t = self.start(channel=ch); p.power_up()
            p.store(BASE, words(rng, 12)); p.fetch(BASE, 12)
            r = s.decode("swd", 60e6, wires(t.log, swclk=0, swdio=1))
            got = [(kind[3].lower(), int(kind[:2] == "AP"), *data[:2]) for _, _, (kind, data) in r.python["swd"]
                   if kind != "LINE_RESET" and data[2] == "OK"]
            self.assertEqual(got, t.port.done)
            self.assertEqual(r.texts("swd", "parity"), [])
            self.assertIn("RESET", r.texts("swd", "reset")[0])

    def test_sigrok_sees_the_switch_sequence(self):
        s = third_party(); p, t = self.start()
        r = s.decode("swd", 60e6, wires(t.log, swclk=0, swdio=1))
        self.assertEqual(r.texts("swd", "enable"), ["JTAG->SWD"])
        self.assertEqual(t.resets, 1)

    # ---- WAIT, FAULT, no answer
    def test_wait_is_retried_in_the_chip(self):
        rng = random.Random(8); p, t = self.start(); p.power_up(); p.setup(BASE); p.results()
        data = words(rng, 40); before = len(t.starts)
        plan = [rng.choice((0, 0, 1, 3, 15)) for _ in data]
        for n in plan: t.port.answers += [WAIT] * n + [None]
        for w in data: p.write(AP, DRW, w)
        self.assertEqual(p.results(), [])
        self.assertEqual(t.port.memory[:40], data)
        self.assertEqual(len(t.starts) - before, sum(plan) + 40)
        for n in range(16): t.port.answers += [WAIT] * n + [None]; p.read(DP, RDBUFF)
        t.port.result = 0x89ABCDEF
        self.assertEqual((p.results(), t.faults), ([0x89ABCDEF] * 16, []))

    def test_slow_memory(self):
        """Every access keeps the port busy for 20 us, which is up to 14 requests that get WAIT."""
        rng = random.Random(9); p, t = self.start(Target(DebugPort(latency=1200))); p.power_up()
        data = words(rng, 10); p.store(BASE, data)
        self.assertEqual(p.fetch(BASE, 10), data)
        self.assertGreater(len(t.starts), 60)

    def test_tries_run_out_and_the_rest_is_skipped(self):
        for tries in (1, 2, 8, 16):
            p, t = self.start(tries=tries, pause=50 if tries == 16 else 0); p.power_up(); p.setup(BASE); p.results()
            t.port.answers += [WAIT] * 100; before = len(t.starts)
            p.write(AP, DRW, 5); p.read(DP, RDBUFF); p.write(AP, DRW, 6); p.send([LINE_RESET]); p.send([RAW, 1, 2, 3])
            self.assertEqual([r[-1] for r in p.finish()], [WAIT] + [SKIPPED] * 4)
            self.assertEqual(len(t.starts) - before, tries)
            t.port.answers.clear(); p.send([RESUME]); p.write(AP, DRW, 7)
            self.assertEqual((p.results(), t.port.memory[:2]), ([], [7, 0]))

    def test_fault_stops_the_batch(self):
        p, t = self.start(); p.power_up()
        with self.assertRaises(SwdError) as e: p.store(BASE + 0xFF8, [1, 2, 3, 4])     # the memory ends after two
        self.assertEqual(e.exception.status, FAULT)
        self.assertEqual(p.recover() & 0xFF, DebugPort.STICKYERR)
        p.store(BASE + 0x10, [5]); self.assertEqual(p.fetch(BASE + 0x10, 1), [5])
        self.assertEqual((t.port.memory[-2:], t.faults), ([1, 2], []))

    def test_no_target(self):
        t = Target(); t.rise = lambda bit, driven: None
        p, _ = self.start(t, connect=False)
        with self.assertRaises(SwdError) as e: p.connect()
        self.assertEqual(e.exception.status, NO_ACK)
        free = [driven for _, driven in t.wire].count(False)
        self.assertGreaterEqual(free, 1 + 3 + 33 + 1)       # off the line for a whole data phase

    def test_every_acknowledge_pattern(self):
        for read in (0, 1):
            for pattern in (WAIT, 3, FAULT, 5, 6):          # OK is everywhere else; 0 and 7 are in other tests
                p, t = self.start(tries=1 if pattern == WAIT else 16); t.port.answers.append(pattern)
                p.read(DP, RDBUFF) if read else p.write(DP, SELECT, 0)
                self.assertEqual(p.finish(), [bytes([pattern if pattern in (WAIT, FAULT) else NO_ACK])], pattern)
                self.assertEqual(p.connect(LINE_RESET), t.port.idcode)

    def test_target_still_in_jtag_mode(self):
        p, t = self.start(connect=False)
        with self.assertRaises(SwdError) as e: p.connect(LINE_RESET)
        self.assertEqual((e.exception.status, t.jtag), (NO_ACK, True))
        self.assertEqual(p.connect(), t.port.idcode)

    def test_one_wrong_bit_anywhere(self):
        """Invert SWDIO at each of the 46 clocks of a write and of a read. The chip never reports wrong data
        as good, the target never stores wrong data, and a line reset always brings the link back."""
        p, t = self.start(); p.power_up(); p.setup(BASE)
        # Request and acknowledge. Turnaround does not matter. Read data. The next transfer tells about written data.
        want = {1: [NO_ACK] * 8 + [OK] + [NO_ACK] * 3 + [swd.BAD_PARITY] * 33 + [OK], 0: [NO_ACK] * 8 + [OK] + [NO_ACK] * 3 + [OK] * 34}
        for read, value in (0, 0x5AA5C33C), (1, 0x5AA5C33C), (1, 0x5AA5C33D):            # both parities
            t.port.memory[0] = value
            for k in range(46):
                p.send([RESUME]); p.write(AP, TAR, BASE); p.read(AP, DRW); p.results()
                for _ in range(300): p.port.tick()                  # let the idle cycles pass
                t.flips = {len(t.rises) + k}
                self.assertEqual(t.wire[-1], (0, True))
                if read: p.read(DP, RDBUFF)
                else: p.write(AP, TAR, BASE + 0x40)
                r, = p.finish(); status = r[-1]; t.flips = set()
                self.assertEqual(status, want[read][k], (read, k))
                if read and status == OK: self.assertEqual(int.from_bytes(r[:4], "little"), value, k)
                self.assertIn(t.port.tar, (BASE + 4, BASE + 0x40), k)
                bad = t.port.sticky & DebugPort.WDATAERR
                if not read and status == OK: self.assertEqual(bool(bad), k > 12, k)
                p.connect(LINE_RESET); p.recover(); self.assertEqual(t.port.sticky, 0)

    # ---- the queue
    def test_slow_controller_never_stops_the_clock_inside_a_transfer(self):
        p, t = self.start(); p.power_up(); p.port.board.gap = 300
        p.store(BASE, [1, 2, 3])
        for s in t.starts:
            r = t.rises[s:s + 46]
            self.assertLess(max(b - a for a, b in zip(r, r[1:])), 14)
        self.assertEqual(t.port.memory[:3], [1, 2, 3])

    def test_controller_that_does_not_read(self):
        rng = random.Random(6); p, t = self.start(); p.power_up(); data = words(rng, 30); p.store(BASE, data); p.setup(BASE)
        for _ in range(31): p.read(AP, DRW)
        while p.todo: p.port.push(*p.todo.popleft())
        for _ in range(20000): p.port.tick()
        self.assertEqual(p.port.rx_count(), 31)             # half full: the chip waits
        self.assertEqual(p.results()[1:], data)

    def test_emptying_the_queue_at_any_moment(self):
        p, t = self.start(); p.power_up()
        for wait in range(0, 330, 11):
            p.setup(BASE); p.results(); t.port.memory[0] = 0
            for b, last in [(swd.request(AP, 0, DRW), 0), (1, 0), (2, 0), (3, 0), (4, 1)]: p.port.push(b, last)
            for _ in range(wait): p.port.tick()
            p.port.command(6)
            for _ in range(1500): p.port.tick()
            while p.port.rx_count(): p.port.pop()
            self.assertIn(t.port.memory[0], (0, 0x04030201), wait)
            p.connect(LINE_RESET); p.recover()

    def test_raw_bits_and_reset_pin(self):
        """The switch sequence by hand, as for a target that needs another one. nRESET is only ever pulled low."""
        p, t = self.start(connect=False)
        p.send([RAW] + [0xFF] * 7 + [0x9E, 0xE7] + [0xFF] * 7 + [0]); p.read(DP, IDR)
        self.assertEqual(p.results(), [t.port.idcode])
        for code, level in ((swd.RESET_LOW, 0), (swd.RESET_FREE, 1), (swd.RESET_LOW, 0)):
            p.send([code]); p.finish(); self.assertEqual(t.nreset, level)
            p.read(DP, IDR); self.assertEqual(p.results(), [t.port.idcode])
        p.send([0x0C]); self.assertEqual(p.finish(), [bytes([SKIPPED])])       # an unknown command

    def test_a_command_can_fill_the_queue(self):
        """64 bytes are allowed, alone and behind other commands. The last place is only for an end."""
        p, t = self.start()
        for n in (63, 64):
            for before in range(3):
                for _ in range(before): p.read(DP, IDR)
                p.send([RAW] + [0xFF] * (n - 1)); p.send([LINE_RESET]); p.read(DP, IDR)
                self.assertEqual(p.results(), [t.port.idcode] * (before + 1), (n, before))
        for wrong in ([], [RAW] * 65):
            with self.assertRaises(ValueError): p.send(wrong)
        self.assertFalse(p.open)

    def test_a_long_batch_and_a_call_that_gives_up(self):
        """The time limit counts from the last byte that moved. Records that nobody waits for any more are dropped."""
        p, t = self.start(); p.power_up(); p.setup(BASE); p.results()
        for k in range(60): p.read(DP, IDR)
        start = p.port.t; self.assertEqual(len(p.finish(limit=5000)), 60); self.assertGreater(p.port.t - start, 15_000)
        for steps in (1, 40, 400):
            for k in range(20): p.write(AP, DRW, k); p.read(DP, CTRL)
            for _ in range(steps): p.step()
            with self.assertRaises(TimeoutError): p.finish(limit=-1)
            self.assertEqual(p.connect(), t.port.idcode); p.store(BASE, [steps]); self.assertEqual(p.fetch(BASE, 1), [steps])

    def test_idle_cycles_when_nobody_reads(self):
        """A target may need eight clocks behind the data to carry out a write. It gets them, also if the
        next command has to wait for room in the receive queue."""
        class Lazy(DebugPort):
            waiting = None

            def write(self, *what): self.act(); self.waiting = len(t.rises) + 8, what

            def act(self):
                if self.waiting: what, self.waiting = self.waiting[1], None; DebugPort.write(self, *what)
        t = Target(Lazy()); rise = t.rise

        def late(bit, driven):
            if t.port.waiting and len(t.rises) >= t.port.waiting[0]: t.port.act()
            rise(bit, driven)
        t.rise = late
        p, _ = self.start(t); p.power_up(); p.setup(BASE); p.results(); before = len(t.starts)
        for k in range(40): p.write(AP, DRW, k + 1)
        while len(p.todo) > 1:                                    # the controller writes and does not read
            if p.port.tx_count() < 63 + p.todo[0][1]: p.port.push(*p.todo.popleft())
            elif p.port.rx_count() == 31: break
            else: p.port.tick()
        for _ in range(20_000): p.port.tick()
        done = len(t.starts) - before; self.assertEqual(done, 32)
        self.assertEqual(t.port.memory[:33], [*range(1, 33), 0])
        p.results()
        for _ in range(1000): p.port.tick()
        self.assertEqual((t.port.memory[:40], t.faults), ([*range(1, 41)], []))

    def test_slow_power_up(self):
        p, t = self.start(Target(DebugPort(power_delay=90_000))); p.power_up(); p.setup(BASE); p.store(BASE, [1])
        p, t = self.start(Target(DebugPort(power_delay=90_000)))
        with self.assertRaises(TimeoutError): p.power_up(limit=30_000)

    # ---- Arm's own code
    PLAN = [(DP, 1, IDR, 0), (DP, 0, SELECT, 0), (DP, 0, CTRL, 0x50000000), (DP, 1, CTRL, 0), (AP, 0, 0, 0x23000012),
            (AP, 0, TAR, BASE), (AP, 0, DRW, 0x01234567), (AP, 0, DRW, 0xFFFFFFFE), (AP, 0, TAR, BASE), (AP, 1, DRW, 0),
            (AP, 1, DRW, 0), (DP, 1, RDBUFF, 0), (AP, 1, TAR, 0), (DP, 1, RDBUFF, 0), (AP, 0, TAR, 0x1000), (AP, 1, DRW, 0),
            (DP, 1, CTRL, 0), (DP, 0, 0, 0x1E), (DP, 1, CTRL, 0)]

    def test_arm_probe_and_chip_make_the_same_bits(self):
        """Arm's probe works with the target model, and the chip's wire is equal to it, clock by clock."""
        theirs = Target(); arm = ArmProbe(theirs); arm.switch()
        got = [arm.transfer(*step) for step in self.PLAN]
        self.assertEqual({ack for ack, _ in got}, {OK})
        self.assertEqual(theirs.port.memory[:2], [0x01234567, 0xFFFFFFFE])
        reads = [value for (_, value), step in zip(got, self.PLAN) if step[1]]
        for ch in (0, 1):
            p, t = self.start(channel=ch, connect=False)
            p.send([RESUME]); p.send([CONNECT])
            for ap, read, address, value in self.PLAN: p.read(ap, address) if read else p.write(ap, address, value)
            self.assertEqual(p.results(), reads)
            self.assertEqual(t.port.done, theirs.port.done)
            self.assertEqual(self.transfers(t), self.transfers(theirs))
            self.assertEqual((t.faults, theirs.faults), ([], []))

    def transfers(self, t): return [t.wire[s:s + 46] for s in t.starts]

    def test_arm_probe_agrees_on_wait_fault_and_silence(self):
        for answer, size in ((WAIT, 13), (FAULT, 13), (NO_ACK, 46)):
            for read in (0, 1):
                step = (AP, read, DRW, 0x0F1E2D3C)
                theirs = Target(DebugPort()); arm = ArmProbe(theirs); arm.switch(); arm.transfer(DP, 1, IDR)
                theirs.port.answers.append(answer); at = len(theirs.wire)
                ack = arm.transfer(*step)[0]
                p, t = self.start(tries=1 if answer == WAIT else 16); t.port.answers.append(answer)
                p.read(AP, DRW) if read else p.write(*step[:1], *step[2:])
                self.assertEqual(p.finish()[0][-1], ack)
                n = t.starts[-1]
                self.assertEqual(t.wire[n:n + size], theirs.wire[at:at + size])


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Jtag(unittest.TestCase):
    def start(self, line, channel=0, **kw):
        m = one(channel, (line, jtag.firmware(**kw), jtag.Master))
        self.addCleanup(m.port.close)
        half = kw.get("low", 3)
        if isinstance(line, jtag.Chain): self.addCleanup(lambda: self.assertGreaterEqual(min(line.widths), half))
        m.reset()
        return m

    def chain(self, channel, half, delay):
        """Three devices: all IDCODEs, then a user register behind two bypass bits."""
        rng = random.Random(half); cell = [rng.getrandbits(41)]

        def update(v): cell[0] = v
        a, b, c = (jtag.Tap(0x4BA00477), jtag.Tap(0x16410041, 5, 0b00001, {0b00110: (41, lambda: cell[0], update)}),
                   jtag.Tap(0x0BB11477, 9, 0b1))
        line = jtag.Chain(a, b, c, delay=delay)
        m = self.start(line, channel, low=half, high=half)
        m.dr(96); self.assertEqual(m.results(), [0x4BA00477_16410041_0BB11477])
        m.ir(18, 0b1111_00110_111111111, True)
        self.assertEqual(m.results(), [0b0001_00001_000000001])
        old = cell[0]
        for _ in range(10):
            new = rng.getrandbits(41); m.dr(43, new << 1)
            self.assertEqual(m.results(), [old << 1]); self.assertEqual(cell[0], new); old = new
        self.assertEqual(line.faults, [])
        self.assertEqual((line.widths, min(line.setup, line.hold)), ([half, half], half))

    def test_15_mhz(self):
        for ch in (0, 1): self.chain(ch, 2, 0)

    def test_10_mhz(self):
        for ch in (0, 1): self.chain(ch, 3, 2)

    def test_5_mhz(self):
        for ch in (0, 1): self.chain(ch, 6, 8)

    def test_1_mhz(self): self.chain(1, 30, 56)

    def test_every_length(self):
        """Scans of 1 to 70 bits in both registers, with and without TDO, and sigrok's view of them."""
        s = third_party(); rng = random.Random(2)
        for part in range(3):
            sizes = [n for n in range(1, 71) if n % 3 == part]
            tap = jtag.Tap(0x12345679); line = jtag.Chain(tap); m = self.start(line, part & 1)
            want = []
            for n in sizes:
                for kind in ("DR", "IR"):
                    v, old = rng.getrandbits(n), rng.getrandbits(n)
                    if kind == "DR": tap.registers = {c: (n, lambda old=old: old, lambda v: None) for c in range(1 << 4)}
                    else: tap.length = n
                    m.scan(jtag.SCAN_DR if kind == "DR" else jtag.SCAN_IR, n, v)
                    want.append((n, kind, v, old if kind == "DR" else 1))
                    self.assertEqual(m.results(), [want[-1][3]], (n, kind))
                    self.assertEqual(tap.ir if kind == "IR" else tap.updates[-1][1], v, (n, kind))
                    if kind == "IR": tap.ir = 0
                    m.scan(jtag.SCAN_DR, n, v, capture=False); tap.registers = {c: (n, lambda: 0, lambda v: None) for c in range(16)}
                    self.assertEqual(m.finish(), [b"\0"]); m.sizes = []; self.assertEqual(tap.updates[-1], (tap.ir, v))
                    self.assertEqual(tap.state, "Run-Test/Idle")
            r = s.decode("jtag", 60e6, wires(line.log, tck=0, tms=1, tdo=2, tdi=3))
            seen = [(data[0], len(data[1][0]), int(data[1][0], 2)) for _, _, data in r.python["jtag"] if "TD" in data[0]]
            mine = []
            for n, kind, v, old in want: mine += [(f"{kind} TDI", n, v), (f"{kind} TDO", n, old), ("DR TDI", n, v)]
            self.assertEqual([x for i, x in enumerate(seen) if i % 4 != 3], mine)     # not the TDO nobody asked for

    def test_a_long_scan(self):
        """1,000 bytes through a queue of 64, with a controller that is sometimes away."""
        rng = random.Random(3); n = 8000 - 3; line = jtag.Chain(jtag.Tap(1)); m = self.start(line)
        m.ir(4, 0b1111); v = rng.getrandbits(n); m.dr(n, v)
        while m.open:
            m.step(); self.assertLess(m.port.t, 1_000_000)
            if rng.random() < .01:
                for _ in range(rng.randrange(9000)): m.port.tick()
        self.assertEqual(m.results()[-1], v << 1 & (1 << n) - 1)

    def test_single_clocks(self):
        """A random walk through all states, and IDCODE read by hand with a rest in Pause-DR."""
        rng = random.Random(5); tap = jtag.Tap(0x4BA00477); line = jtag.Chain(tap); m = self.start(line); m.finish()
        steps = [(rng.getrandbits(1), rng.getrandbits(1), 0, rng.random() < .1) for _ in range(300)]
        a = len(line.rises); m.send(jtag.clocks(steps)); m.finish()
        levels = [line.log[t] for t in self.edges(line, a)]
        want = [(tms, tdi) for tms, tdi, _, eight in steps for _ in range(8 if eight else 1)]
        self.assertTrue([(x >> 1 & 1, x >> 3 & 1) for x in levels] == want)      # a printed difference takes minutes
        m.reset()

        def read(n): return [(0, 0, 1, 0)] * (n - 1) + [(1, 0, 1, 0)]
        m.send(jtag.clocks([(1, 1, 0, 0), (0, 1, 0, 0), (0, 1, 0, 0)] + read(20) + [(0, 0, 0, 1), (1, 0, 0, 0), (0, 0, 0, 0)] +
                            read(12) + [(1, 0, 0, 0), (0, 0, 0, 0)]))
        _, record = m.finish(); self.assertEqual(record[-1], 0)
        self.assertEqual(jtag.value([b >> 2 & 1 for b in record[:-1]]), 0x4BA00477)
        self.assertEqual(tap.state, "Run-Test/Idle")

    def edges(self, line, first):
        return [t - line.start for t in line.rises[first:]]

    def test_opencores_tap(self):
        """The same commands with a TAP that somebody else wrote. It wants its IDCODE instruction by reset."""
        for ch, half in ((0, 3), (1, 6)):
            line = RealTap(); m = self.start(line, ch, low=half, high=half)
            m.dr(32); m.ir(4, 0b1111, True); m.dr(77, 0x155_5AAA_1234_5678_9ABC); m.ir(4, 0b0010); m.dr(40, 0xFF)
            self.assertEqual(m.results(), [line.IDCODE, 0b0101, 0x155_5AAA_1234_5678_9ABC << 1, 0xFF << 32 | line.IDCODE])

    def test_memory_through_a_jtag_debug_port(self):
        """ADIv5 again, with 35-bit scans. Arm's probe code first proves the model."""
        dap = jtag.ArmDap(); arm = ArmProbe(jtag.Chain(dap), jtag=True)
        arm.lib.JTAG_Sequence(0x40 | 8, b"\xff", None); arm.lib.JTAG_Sequence(1, b"\xff", None)
        arm.lib.JTAG_IR(dap.first); self.assertEqual(arm.lib.JTAG_ReadIDCode() & 0xFFFFFFFF, 0x4BA00477)
        plan = [(DP, 0, SELECT, 0), (DP, 0, CTRL, 0x50000000), (AP, 0, 0, 0x23000012), (AP, 0, TAR, BASE), (AP, 0, DRW, 0xCAFEF00D),
                (AP, 0, TAR, BASE), (AP, 1, DRW, 0), (DP, 1, RDBUFF, 0)]
        for ap, read, address, v in plan:
            arm.lib.JTAG_IR(dap.APACC if ap else dap.DPACC)
            ack, got = arm.transfer(ap, read, address, v, "JTAG_Transfer"); self.assertEqual(ack, OK)
        self.assertEqual((got, dap.port.memory[0]), (0xCAFEF00D, 0xCAFEF00D))

        dap = jtag.ArmDap(); m = self.start(jtag.Chain(dap)); m.dr(32)
        for ap, read, address, v in plan:
            m.ir(4, dap.APACC if ap else dap.DPACC); m.dr(35, v << 3 | address >> 1 | read)
        r = m.results()
        self.assertEqual((r[0], [x & 7 for x in r[1:]]), (0x4BA00477, [2] * len(plan)))
        self.assertEqual((r[-1] >> 3, dap.port.memory[0]), (0xCAFEF00D, 0xCAFEF00D))


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Together(unittest.TestCase):
    def mixed(self, swap, half):
        """SWD on one channel and JTAG on the other, both busy all the time."""
        s = third_party(); rng = random.Random(half); target = Target(delay=1); chain = jtag.Chain(jtag.Tap(0x4BA00477), jtag.Tap(0x16410041, 5, 1))
        jobs = [(target, swd.firmware(half, half), Probe), (chain, jtag.firmware(half, half), jtag.Master)]
        links = swd.bench(*(jobs[::-1] if swap else jobs)); p, m = links[::-1] if swap else links
        self.addCleanup(p.port.close)
        m.reset(); m.dr(64); self.assertEqual(p.connect(), target.port.idcode)
        self.assertEqual(m.results(), [0x4BA00477_16410041])
        p.power_up(); data = words(rng, 60); m.ir(9, 0x1FF)
        scans = [rng.getrandbits(200) for _ in range(60)]
        for v in scans: m.dr(200, v)
        first = min(target.rises[-1], chain.rises[-1])
        p.store(BASE, data); self.assertEqual(p.fetch(BASE, 60), data)
        self.assertEqual(m.results(), [v << 2 & (1 << 200) - 1 for v in scans])
        self.assertEqual((target.faults, chain.faults), ([], []))
        overlap = min(target.rises[-1], chain.rises[-1]) - first
        self.assertGreater(overlap, 60 * 200 * 2 * half * .9)
        r = s.decode("swd", 60e6, wires(target.log, swclk=0, swdio=1))
        self.assertEqual([d[1] for _, _, (k, d) in r.python["swd"] if k == "AP_WRITE" and d[0] == DRW], data)
        r = s.decode("jtag", 60e6, wires(chain.log, tck=0, tms=1, tdo=2, tdi=3))
        self.assertEqual([int(d[1][0], 2) for _, _, d in r.python["jtag"] if d[0] == "DR TDI"][-60:], scans)

    def test_swd_on_a_and_jtag_on_b(self): self.mixed(False, 3)
    def test_jtag_on_a_and_swd_on_b(self): self.mixed(True, 3)

    def test_swd_on_both_at_15_mhz(self):
        rng = random.Random(1); targets = [Target(delay=2), Target(delay=2)]
        a, b = swd.bench(*[(t, swd.firmware(2, 2), Probe) for t in targets])
        self.addCleanup(a.port.close)
        for p in (a, b): p.connect(); p.power_up()
        data = [words(rng, 50), words(rng, 50)]
        for p, d in zip((a, b), data):
            p.setup(BASE)
            for w in d: p.write(AP, DRW, w)
        a.results(); b.results()
        self.assertEqual([p.fetch(BASE, 50) for p in (a, b)], data)
        self.assertEqual([t.faults for t in targets], [[], []])


if __name__ == "__main__":
    unittest.main()
