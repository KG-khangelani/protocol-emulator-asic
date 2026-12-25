# SPDX-License-Identifier: Apache-2.0
"""Prove that the invariant-based coverage exclusions really are unreachable.

coverage_parser.py explains some never-hit points by design invariants. This script
checks each one with k-induction on the frozen src/*.v. Assertions are added
to copies under build/; src/ is not modified. The SRAM macro is replaced by a stub that
returns any value on any cycle, so the result does not depend on memory contents.
Every assertion is also weakened or broken once, and that control must fail.

  python3 experiments/dv_coverage_fuzzer/prove_unreachable.py   (needs sby, yosys and z3)
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'build/dv_coverage/unreachable'
SOURCES = ('project.v', 'm1_engine.v', 'm1_program_store.v', 'm1_data_store.v', 'm1_input_sync.v')

SRAM_STUB = """
module RM_IHPSG13_1P_256x32_c2_bm_bist (
    input wire A_CLK, input wire A_MEN, input wire A_WEN, input wire A_REN,
    input wire [7:0] A_ADDR, input wire [31:0] A_DIN, input wire [31:0] A_BM,
    input wire A_DLY, output wire [31:0] A_DOUT,
    input wire A_BIST_CLK, input wire A_BIST_EN, input wire A_BIST_MEN,
    input wire A_BIST_WEN, input wire A_BIST_REN, input wire [7:0] A_BIST_ADDR,
    input wire [31:0] A_BIST_DIN, input wire [31:0] A_BIST_BM
);
    (* anyseq *) wire [31:0] any_word;
    assign A_DOUT = any_word;
endmodule
"""

# The first clock edge sees reset, as in every testbench; nothing else is assumed.
RESET = """
    reg f_started = 1'b0;
    always @(posedge clk) f_started <= 1'b1;
"""

ENGINE_ASSERTS = RESET + """
    always @* if (f_started) begin
        // m1_engine.v:460 and m1_engine.v:347: a decoded instruction is inside 128 words.
        if (instruction_valid) assert (pc < 8'd128);
        if (instruction_valid) assert (!loop_target_wide[8] || (opcode != OpWait) || !instruction[29]);
        // m1_engine.v:318: a waiting instruction is inside 128 words.
        if (state == Waiting) assert (pc < 8'd128);
        // m1_engine.v:279: a timed phase sample always has its phase and shift active.
        if ((state == Waiting) && (shift_period == 16'd1))
            assert (phase_active && phase_prepared && shift_active);
        // Strengthening for the line above: no serial period is pending in Run.
        if (state == Run) assert (shift_period == 16'd0);
    end
"""

STORE_ASSERTS = RESET + """
    // m1_program_store.v:91 and :95: outside word 0 the prefetch address equals pc.
    always @* if (f_started && (pc != 8'd0)) assert (read_address == pc);
"""

TOP_ASSUME = RESET + """
    always @* if (!f_started) assume (!rst_n);
"""

# name: (file, old text, new text). Each control must be rejected.
CONTROLS = {
    'waiting-bound': ('m1_engine.v', 'if (state == Waiting) assert (pc < 8\'d128);',
                      'if (state == Waiting) assert (pc < 8\'d1);'),
    'decode-bound': ('m1_engine.v', 'if (instruction_valid) assert (pc < 8\'d128);',
                     'if (instruction_valid) assert (pc < 8\'d1);'),
    'loop-target': ('m1_engine.v', 'assert (!loop_target_wide[8] ||', 'assert (!loop_target_wide[1] ||'),
    'phase-guard': ('m1_engine.v', 'assert (phase_active && phase_prepared && shift_active);',
                    'assert (!phase_active);'),
    'prefetch-lockstep': ('m1_program_store.v', 'read_address <= memory_address;',
                          'read_address <= memory_address + 8\'d1;'),
}


def insert_before_endmodule(text: str, block: str) -> str:
    head, sep, tail = text.rpartition('endmodule')
    if not sep:
        raise ValueError('endmodule not found')
    return head + block + sep + tail


def run(name: str, mode: str, depth: int, control: tuple[str, str, str] | None = None) -> str:
    work = OUT / name
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / 'sram_stub.v').write_text(SRAM_STUB, encoding='utf-8')
    for source in SOURCES:
        text = (ROOT / 'src' / source).read_text(encoding='utf-8')
        block = {'project.v': TOP_ASSUME, 'm1_engine.v': ENGINE_ASSERTS,
                 'm1_program_store.v': STORE_ASSERTS}.get(source)
        if block:
            text = insert_before_endmodule(text, block)
        if control and control[0] == source:
            if text.count(control[1]) != 1:
                raise ValueError(f'{name}: control text must occur exactly once')
            text = text.replace(control[1], control[2])
        (work / source).write_text(text, encoding='utf-8')
    names = ('sram_stub.v', *SOURCES)
    (work / 'proof.sby').write_text(
        f'[options]\nmode {mode}\ndepth {depth}\n\n[engines]\nsmtbmc z3\n\n[script]\n'
        f'read -formal -sv {" ".join(names)}\nprep -top tt_um_khangelani_protocol_emulator\n\n'
        '[files]\n' + '\n'.join(names) + '\n', encoding='utf-8')
    env = {**os.environ}
    if Path('/opt/oss-cad-suite/bin').is_dir():
        env['PATH'] = env.get('PATH', '') + os.pathsep + '/opt/oss-cad-suite/bin'
    proc = subprocess.run(['sby', '-f', '-d', 'run', 'proof.sby'], cwd=work, env=env,
                          capture_output=True, text=True, timeout=600)
    (work / 'sby.log').write_text(proc.stdout + proc.stderr, encoding='utf-8')
    status = work / 'run/status'
    return status.read_text().split()[0] if status.is_file() else 'ERROR'


def main() -> int:
    ok = True
    result = run('invariants', 'prove', 4)
    print(f'invariants: {result} (expected PASS)')
    ok &= result == 'PASS'
    for name, control in CONTROLS.items():
        result = run(f'control-{name}', 'bmc', 10, control)
        print(f'control {name}: {result} (expected FAIL)')
        ok &= result == 'FAIL'
    print('PASS_COVERAGE_EXCLUSIONS_PROVED' if ok else 'FAIL_COVERAGE_EXCLUSIONS')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
