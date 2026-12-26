# SPDX-License-Identifier: Apache-2.0
"""Check the chip's start-up on the demo board's own software. See README.md."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOP = "tt_um_khangelani_protocol_emulator"
PINS = {
    "sdk": ("tt-micropython-firmware", "f2e54eb"),
    "app": ("tt-commander-app", "2b2a427"),
}
DEFAULTS = ("select", "select_again", "app_select")
LISTING = ("documented", "documented_after_app", "documented_saved_settings")
# Wrong edits to the guide's listing. The listing check must reject every one.
WRONG_EDITS = {
    "saved settings stay on": ("tt.apply_configs = False", "pass"),
    "no mode": ("tt.mode = RPMode.ASIC_RP_CONTROL", "pass"),
    "no E7": ("tt.ui_in.value = 0xE7", "pass"),
    "E7 after selection": ("tt.ui_in.value = 0xE7", "pass", "tt.reset_project(True)",
                           "tt.ui_in.value = 0xE7; tt.reset_project(True)"),
    "no reset": ("tt.reset_project(True)", "pass"),
    "no clock in reset": ("tt.clock_project_once()", "pass"),
    "reset never released": ("tt.reset_project(False)", "pass"),
    "clock left running": ("tt.ui_in.value = 0x67", "tt.ui_in.value = 0x67; tt.clock_project_PWM(50_000_000)"),
    "board drives uio": ("tt.ui_in.value = 0x67", "tt.ui_in.value = 0x67; tt.uio_oe_pico.value = 0xFF"),
}


def output(*command, **options):
    return subprocess.run([str(c) for c in command], check=True, text=True,
                          stdout=subprocess.PIPE, **options).stdout


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def uart_bytes(changes, bit=434, clocks=12000):
    """Decode the bytes sent on uio[0] from "clock value" lines; bit 8 is its output enable."""
    line, value, steps = [], 0, dict(map(int, row.split()) for row in changes.splitlines())
    for i in range(clocks):
        value = steps.get(i, value)
        line.append(value & 1 if value >> 8 & 1 else 1)
    found, i = [], 0
    while (i := next((k for k in range(i, clocks - 10 * bit) if not line[k]), clocks)) < clocks:
        bits = [line[i + bit // 2 + n * bit] for n in range(10)]
        found.append(sum(b << n for n, b in enumerate(bits[1:9])) if bits[0] == 0 and bits[9] else None)
        i += 10 * bit - bit // 2
    return found


def loads(r):
    return r["readback_correct"] == r["runs_equal_to_first"] == r["seeds"] and r["uart_bytes"] == [0x55, 0xAA]


def listing_works(results):
    """The guide's promise, whatever state the board was in before the listing."""
    return results["documented"]["drove_before_clocked_reset"] == 0 and all(
        r["clock_edges_in_reset"] == 10 and r["drove_after_e7"] == r["drove_after_clocked_reset"] == 0
        and not r["board_drove_shared_pins"] and r["last_uo_out_read"] == 0x22
        and r["end"] == {"rst_n": 1, "free_clock": 0, "ui_in": 0x67} and loads(r)
        for r in (results[n] for n in LISTING))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sdk", type=Path, required=True, help="tt-micropython-firmware with submodules")
    p.add_argument("--app", type=Path, required=True, help="tt-commander-app")
    p.add_argument("--out", type=Path, required=True, help="new directory")
    p.add_argument("--seeds", type=int, default=300)
    a = p.parse_args()
    a.out.mkdir(parents=True)
    commits = {}
    for key, (name, want) in PINS.items():
        commits[name] = output("git", "-C", getattr(a, key), "rev-parse", "HEAD").strip()
        if not commits[name].startswith(want):
            raise SystemExit(f"{name} is at {commits[name][:7]}, not {want}")
        if output("git", "-C", getattr(a, key), "status", "--porcelain"):
            raise SystemExit(f"{name} has local changes")

    sources = [ROOT / "src" / f"{n}.v" for n in
               ("m1_engine", "m1_data_store", "m1_input_sync", "m1_program_store", "project")]
    build = a.out / "build"
    output("verilator", "--cc", "--exe", "--build", "-Wno-fatal", "-Wno-lint", "-Wno-style",
           "--x-initial", "unique", "--x-assign", "unique", "--top-module", TOP, "--prefix", "Vtop",
           "--Mdir", build.resolve(), *sources, HERE / "memory.v", HERE / "replay.cpp", "-o", "replay")

    examples = json.loads((ROOT / "programs/od128-sram-v1/examples.json").read_text())["examples"]
    words = next(e for e in examples if e["name"] == "uart_tx")["expected_words"]

    def replay(name, guide, seeds, stem):
        trace, shown = a.out / f"{stem}.trace", a.out / f"{stem}.pins"
        with open(a.out / f"{stem}.log", "w") as log:
            trace.write_text(output(sys.executable, "-B", HERE / "sdk_trace.py", name, "--sdk", a.sdk,
                                    "--app", a.app, "--guide", guide, stderr=log))
        result = json.loads(output(build / "replay", trace, seeds, shown, *words))
        return {**result, "uart_bytes": uart_bytes(shown.read_text())}

    guide = ROOT / "docs/programming.md"
    results = {}
    for name in (*DEFAULTS, "app_reset", *LISTING):
        results[name] = replay(name, guide, a.seeds, name)
        print(name, results[name], flush=True)

    caught = {}
    for n, (edit, changes) in enumerate(WRONG_EDITS.items()):
        text = guide.read_text()
        for old, new in zip(changes[::2], changes[1::2]):
            if text.count(old) != 1:
                raise SystemExit(f"expected {old!r} once in {guide}")
            text = text.replace(old, new)
        wrong = a.out / f"edit{n}.md"
        wrong.write_text(text)
        caught[edit] = not listing_works({name: replay(name, wrong, 40, f"edit{n}-{name}") for name in LISTING})

    reset, defaults = results["app_reset"], [results[n] for n in DEFAULTS]
    checks = {
        "listing: clocked reset, shared pins released from E7 on, identity 0x22": listing_works(results),
        "listing: every wrong edit is rejected": all(caught.values()),
        "Reset button: ten clock edges, then quiet": reset["clock_edges_in_reset"] == 10
        and reset["drove_after_clocked_reset"] == 0,
        "board defaults: no clock edge in reset": all(r["clock_edges_in_reset"] == 0 for r in defaults),
        "board defaults: shared pins can be driven": all(r["of_which_after_first_clock"] > 0 for r in defaults),
        "every start: the documented load reads back and sends 55 AA": all(map(loads, results.values())),
    }
    record = {
        "schema": "startup-order-v1", "passed": all(checks.values()), "checks": checks,
        "results": results, "wrong_edits_rejected": caught, "board_software": commits,
        "tools": {"verilator": output("verilator", "--version").strip()},
        "sha256": {str(f.relative_to(ROOT)): digest(f) for f in
                   sorted([*sources, *HERE.glob("*.py"), HERE / "memory.v", HERE / "replay.cpp"])},
    }
    (a.out / "result.json").write_text(json.dumps(record, indent=2) + "\n")
    for name, passed in checks.items():
        print("PASS" if passed else "FAIL", name)
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
