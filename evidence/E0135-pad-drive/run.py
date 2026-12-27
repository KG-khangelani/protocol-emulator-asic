# SPDX-License-Identifier: Apache-2.0
"""Simulate IHP's 30 mA pad with the loads of low-speed USB and 10BASE-T. See README.md.

    python3 run.py --pdk IHP-Open-PDK --openvaf openvaf --out results
"""
import argparse
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PAD = "sg13cmos5l_IOPadInOut30mA"  # ports: pad c2p p2c c2p_en vdd vss iovdd iovss
NETLIST = "libs.ref/sg13cmos5l_io/spice/sg13cmos5l_io.spice"
# corner: transistor library, resistor library, temperature C, pad supply V, core supply V
CORNERS = {"typical": ("mos_tt", "res_typ", 25, 3.3, 1.2),
           "slow": ("mos_ss", "res_wcs", 125, 3.0, 1.08),
           "fast": ("mos_ff", "res_bcs", -40, 3.6, 1.32)}
MODELS = {"psp103": "psp103/psp103.va", "psp103_nqs": "psp103/psp103_nqs.va",
          "r3_cmc": "r3_cmc/r3_cmc.va", "mosvar": "mosvar/mosvar.va"}


def pad(name, c2p, enable="vdd"):
    return f"x{name} {name} {c2p} q{name} {enable} vdd 0 iovdd 0 {PAD}\n"


def usb_edges(ohm, io, v):
    """10-90 % rise and fall at the line: one pad, a series resistor, one lumped capacitor."""
    body, control = f"vin a 0 pulse(0 {v} 20n 0.2n 0.2n 900n 2000n)\n", "tran 1n 1900n 0 2n\n"
    for pf in (200, 350, 600):
        body += pad(f"p{pf}", "a") + f"r{pf} p{pf} o{pf} {max(ohm, .001)}\nc{pf} o{pf} 0 {pf}p\n"
        lo, hi = f"val={.1 * io:.4g}", f"val={.9 * io:.4g}"
        control += (f"meas tran rise_{pf}pF trig v(o{pf}) {lo} rise=1 targ v(o{pf}) {hi} rise=1\n"
                    f"meas tran fall_{pf}pF trig v(o{pf}) {hi} fall=1 targ v(o{pf}) {lo} fall=1\n")
    return body, control


def usb_levels(io, v):
    """Static levels at the line with the USB 2.0 test loads: 1.5k to 3.6 V, 15k to ground."""
    body, control = "vt vt 0 3.6\n", "op\n"
    for ohm in (0, 68, 82, 100, 150):
        body += (pad(f"l{ohm}", "0") + f"rl{ohm} l{ohm} low{ohm} {max(ohm, .001)}\nru{ohm} low{ohm} vt 1.5k\n"
                 + pad(f"h{ohm}", "vdd") + f"rh{ohm} h{ohm} high{ohm} {max(ohm, .001)}\nrd{ohm} high{ohm} 0 15k\n")
        control += f"print v(low{ohm}) v(high{ohm})\n"
    return body, control


def usb_crossover(io, v):
    """D+ and D- through 82 ohm, 350 pF each; 1.5k from D- to the pad supply, 15k to ground."""
    body = f"va a 0 pulse(0 {v} 20n 0.2n 0.2n 660n 1330n)\nvb b 0 pulse({v} 0 20n 0.2n 0.2n 660n 1330n)\n"
    for s in "ab":
        body += pad(f"p{s}", s) + f"r{s} p{s} d{s} 82\nc{s} d{s} 0 350p\nrd{s} d{s} 0 15k\n"
    return body + "ru db iovdd 1.5k\n", ("tran 1n 1330n 0 1n\n"
                                         "meas tran cross1 find v(da) when v(da)=v(db) cross=1\n"
                                         "meas tran cross2 find v(da) when v(da)=v(db) cross=2\n")


def ethernet(io, v):
    """Static difference across 100 ohm. n pads drive one wire high and n pads the other low."""
    body, control = "", "op\n"
    for n in (1, 2, 3):
        for k in range(n):
            body += f"xp{n}{k} t{n} vdd y{n}{k} vdd vdd 0 iovdd 0 {PAD}\nxn{n}{k} b{n} 0 z{n}{k} vdd vdd 0 iovdd 0 {PAD}\n"
        body += f"rload{n} t{n} b{n} 100\n"
        control += f"print v(t{n},b{n})\n"
    return body, control


CASES = {"usb-edges-0ohm": lambda io, v: usb_edges(0, io, v), "usb-edges-68ohm": lambda io, v: usb_edges(68, io, v),
         "usb-edges-82ohm": lambda io, v: usb_edges(82, io, v), "usb-levels": usb_levels,
         "usb-crossover-82ohm": usb_crossover, "ethernet-100ohm": ethernet}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pdk", type=Path, required=True, help="IHP-Open-PDK checkout")
    p.add_argument("--openvaf", required=True, help="OpenVAF compiler")
    p.add_argument("--out", type=Path, required=True, help="new directory")
    a = p.parse_args()
    a.out.mkdir(parents=True)
    process = (a.pdk / "ihp-sg13cmos5l").resolve()
    models, verilog = process / "libs.tech/ngspice/models", process / "libs.tech/verilog-a"
    # Short links keep the decks free of machine paths.
    (a.out / "models").symlink_to(models)
    (a.out / "pads.spice").symlink_to(process / NETLIST)
    init = ""
    for name, source in MODELS.items():
        subprocess.run([a.openvaf, "-D__NGSPICE__", "-o", (a.out / f"{name}.osdi").resolve(), source],
                       cwd=verilog, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        init += f"osdi '{name}.osdi'\n"
    (a.out / ".spiceinit").write_text(init)

    def simulate(job):
        case, corner = job
        mos, res, celsius, io, v = CORNERS[corner]
        body, control = CASES[case](io, v)
        name = f"{case}-{corner}"
        (a.out / f"{name}.cir").write_text(
            f"* {name}\n.lib models/cornerMOShv.lib {mos}\n.lib models/cornerMOSlv.lib {mos}\n"
            f".lib models/cornerRES.lib {res}\n.lib models/cornerDIO.lib dio_tt\n.include pads.spice\n"
            f".global sub!\n.temp {celsius}\nvsub sub! 0 0\nviovdd iovdd 0 {io}\nvvdd vdd 0 {v}\n{body}"
            f".control\nset numdgt=7\n{control}quit\n.endc\n.end\n")
        run = subprocess.run(["ngspice", "-b", f"{name}.cir"], cwd=a.out, text=True, timeout=900,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (a.out / f"{name}.log").write_text(run.stdout)
        found = re.findall(r"^\s*((?:v\(|rise|fall|cross)\S*)\s*=\s*([-+0-9.eE]+)", run.stdout, re.M)
        if len(found) != (control.count("meas ") or control.count("v(")):
            raise SystemExit(f"{name}: a result is missing")
        return case, corner, {k: round(float(x) * (1e9 if k[:4] in ("rise", "fall") else 1), 3) for k, x in found}

    results = {}
    with ThreadPoolExecutor(4) as pool:
        for case, corner, values in pool.map(simulate, [(c, k) for c in CASES for k in CORNERS]):
            results.setdefault(case, {})[corner] = values
            print(case, corner, values, flush=True)

    def text(*command):
        return subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
    record = {
        "schema": "pad-simulation-v1", "units": "rise and fall in ns, everything else in V",
        "corners": {k: dict(zip(("transistors", "resistors", "celsius", "pad_supply", "core_supply"), c))
                    for k, c in CORNERS.items()},
        "results": results,
        "pdk_commit": text("git", "-C", str(a.pdk), "rev-parse", "HEAD").strip(),
        "ngspice": re.search(r"ngspice-\S+", text("ngspice", "--version")).group(),
        "openvaf": text(a.openvaf, "--version").strip(),
        "sha256": {"pad netlist": digest(process / NETLIST),
                   **{f.name: digest(f) for f in sorted(models.glob("*.lib"))},
                   **{s: digest(verilog / s) for s in MODELS.values()}, "run.py": digest(Path(__file__))},
    }
    (a.out / "result.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    main()
