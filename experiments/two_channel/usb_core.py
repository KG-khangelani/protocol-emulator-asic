"""A computer that somebody else wrote: the usb_hid_host core as the host of our USB keyboard.

Independent: the whole host is third-party, fetched and compiled as it is. It has two engines.
`full` (48 MHz) is a USB stack in C on a RISC-V processor. `small` (12 MHz) is a microcoded
sequencer that knows only what a keyboard, mouse or gamepad needs. Ours are the clock around it
(usb_core.cpp) and `Socket`, the two wires with the pull-up of the device.

What it does not judge: both engines take DATA0 and DATA1 alike, and treat STALL like NAK while they poll for
keys. `small` also ignores the answer to a SETUP and most descriptor fields. The computer model in
usb_keyboard.py checks these.
"""
import ctypes
import hashlib
import shutil
import subprocess
import tempfile
from collections import namedtuple
from pathlib import Path

from experiments.two_channel.third_party import ROOT, fetch

CLOCKS = {"full": 48_000_000, "small": 12_000_000}
KEYBOARD = 1
State = namedtuple("State", "slots kind error full_speed reports")


def build(engine, out="build/usb_core"):
    """Compile once per source content. Concurrent callers never share a directory."""
    core, shim = fetch("usb_hid_host"), Path(__file__).with_name("usb_core.cpp")
    files = sorted((core / "rtl").glob("*.v")) + sorted((core / "third_party/serv/rtl").glob("*.v"))
    options = [f"-GMINIMAL=1'b{int(engine == 'small')}", f'-GINIT_HEX="{core}/rtl/usb_hid_host_fw.hex"',
               f'-GMIN_ROM_HEX="{core}/rtl/usb_hid_host_min_rom.hex"']
    done = ROOT / out / hashlib.sha256("".join([str(core), *options, shim.read_text(), "INIT_BRAM_HEX"]).encode()).hexdigest()[:16]
    if not done.exists():
        (ROOT / out).mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=ROOT / out))
        subprocess.run(["verilator", "--cc", "--build", "-j", "2", "-O3", "--no-timing", "--lib-create", "core", "-Wno-fatal", "-Wno-lint",
                        "-Wno-style", "-DINIT_BRAM_HEX", "-DSERV_CLEAR_RAM", "--top-module", "usb_hid_host", *options, "-CFLAGS", "-fPIC -O2", "--Mdir", str(work / "obj"),
                        *map(str, files), str(shim)], check=True, capture_output=True)
        try: work.rename(done)
        except OSError: shutil.rmtree(work)        # another caller finished first
    return done / "obj/libcore.so"


class Socket:
    """The line between the chip and the core. `got` holds the key reports that the core gives its user."""
    def __init__(self, engine, ppm=0):
        self.lib = ctypes.CDLL(str(build(engine)))
        self.lib.core_new.restype, self.lib.core_new.argtypes = ctypes.c_void_p, [ctypes.c_double]
        self.lib.core_free.argtypes = [ctypes.c_void_p]
        self.lib.core_tick.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.lib.core_state.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self.lib.core_until_reset.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.p = self.lib.core_new(CLOCKS[engine] / 60e6 * (1 + ppm / 1e6))
        self.host, self.plugged, self.fights, self.got, self.count = 0, False, 0, [], 0
        self.log = bytearray()

    def close(self):
        if self.p: self.lib.core_free(self.p)
        self.p = None

    def plug(self):
        """Plug the device in. Skips the wait before the first bus reset. Returns its length in ms."""
        self.plugged, self.host = True, 4
        return self.lib.core_until_reset(self.p, 60_000 * 400) / 60_000

    def __call__(self, t, drive):
        value, oe = drive
        chip = self.plugged and oe & 3 == 3
        self.fights += bool(chip and self.host & 4)
        level = self.host & 3 if self.host & 4 else value & 3 if chip else 2 * self.plugged
        self.host = self.lib.core_tick(self.p, level)
        self.log.append(level)
        return level

    def state(self):
        out = ctypes.create_string_buffer(8)
        s = self.lib.core_state(self.p, out)
        if s >> 9 != self.count: self.count = s >> 9; self.got.append(out.raw)
        return State(s & 15, s >> 4 & 7, s >> 7 & 1, s >> 8 & 1, self.count)
