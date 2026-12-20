# SPDX-License-Identifier: Apache-2.0
"""Form proof inputs from the isolated RTL and two locked vendor models."""
from __future__ import annotations

from dataclasses import dataclass
import gzip
from pathlib import Path
import subprocess

from experiments.dense_store.rtl import IDS, sources
from experiments.protocol_pack.run import ROOT, require
from tools.production_sram import sha, verify

HERE = Path(__file__).resolve().parent
VENDOR = ROOT / "evidence/E0042-sram-prefetch-screen/feasibility/verilog"
CORE = "RM_IHPSG13_1P_core_behavioral_bm_bist.v"
WRAPPER = "RM_IHPSG13_1P_256x32_c2_bm_bist.v"
STORE = "m1_program_store.v"
TOP = "tt_um_khangelani_protocol_emulator"


def replace(raw, before, after):
    require(raw.count(before) == 1, f"expected one hook for {before!r}")
    return raw.replace(before, after)


def append(raw, filename):
    return replace(raw, b"endmodule", (HERE / filename).read_bytes() + b"\nendmodule")


def vendor():
    lock = verify()["model_sha256"]
    require(set(lock) == {CORE, WRAPPER}, "unexpected SRAM model set")
    files = {name: gzip.decompress((VENDOR / (name + ".gz")).read_bytes()) for name in lock}
    require({name: sha(raw) for name, raw in files.items()} == lock, "changed SRAM model")
    return files


def observe():
    """One extra read-only port through the FUNCTIONAL wrapper, as in E0045."""
    files = vendor()
    core = replace(files[CORE], b"A_BIST_CLK\n                                );",
                   b"A_BIST_CLK, F_ADDR, F_WORD\n                                );")
    files[CORE] = replace(core, b"endmodule", b"""input wire [P_ADDR_WIDTH-1:0] F_ADDR;
output wire [P_DATA_WIDTH-1:0] F_WORD;
assign F_WORD = memory[F_ADDR];
endmodule""")
    wrapper = replace(files[WRAPPER], b"    A_BIST_BM\n);", b"    A_BIST_BM, F_ADDR, F_WORD\n);")
    wrapper = replace(wrapper, b"    input A_CLK;",
                      b"    input wire [7:0] F_ADDR;\n    output wire [31:0] F_WORD;\n    input A_CLK;")
    hook = b"                    .A_BIST_BM(A_BIST_BM)"
    files[WRAPPER] = replace(wrapper, hook, hook + b", .F_ADDR(F_ADDR), .F_WORD(F_WORD)")
    hook = b".A_BIST_DIN(32'd0), .A_BIST_BM(32'd0)"
    store = replace(sources()[STORE], hook, hook + b", .F_ADDR(f_index), .F_WORD(f_physical_word)")
    files[STORE] = append(store, "store.svh")
    return files


def integrated(kind):
    files = {**vendor(), **sources(kind)}
    files["project.v"] = append(files["project.v"], "top.svh").replace(
        b"F_ABI", f"8'h{IDS[kind]:02x}".encode())
    files["m1_engine.v"] = append(files["m1_engine.v"], "engine.svh")
    return files


@dataclass(frozen=True)
class Task:
    name: str
    top: str
    files: dict[str, bytes]
    depth: int = 5
    mode: str = "prove"
    expected: str = "PASS"
    solver: str = "smtbmc z3"

    def config(self):
        names = " ".join(self.files)
        entries = "\n".join(self.files)
        replay = "vcd_sim on\n" if self.mode != "prove" else ""
        return f"""[options]
mode {self.mode}
depth {self.depth}
expect {self.expected.lower()}
{replay}
[engines]
{self.solver}

[script]
read -formal -sv -D FUNCTIONAL -D SYNTHESIS {names}
prep -top {self.top} -flatten

[files]
{entries}
""".encode()

    def execute(self, out):
        cwd = out / self.name
        cwd.mkdir()
        for name, data in self.files.items():
            (cwd / name).write_bytes(data)
        (cwd / "proof.sby").write_bytes(self.config())
        print(self.name, self.mode, self.depth, flush=True)
        with (cwd / "run.log").open("wb") as log:
            proc = subprocess.run(["sby", "-f", "proof.sby"], cwd=cwd, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=420, check=False)
        require(proc.returncode == 0, f"unexpected solver result, inspect {cwd / 'run.log'}")
        require((cwd / "proof/status").read_text().split()[0] == self.expected, "status mismatch")


def induction():
    yield Task("store", "m1_program_store", observe())
    for kind in IDS:
        yield Task("prefetch-" + kind, TOP, integrated(kind))
