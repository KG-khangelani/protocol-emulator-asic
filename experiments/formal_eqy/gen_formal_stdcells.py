# SPDX-License-Identifier: Apache-2.0
"""Generate a clean synthesizable Verilog behavioral model of every IHP SG13CMOS5L stdcell
used in the routed netlist directly from the pinned PDK Liberty (.lib) boolean/FF equations,
so Yosys EQY / SAT / equiv_induct can formally prove RTL == Placed-and-Routed Gate-Level Netlist!
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIBRELANE_IMAGE = (
    "ghcr.io/librelane/librelane@"
    "sha256:b4f7c1e0f99a5d5b419571277a3e93bac37ea22eb7e4af3787d59927b73067c5"
)
PDK_VOLUME = "protocol-emulator-g1-pdk-89d42ee6"
STD_LIB = "/pdk/ciel/ihp-sg13/versions/89d42ee6d2fd9b50b86a1aada6fee6673c3e6008/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib"


def extract_used_cells(nl_paths: list[Path]) -> set[str]:
    used: set[str] = set()
    for p in nl_paths:
        txt = p.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"^\s*(sg13cmos5l_\S+)\s+\S+\s*\(", txt, re.M):
            used.add(m.group(1))
    return used


def liberty_expr_to_verilog(expr: str) -> str:
    """Translate Liberty boolean expression (!, ', *, &, +, |, ^, space-AND) to Verilog."""
    s = expr.strip()
    # Handle postfix prime inversion: A' -> (!A), (A+B)' -> (!(A+B))
    while "'" in s:
        idx = s.index("'")
        if idx > 0 and s[idx - 1] == ")":
            depth = 0
            j = idx - 1
            while j >= 0:
                if s[j] == ")":
                    depth += 1
                elif s[j] == "(":
                    depth -= 1
                    if depth == 0:
                        break
                j -= 1
            s = s[:j] + "(!(" + s[j + 1 : idx - 1] + "))" + s[idx + 1 :]
        else:
            j = idx - 1
            while j >= 0 and re.match(r"[A-Za-z0-9_]", s[j]):
                j -= 1
            j += 1
            s = s[:j] + "(~" + s[j:idx] + ")" + s[idx + 1 :]
    s = s.replace("!", "~").replace("*", "&").replace("+", "|")
    # Insert implicit & where Liberty uses whitespace between adjacent operands: "A B" -> "A & B"
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"([A-Za-z0-9_\)])\s+([A-Za-z0-9_\(~])", r"\1 & \2", s)
    return s


def generate_formal_stdcell_lib(used_cells: set[str], out_v: Path) -> dict[str, str]:
    """Parse pinned IHP SG13CMOS5L Liberty file inside LibreLane container and emit clean Verilog."""
    helper = out_v.parent / "_parse_lib.py"
    helper.write_text(
        f"import re, json\n"
        f"want = set({sorted(used_cells)!r})\n"
        f"txt = open({STD_LIB!r}, encoding='utf-8').read()\n"
        "cells = {}\n"
        "pos = 0\n"
        "for m in re.finditer(r'\\bcell\\s*\\(\\s*\"?(sg13cmos5l_\\w+)\"?\\s*\\)\\s*\\{', txt):\n"
        "    name = m.group(1)\n"
        "    if name not in want: continue\n"
        "    # Extract balanced brace block\n"
        "    i = m.end(); depth = 1\n"
        "    while i < len(txt) and depth > 0:\n"
        "        if txt[i] == '{': depth += 1\n"
        "        elif txt[i] == '}': depth -= 1\n"
        "        i += 1\n"
        "    body = txt[m.end():i-1]\n"
        "    pins = []\n"
        "    for pm in re.finditer(r'\\bpin\\s*\\(\\s*\"?(\\w+)\"?\\s*\\)\\s*\\{', body):\n"
        "        pname = pm.group(1)\n"
        "        j = pm.end(); d2 = 1\n"
        "        while j < len(body) and d2 > 0:\n"
        "            if body[j] == '{': d2 += 1\n"
        "            elif body[j] == '}': d2 -= 1\n"
        "            j += 1\n"
        "        pbody = body[pm.end():j-1]\n"
        "        dm = re.search(r'direction\\s*:\\s*\"?(\\w+)\"?', pbody)\n"
        "        fm = re.search(r'function\\s*:\\s*\"([^\"]+)\"', pbody)\n"
        "        pins.append({'name': pname, 'dir': dm.group(1) if dm else 'input', 'fn': fm.group(1) if fm else None})\n"
        "    ffm = re.search(r'\\bff\\s*\\(\\s*\"?(\\w+)\"?\\s*,\\s*\"?(\\w+)\"?\\s*\\)\\s*\\{([^}]+)\\}', body)\n"
        "    ff = None\n"
        "    if ffm:\n"
        "        fb = ffm.group(3)\n"
        "        ff = {\n"
        "            'iq': ffm.group(1), 'iqn': ffm.group(2),\n"
        "            'next_state': (re.search(r'next_state\\s*:\\s*\"([^\"]+)\"', fb) or [None,None])[1],\n"
        "            'clocked_on': (re.search(r'clocked_on\\s*:\\s*\"([^\"]+)\"', fb) or [None,None])[1],\n"
        "            'clear': (re.search(r'clear\\s*:\\s*\"([^\"]+)\"', fb) or [None,None])[1],\n"
        "            'preset': (re.search(r'preset\\s*:\\s*\"([^\"]+)\"', fb) or [None,None])[1],\n"
        "        }\n"
        "    cells[name] = {'pins': pins, 'ff': ff}\n"
        "print(json.dumps(cells))\n",
        encoding="utf-8",
    )
    rel = helper.resolve().relative_to(ROOT).as_posix()
    proc = subprocess.run(
        [
            "docker", "run", "--rm",
            "-v", f"{ROOT}:/workspace",
            "--mount", f"type=volume,source={PDK_VOLUME},target=/pdk,readonly",
            LIBRELANE_IMAGE,
            "python3", f"/workspace/{rel}",
        ],
        capture_output=True, text=True, check=True,
    )
    cells = json.loads(proc.stdout.strip())

    v_lines = ["// Auto-generated formal stdcell library from pinned IHP SG13CMOS5L Liberty (.lib)", "`default_nettype none"]
    summary: dict[str, str] = {}
    for name in sorted(used_cells):
        if name.startswith(("sg13cmos5l_fill", "sg13cmos5l_decap", "sg13cmos5l_antennanp")):
            # Non-functional physical-only cells (antenna diode / fill / decap)
            if name == "sg13cmos5l_antennanp":
                v_lines.append("module sg13cmos5l_antennanp (input wire A); endmodule")
            else:
                v_lines.append(f"module {name} (); endmodule")
            summary[name] = "physical_noop"
            continue
        info = cells.get(name)
        if not info:
            raise KeyError(f"Cell {name} not found in Liberty!")
        pins = info["pins"]
        ff = info["ff"]
        port_decls = []
        for p in pins:
            if p["dir"] == "output":
                if ff and p["fn"] and p["fn"].strip() == ff["iq"]:
                    port_decls.append(f"output reg {p['name']}")
                else:
                    port_decls.append(f"output wire {p['name']}")
            else:
                port_decls.append(f"input wire {p['name']}")
        v_lines.append(f"module {name} ({', '.join(port_decls)});")
        if ff:
            iq, iqn = ff["iq"], ff["iqn"]
            clk = ff["clocked_on"].strip()
            ns = liberty_expr_to_verilog(ff["next_state"])
            clr = ff["clear"]
            pre = ff["preset"]
            direct_q = next((p["name"] for p in pins if p["dir"] == "output" and p["fn"] and p["fn"].strip() == iq), None)
            reg_var = direct_q if direct_q else f"{iq}_reg"
            if not direct_q:
                v_lines.append(f"  reg {reg_var};")
            if clr and pre:
                clr_sig = clr.strip().lstrip("!").rstrip("'")
                clr_neg = clr.strip().startswith("!") or clr.strip().endswith("'")
                pre_sig = pre.strip().lstrip("!").rstrip("'")
                pre_neg = pre.strip().startswith("!") or pre.strip().endswith("'")
                sens = f"posedge {clk} or {'negedge' if clr_neg else 'posedge'} {clr_sig} or {'negedge' if pre_neg else 'posedge'} {pre_sig}"
                v_lines.append(f"  always @({sens}) begin")
                v_lines.append(f"    if ({'!' if clr_neg else ''}{clr_sig}) {reg_var} <= 1'b0;")
                v_lines.append(f"    else if ({'!' if pre_neg else ''}{pre_sig}) {reg_var} <= 1'b1;")
                v_lines.append(f"    else {reg_var} <= {ns};")
                v_lines.append("  end")
            elif clr:
                clr_sig = clr.strip().lstrip("!").rstrip("'")
                clr_neg = clr.strip().startswith("!") or clr.strip().endswith("'")
                sens = f"posedge {clk} or {'negedge' if clr_neg else 'posedge'} {clr_sig}"
                v_lines.append(f"  always @({sens}) begin")
                v_lines.append(f"    if ({'!' if clr_neg else ''}{clr_sig}) {reg_var} <= 1'b0;")
                v_lines.append(f"    else {reg_var} <= {ns};")
                v_lines.append("  end")
            else:
                v_lines.append(f"  always @(posedge {clk}) {reg_var} <= {ns};")
            for p in pins:
                if p["dir"] == "output":
                    fn = p["fn"].strip()
                    if p["name"] == direct_q:
                        continue
                    elif fn == iq:
                        v_lines.append(f"  assign {p['name']} = {reg_var};")
                    elif fn == iqn:
                        v_lines.append(f"  assign {p['name']} = ~{reg_var};")
                    else:
                        v_lines.append(f"  assign {p['name']} = {liberty_expr_to_verilog(fn)};")
            summary[name] = "ff"
        else:
            for p in pins:
                if p["dir"] == "output":
                    if p["fn"] in ("0", "1"):
                        v_lines.append(f"  assign {p['name']} = 1'b{p['fn']};")
                    else:
                        v_lines.append(f"  assign {p['name']} = {liberty_expr_to_verilog(p['fn'])};")
            summary[name] = "comb"
        v_lines.append("endmodule")
    out_v.write_text("\n".join(v_lines) + "\n", encoding="utf-8", newline="\n")
    return summary


if __name__ == "__main__":
    nl = ROOT / "build/silicon_probe/chip.nl.v"
    used = extract_used_cells([nl])
    out = ROOT / "build/silicon_probe/sg13cmos5l_formal_cells.v"
    s = generate_formal_stdcell_lib(used, out)
    print(f"Generated {out} with {len(s)} unique stdcells: {sorted(s.items())[:8]}")
