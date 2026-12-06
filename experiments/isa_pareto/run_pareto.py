# SPDX-License-Identifier: Apache-2.0
"""Matched 10-variant IHP 130 nm SG13CMOS5L ISA ablation and Pareto frontier study (E0072).

Uses the exact E0049 nominal mapping recipe (Yosys 0.69 + ABC + pinned SG13CMOS5L Liberty
files + real RM_IHPSG13_1P_256x32_c2_bm_bist SRAM macro) on isolated copies of production
RTL under build/. Zero edits to production src/ or tools/production-profile.json.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path.cwd().resolve()
sys.path.insert(0, str(ROOT / 'tools'))
from production_sram import verify

TOP = 'tt_um_khangelani_protocol_emulator'
MACRO = 'RM_IHPSG13_1P_256x32_c2_bm_bist'


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def replace_once(text: str, old: str, new: str, label: str) -> str:
    cnt = text.count(old)
    check(cnt == 1, f'{label}: expected 1 match for snippet, found {cnt}: {old!r}')
    return text.replace(old, new, 1)


def make_variant_engine(orig: str, variant: str) -> str:
    """Return an isolated modified copy of m1_engine.v for the named ISA variant."""
    s = orig
    if variant == 'reference':
        return s

    if variant == 'no_open_drain':
        s = replace_once(
            s,
            'wire serial_open_drain = !instruction_shift_burst && instruction[0];',
            'wire serial_open_drain = 1\'b0;',
            variant,
        )
        s = replace_once(
            s,
            'wire shift_manual_valid = !instruction_shift_burst &&\n                              (instruction[20:2] == 19\'d0);',
            'wire shift_manual_valid = !instruction_shift_burst &&\n                              (instruction[20:2] == 19\'d0) && !instruction[0];',
            variant,
        )
        s = replace_once(
            s,
            '!instruction[2] &&',
            '!instruction[2] && !instruction[0] &&',
            variant,
        )
        return s

    if variant == 'no_timeout_skip':
        s = replace_once(
            s,
            'wire wait_pin_valid = instruction[24] ? !instruction[25] :\n                          (instruction[23:16] == 8\'d0);',
            'wire wait_pin_valid = !instruction[25] &&\n                          (instruction[24] || (instruction[23:16] == 8\'d0));',
            variant,
        )
        s = replace_once(s, 'wait_timeout_skip_next = instruction[25];', 'wait_timeout_skip_next = 1\'b0;', variant)
        return s

    if variant == 'no_burst':
        # Cleanly remove SHIFT_BURST: disable burst decode, sweep shift_tx_slot and 15 upper bits of shift_period!
        s = replace_once(s, 'wire instruction_shift_burst = instruction[21];', 'wire instruction_shift_burst = 1\'b0;', variant)
        s = replace_once(s, 'wire [15:0] instruction_shift_period = instruction[20:5];', 'wire [15:0] instruction_shift_period = 16\'d0;', variant)
        s = replace_once(s, 'shift_tx_slot_next = ~shift_tx_slot;', 'shift_tx_slot_next = 1\'b0;', variant)
        # Ensure synthesis proves shift_period[15:1] is permanently 0 (only 0 or 1 for SAMPLE delay)
        s = replace_once(
            s,
            'shift_period_next = instruction_shift_burst ?\n                                                        instruction_shift_period : 16\'d0;',
            'shift_period_next = 16\'d0;',
            variant,
        )
        return s

    if variant == 'no_timeout_jump':
        s = replace_once(
            s,
            'wire wait_pin_valid = instruction[24] ? !instruction[25] :\n                          (instruction[23:16] == 8\'d0);',
            'wire wait_pin_valid = !instruction[24] && (instruction[23:16] == 8\'d0);',
            variant,
        )
        s = replace_once(s, 'wait_timeout_jump_next = instruction[24];', 'wait_timeout_jump_next = 1\'b0;', variant)
        s = replace_once(s, 'wait_failure_pc_next = instruction[23:16];', 'wait_failure_pc_next = 8\'d0;', variant)
        s = replace_once(
            s,
            'if (instruction[24])\n                                        abort_to(instruction[23:16]);',
            'if (1\'b0)\n                                        abort_to(8\'d0);',
            variant,
        )
        return s

    if variant == 'no_phase':
        s = replace_once(
            s,
            'wire phase_drive_word = instruction[29] && !instruction[21] &&\n                            (instruction[20:19] == 2\'b01);',
            'wire phase_drive_word = 1\'b0;',
            variant,
        )
        s = replace_once(
            s,
            'wire phase_sample_word = instruction[29] && !instruction[21] &&\n                             (instruction[20:19] == 2\'b10);',
            'wire phase_sample_word = 1\'b0;',
            variant,
        )
        return s

    if variant == 'no_loop':
        s = replace_once(
            s,
            'wire loop_valid = instruction[29] && (instruction[28:24] != 5\'d0) &&\n                      (instruction[23:8] == 16\'d0);',
            'wire loop_valid = 1\'b0;',
            variant,
        )
        return s

    if variant == 'minimal_complete_7op':
        # Ablate BOTH SHIFT_BURST and SHIFT_STEP: keep SET, WAIT, WAIT_PIN, LOOP, DRIVE, SAMPLE, HALT.
        # All 10 protocol families still fit <= 128 words via DRIVE + SAMPLE(delay=0)!
        s = replace_once(s, 'wire instruction_shift_burst = instruction[21];', 'wire instruction_shift_burst = 1\'b0;', variant)
        s = replace_once(s, 'wire [15:0] instruction_shift_period = instruction[20:5];', 'wire [15:0] instruction_shift_period = 16\'d0;', variant)
        s = replace_once(
            s,
            'wire shift_valid = instruction[29] &&\n                       (instruction[27:25] != instruction[24:22]) &&\n                       (shift_manual_valid || shift_burst_valid);',
            'wire shift_valid = 1\'b0;',
            variant,
        )
        s = replace_once(s, 'shift_tx_slot_next = ~shift_tx_slot;', 'shift_tx_slot_next = 1\'b0;', variant)
        s = replace_once(
            s,
            'shift_period_next = instruction_shift_burst ?\n                                                        instruction_shift_period : 16\'d0;',
            'shift_period_next = 16\'d0;',
            variant,
        )
        return s

    if variant == 'gpio_only_5op_floor':
        # Pure timed-GPIO SRAM core: SET, WAIT, WAIT_PIN, LOOP, HALT only (no serial shifter).
        s = replace_once(s, 'wire instruction_shift_burst = instruction[21];', 'wire instruction_shift_burst = 1\'b0;', variant)
        s = replace_once(s, 'wire [15:0] instruction_shift_period = instruction[20:5];', 'wire [15:0] instruction_shift_period = 16\'d0;', variant)
        s = replace_once(
            s,
            'wire shift_valid = instruction[29] &&\n                       (instruction[27:25] != instruction[24:22]) &&\n                       (shift_manual_valid || shift_burst_valid);',
            'wire shift_valid = 1\'b0;',
            variant,
        )
        s = replace_once(
            s,
            'wire phase_drive_word = instruction[29] && !instruction[21] &&\n                            (instruction[20:19] == 2\'b01);',
            'wire phase_drive_word = 1\'b0;',
            variant,
        )
        s = replace_once(
            s,
            'wire phase_sample_word = instruction[29] && !instruction[21] &&\n                             (instruction[20:19] == 2\'b10);',
            'wire phase_sample_word = 1\'b0;',
            variant,
        )
        return s

    if variant == 'council_non_abort_waitpin':
        # Backwards-compatible 0-extra-FF extension: WAIT_PIN bits [25:24] == 2'b11 performs a
        # loop-exiting branch to destination[23:16] WITHOUT clearing shift_active/phase_active!
        # Breaks the Abort-Coupling Obstruction for arbitrary-TX0 externally clocked SPI targets.
        s = replace_once(
            s,
            'wire wait_pin_valid = instruction[24] ? !instruction[25] :\n                          (instruction[23:16] == 8\'d0);',
            'wire wait_pin_valid = instruction[24] ? 1\'b1 :\n                          (instruction[23:16] == 8\'d0);',
            variant,
        )
        s = replace_once(
            s,
            '    task automatic abort_to(input reg [7:0] destination);\n        begin\n'
            '            pc_next = destination;\n'
            '            state_next = Run;\n'
            '            wait_left_next = 16\'d0;\n'
            '            wait_is_input_next = 1\'b0;\n'
            '            wait_timeout_skip_next = 1\'b0;\n'
            '            wait_timeout_jump_next = 1\'b0;\n'
            '            wait_failure_pc_next = 8\'d0;\n'
            '            loop_active_next = 1\'b0;\n'
            '            loop_remaining_next = 8\'d0;\n'
            '            loop_start_next = 8\'d0;\n'
            '            loop_end_next = 8\'d0;\n'
            '            shift_active_next = 1\'b0;\n'
            '            shift_bits_done_next = 3\'d0;\n'
            '            shift_period_next = 16\'d0;\n'
            '            phase_active_next = 1\'b0;\n'
            '            phase_prepared_next = 1\'b0;\n'
            '        end\n    endtask',
            '    task automatic abort_to(input reg [7:0] destination, input reg preserve_shift);\n        begin\n'
            '            pc_next = destination;\n'
            '            state_next = Run;\n'
            '            wait_left_next = 16\'d0;\n'
            '            wait_is_input_next = 1\'b0;\n'
            '            wait_timeout_skip_next = 1\'b0;\n'
            '            wait_timeout_jump_next = 1\'b0;\n'
            '            wait_failure_pc_next = 8\'d0;\n'
            '            loop_active_next = 1\'b0;\n'
            '            loop_remaining_next = 8\'d0;\n'
            '            loop_start_next = 8\'d0;\n'
            '            loop_end_next = 8\'d0;\n'
            '            if (!preserve_shift) begin\n'
            '                shift_active_next = 1\'b0;\n'
            '                shift_bits_done_next = 3\'d0;\n'
            '                shift_period_next = 16\'d0;\n'
            '                phase_active_next = 1\'b0;\n'
            '                phase_prepared_next = 1\'b0;\n'
            '            end\n'
            '        end\n    endtask',
            variant,
        )
        s = replace_once(
            s,
            'abort_to(wait_failure_pc);',
            'abort_to(wait_failure_pc, wait_timeout_skip);',
            variant,
        )
        s = replace_once(
            s,
            'abort_to(instruction[23:16]);',
            'abort_to(instruction[23:16], instruction[25]);',
            variant,
        )
        return s

    raise ValueError(f'unknown variant: {variant}')


VARIANTS = [
    ('reference', 'Production od128-sram-v1 (9 ops, baseline calibration)', '10/10'),
    ('no_open_drain', 'Ablate serial open-drain mode bit', '6/10 (loses I2C, 1-Wire TX, PS/2 & Manchester open-drain RX)'),
    ('no_timeout_skip', 'Ablate legacy WAIT_PIN(on_timeout=skip)', '9/10 (loses non-destructive mid-shift skip for Manchester TX/CDR RX)'),
    ('no_burst', 'Ablate SHIFT_BURST + shift_tx_slot + shift_period[15:1]', '10/10 (UART grows 8w -> 17w/18w; zero protocol families lost)'),
    ('no_timeout_jump', 'Ablate WAIT_PIN(on_timeout=label) + abort_to', '5/10 (loses I2C, PS/2, Manchester RX, SPI target, Event programs)'),
    ('no_phase', 'Ablate DRIVE + SAMPLE split-phase + aux mask', '8/10 (loses SPI 4-mode held envelope & IEEE 1149.1 JTAG TAP)'),
    ('no_loop', 'Ablate hardware LOOP (25 FFs)', '4/10 (I2C, JTAG, 1-Wire overflow 128w; loses SPI target poll loops)'),
    ('minimal_complete_7op', 'od128-min: ablate SHIFT_BURST + SHIFT_STEP (7 ops)', '10/10 (all 10 families fit <=128w via DRIVE+SAMPLE; UART 18w/19w, I2C 97w, PS/2 25w, ManRX 73w)'),
    ('gpio_only_5op_floor', 'Pure 5-op timed-GPIO SRAM floor (no serial shifter)', '2/10 literal-only (waveforms/event programs/literal SPI; no dynamic TX/RX)'),
    ('council_non_abort_waitpin', 'Extension: WAIT_PIN[25:24]=2b11 shift-preserving branch', '10/10 + unlocks dynamic-TX0 SPI target (breaks Abort-Coupling Obstruction)'),
]


def prepare(out: Path) -> None:
    verify(ROOT)
    profile = json.loads((ROOT / 'tools/production-profile.json').read_bytes())
    out.mkdir(parents=True, exist_ok=False)
    manifest = {}
    for name, desc, coverage in VARIANTS:
        vdir = out / name
        vdir.mkdir()
        files = {}
        for rel, expected in profile['files_sha256'].items():
            if not rel.endswith(('.v', '.vh')):
                continue
            raw = (ROOT / rel).read_bytes()
            check(sha(raw) == expected, f'locked file mismatch: {rel}')
            if rel == 'src/m1_engine.v':
                mod = make_variant_engine(raw.decode('utf-8'), name).encode('utf-8')
                if name != 'reference':
                    check(mod != raw, f'{name} did not modify m1_engine.v')
                raw = mod
            fname = Path(rel).name
            (vdir / fname).write_bytes(raw)
            files[fname] = sha(raw)
        manifest[name] = {'description': desc, 'protocol_coverage': coverage, 'files': files}
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(f'Prepared {len(VARIANTS)} isolated variants in {out}', flush=True)


def parse_liberty_cells(path: Path) -> dict[str, tuple[float, bool]]:
    text = path.read_text(encoding='utf-8')
    headers = list(re.finditer(r'(?m)^\s*cell\s*\(\s*"?([\w]+)"?\s*\)\s*\{', text))
    table: dict[str, tuple[float, bool]] = {}
    for i, match in enumerate(headers):
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        body = text[match.end():end]
        area = re.search(r'(?m)^\s*area\s*:\s*([\d.]+)\s*;', body)
        seq = re.search(r'(?m)^\s*(?:ff|ff_bank|latch)\s*\(', body)
        if area:
            table[match.group(1)] = (float(area.group(1)), bool(seq))
    return table


def map_all(out: Path) -> None:
    manifest = json.loads((out / 'manifest.json').read_bytes())
    prior = json.loads((ROOT / 'evidence/E0042-sram-prefetch-screen/mapped/verification.json').read_bytes())
    libs = [Path(p) for p in prior['libraries'] if p.endswith(('stdcell_typ_1p20V_25C.lib',
                                                              MACRO + '_typ_1p20V_25C.lib'))]
    check(len(libs) == 2, 'nominal library pair missing')
    std = next(p for p in libs if 'stdcell' in p.name)
    macro = next(p for p in libs if MACRO in p.name)
    for p in libs:
        check(sha(p.read_bytes()) == prior['libraries'][str(p)]['sha256'], f'library SHA mismatch: {p}')
    table = parse_liberty_cells(std) | parse_liberty_cells(macro)
    check(MACRO in table and len(table) > 50, 'Liberty cell area table incomplete')

    report = {
        'schema': 'protocol-emulator-isa-pareto-v1',
        'started_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'Matched IHP 130 nm SG13CMOS5L nominal cell mapping (Yosys 0.69 + ABC + real SRAM macro); synthesis only, no placement/routing.',
        'reference_libraries': {p.name: sha(p.read_bytes()) for p in libs},
        'yosys': subprocess.check_output(['yosys', '-V'], text=True).strip(),
        'variants': {},
    }

    for name, info in manifest.items():
        d = out / name
        files = info['files']
        check(all(sha((d / n).read_bytes()) == h for n, h in files.items()), f'copied sources mismatch: {name}')
        stats = d / 'stat.json'
        commands = [
            f'read_verilog -lib {d / (MACRO + ".vh")}',
            'read_verilog -sv -DSYNTHESIS ' + ' '.join(str(d / n) for n in files if n.endswith('.v')),
            f'hierarchy -check -top {TOP}',
            f'synth -flatten -noabc -top {TOP}',
            'check -assert',
            f'dfflibmap -liberty {std}',
            f'abc -liberty {std}',
            'clean',
            f'tee -o {stats} stat -json -top {TOP} -liberty {std} -liberty {macro}',
        ]
        ys = d / 'map.ys'
        ys.write_text('\n'.join(commands) + '\n', encoding='utf-8')
        with (d / 'map.log').open('wb') as log:
            proc = subprocess.run(['yosys', '-Q', '-s', str(ys)], stdout=log, stderr=subprocess.STDOUT, timeout=180)
        check(proc.returncode == 0, f'{name} Yosys mapping failed; see {d / "map.log"}')
        stat = json.loads(stats.read_bytes())['modules']['\\' + TOP]
        counts = {n.lstrip('\\'): c for n, c in stat['num_cells_by_type'].items()}
        counts.pop('$scopeinfo', 0)
        unknown = set(counts) - set(table)
        check(not unknown and counts.get(MACRO) == 1, f'{name}: unknown cells {unknown} or SRAM missing')
        std_area = sum(table[k][0] * c for k, c in counts.items() if k != MACRO)
        macro_area = table[MACRO][0]
        seq_cells = sum(c for k, c in counts.items() if k != MACRO and table[k][1])
        std_cells = sum(counts.values()) - 1
        report['variants'][name] = {
            'description': info['description'],
            'protocol_coverage': info['protocol_coverage'],
            'std_cells': std_cells,
            'sequential_cells': seq_cells,
            'std_cell_area_um2': round(std_area, 4),
            'macro_area_um2': macro_area,
            'total_um2': round(std_area + macro_area, 4),
            'm1_engine_sha256': files['m1_engine.v'],
        }
        print(f"{name:26s}: {std_cells:4d} cells | {seq_cells:3d} FFs | "
              f"logic={std_area:10.4f} um2 | total={std_area+macro_area:10.4f} um2", flush=True)

    ref = report['variants']['reference']
    # Calibration check: reference MUST match E0049's published nominal CMOS5L mapping!
    check(ref['sequential_cells'] == 353, f"calibration FF mismatch: {ref['sequential_cells']}")
    check(abs(ref['std_cell_area_um2'] - 44717.8158) < 1e-3, f"calibration std_cell area mismatch: {ref['std_cell_area_um2']}")
    for name, row in report['variants'].items():
        row['delta_std_area_um2'] = round(row['std_cell_area_um2'] - ref['std_cell_area_um2'], 4)
        row['delta_std_pct'] = round(100.0 * (row['std_cell_area_um2'] - ref['std_cell_area_um2']) / ref['std_cell_area_um2'], 4)
        row['delta_total_pct'] = round(100.0 * (row['total_um2'] - ref['total_um2']) / ref['total_um2'], 4)
        row['delta_ffs'] = row['sequential_cells'] - ref['sequential_cells']

    report['status'] = 'PASS_MATCHED_CMOS5L_ISA_PARETO'
    report['ended_utc'] = datetime.now(timezone.utc).isoformat()
    (out / 'pareto_report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(report['status'], out / 'pareto_report.json', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'map'))
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    out = args.out.resolve()
    check(out.is_relative_to(ROOT / 'build'), 'output must be under build/')
    (prepare if args.action == 'prepare' else map_all)(out)
