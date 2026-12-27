# SPDX-License-Identifier: Apache-2.0
"""Run one start-up scenario on Tiny Tapeout's own board software and print the pin events.

The SDK runs unchanged on a desktop. Only its simulated pins, its sleeps and its PWM object
are replaced. Each pin keeps a direction and a written value, as on the RP2350: a written
value reaches the chip only while the board drives that pin.
"""
import argparse
import json
import re
import sys
import tempfile
import time
import types
from pathlib import Path

TOP = "tt_um_khangelani_protocol_emulator"
ADDRESS = 5  # Any free mux address; the shuttle assigns the real one.
# What the Commander app's "Make default" writes for a project that was just selected.
SAVED = f"\n[{TOP}]\nclock_frequency = 50000000\nmode = ASIC_MANUAL_INPUTS\n"
SCENARIOS = ("select", "select_again", "app_select", "app_reset", "documented",
             "documented_after_app", "documented_saved_settings")

args = argparse.ArgumentParser(description=__doc__)
args.add_argument("scenario", choices=SCENARIOS)
args.add_argument("--sdk", type=Path, required=True, help="tt-micropython-firmware checkout")
args.add_argument("--app", type=Path, required=True, help="tt-commander-app checkout")
args.add_argument("--guide", type=Path, required=True, help="docs/programming.md")
args = args.parse_args()

events = []
latch = {}  # Written value by GPIO number.
outputs = set()  # GPIO numbers that the board drives.
seen = {}
clock_hz = 0
owed = 0.0


def level(gpio):
    """An undriven reset is pulled high. Undriven ui_in follows the switches, all off here."""
    return latch.get(gpio, 0) if gpio in outputs else int(gpio == Map.PROJECT_nRST)


def port(first, bit):
    return sum(int(bit(first + i)) << i for i in range(8))


def update():
    """Record every signal that the last pin change altered."""
    if not level(Map.CTRL_SEL_nRST):
        seen["count"] = 0
    elif level(Map.CTRL_SEL_INC) and not seen.get("inc"):
        seen["count"] = seen.get("count", 0) + 1
    seen["inc"] = level(Map.CTRL_SEL_INC)
    now = {"ui_in": port(Map.UI_IN0, level), "board_oe": port(Map.UIO0, outputs.__contains__),
           "rst_n": level(Map.PROJECT_nRST), "clk": level(Map.RP_PROJCLK),
           "selected": int(level(Map.CTRL_SEL_ENA) and seen.get("count") == ADDRESS)}
    for kind, value in now.items():
        if seen.get(kind) != value:
            seen[kind] = value
            events.append((kind, value))


def sleep(seconds):
    """Give a free-running clock its edges instead of waiting."""
    global owed
    owed += clock_hz * seconds
    if owed >= 1:
        events.append(("run", min(int(owed), 2000)))
        owed %= 1


# MicroPython names the SDK expects on a desktop.
sys.modules["micropython"] = types.SimpleNamespace(const=lambda x: x)
sys.path[:0] = [str(args.sdk / "src"), str(args.sdk / "microcotb/src")]
time.sleep = sleep
import ttboard.pins.desktop_pin as desktop_pin  # noqa: E402

Pin = desktop_pin.Pin


class RecordedPin(Pin):
    def __init__(self, gpio, direction=0, mode=0, pull=0):
        super().__init__(gpio)
        self.init(mode or direction)

    def init(self, direction=None, pull=None):
        if direction:
            (outputs.add if direction == Pin.OUT else outputs.discard)(self.gpio)
            update()

    def value(self, setTo=None):
        if setTo is None:
            return level(self.gpio)
        latch[self.gpio] = int(setTo)
        update()

    __call__ = value

    def toggle(self):
        self.value(1 - latch.get(self.gpio, 0))

    def on(self):
        self.value(1)

    def off(self):
        self.value(0)


desktop_pin.Pin = RecordedPin
import ttboard.util.platform as platform  # noqa: E402
import ttboard.util.platform.desktop as desktop  # noqa: E402
from ttboard.pins.gpio_map_dbv3 import GPIOMapTTDBv3 as Map  # noqa: E402

# The SDK's desktop stand-in reads this name but never defines it.
desktop.RP2040SystemClockDefaultHz = platform.RP2040SystemClockDefaultHz


def write_ui_in(value):
    latch.update({Map.UI_IN0 + i: value >> i & 1 for i in range(8)})
    update()


def write_uio_oe(value):
    for i in range(8):
        (outputs.add if value >> i & 1 else outputs.discard)(Map.UIO0 + i)
    update()


platform.write_ui_in_byte = write_ui_in
platform.read_ui_in_byte = lambda: port(Map.UI_IN0, level)
platform.write_uio_outputenable = write_uio_oe
platform.read_uio_outputenable = lambda: port(Map.UIO0, outputs.__contains__)
platform.read_uo_out_byte = lambda: events.append(("read_uo_out", 0)) or 0
from ttboard.pins.standard import StandardPin  # noqa: E402


class Pwm:
    """A free-running project clock. It changes no pin; sleep() counts its edges."""

    def __init__(self, hz):
        self.set(int(hz))

    def set(self, hz):
        global clock_hz
        clock_hz = hz
        events.append(("free_clock", int(hz > 0)))

    def freq(self):
        return clock_hz

    def deinit(self):
        self.set(0)


StandardPin.pwm = lambda self, freq=None, duty_u16=None: Pwm(freq)
from ttboard.boot.demoboard_detect import DemoboardCarrier, DemoboardDetect, DemoboardVersion  # noqa: E402
from ttboard.demoboard import DemoBoard  # noqa: E402
from ttboard.project_mux import ProjectMux  # noqa: E402

DemoboardDetect.PCB = DemoboardVersion.TTDBv3
DemoboardDetect.CarrierVersion = DemoboardCarrier.TT_CARRIER

with tempfile.TemporaryDirectory() as folder:
    index = Path(folder) / "shuttle.json"
    project = {"title": "", "danger_level": "safe", "type": "project"}
    index.write_text(json.dumps({"projects": [
        {**project, "macro": "tt_um_factory_test", "address": 1, "clock_hz": 10},
        {**project, "macro": TOP, "address": ADDRESS, "clock_hz": 50_000_000}]}))
    ProjectMux.indexfile_for_shuttle = classmethod(lambda cls, name: str(index))
    ini = Path(folder) / "config.ini"
    # The shipped file, plus the shuttle name that the chip's ROM would supply.
    text = (args.sdk / "src/config.ini").read_text()
    text = text.replace("[DEFAULT]", "[DEFAULT]\nforce_shuttle = ttihp27a", 1)
    if args.scenario == "documented_saved_settings":
        text = text.replace("project = tt_um_factory_test", f"project = {TOP}", 1) + SAVED
    ini.write_text(text)
    sys.stdout, console = sys.stderr, sys.stdout
    tt = DemoBoard(iniFile=str(ini))
    events.append(("scenario", 0))
    if args.scenario.startswith("select"):
        getattr(tt.shuttle, TOP).enable()
    if args.scenario == "select_again":
        sleep(0.001)
        tt.shuttle.tt_um_factory_test.enable()
        events.append(("scenario", 0))
        getattr(tt.shuttle, TOP).enable()
    if "app" in args.scenario:
        # The app's helper prints MicroPython's version string and uses machine.Timer.
        sys.modules["machine"] = types.SimpleNamespace(Timer=desktop_pin.Timer)
        sys.version = "3.4.0; MicroPython"
        app = types.ModuleType("ttcontrol")
        source = (args.app / "src/ttcontrol/ttcontrol.py").read_text()
        exec(compile(source, "ttcontrol.py", "exec"), app.__dict__)
        app.select_design(ADDRESS, 50_000_000)
        sleep(0.001)
    if args.scenario == "app_reset":
        app.reset_project()
    if args.scenario.startswith("documented"):
        events.append(("scenario", 0))
        guide = args.guide.read_text()
        code = [c for c in re.findall(r"```python\n(.*?)```", guide, re.S) if TOP in c]
        if len(code) != 1:
            raise SystemExit(f"expected one start-up listing in {args.guide}, found {len(code)}")
        exec(compile(code[0], str(args.guide), "exec"), {"tt": tt})
    sleep(0.001)
    sys.stdout = console

for kind, value in events:
    print(kind, value)
