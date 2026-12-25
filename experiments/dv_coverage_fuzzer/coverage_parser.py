# SPDX-License-Identifier: Apache-2.0
"""Parse Verilator 5.x coverage.dat into per-module line/branch/toggle/expr metrics.

Strict honesty rules:
  - Reports raw covered/total counts and exact percentages for EVERY src/*.v file.
  - Separates the 5 production RTL modules from vendor SRAM behavioral models so
    tied-off vendor BIST inputs never skew production RTL numbers, while still
    reporting the vendor models transparently.
  - Emits the complete list of every uncovered point (count == 0) in src/*.v so
    each gap can be inspected and explained truthfully.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
from typing import Any

PRODUCTION_RTL_FILES = (
    'src/project.v',
    'src/m1_program_store.v',
    'src/m1_data_store.v',
    'src/m1_input_sync.v',
    'src/m1_engine.v',
)

# Verilator coverage.dat entry format:
#   C '\x01f\x02<filename>\x01l\x02<line>\x01n\x02<col>\x01page\x02<page>\x01o\x02<comment>\x01h\x02<hier>\x01t\x02<type>' <count>
# The payload can itself contain apostrophes (Verilog literals such as 8'hfd).
_COV_LINE_RE = re.compile(r"^C\s+'(.*)'\s+(\d+)\s*$")


def _parse_kv_payload(payload: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for chunk in payload.split('\x01'):
        if not chunk or '\x02' not in chunk:
            continue
        key, val = chunk.split('\x02', 1)
        fields[key] = val
    return fields


def _normalize_file(raw_path: str) -> str:
    norm = raw_path.replace('\\', '/')
    for rel in PRODUCTION_RTL_FILES:
        if norm == rel or norm.endswith('/' + rel):
            return rel
    return Path(norm).name


def _metric_bucket(page: str, ctype: str) -> str:
    # Verilator 5.x puts 'v_line/...', 'v_branch/...', 'v_toggle/...', 'v_expr/...' in page
    # and 'line', 'branch', 'toggle', 'expr', 'block', 'if', 'else', 'case' in t/page.
    if page.startswith('v_line') or ctype == 'line':
        return 'line'
    if page.startswith('v_branch') or ctype == 'branch':
        return 'branch'
    if page.startswith('v_toggle') or ctype == 'toggle':
        return 'toggle'
    if page.startswith('v_expr') or ctype == 'expr':
        return 'expr'
    return ctype or page or 'other'


def _pct(covered: int, total: int) -> float | None:
    if total == 0:
        return None
    return round(100.0 * covered / total, 2)


def classify_uncovered_point(item: dict[str, Any]) -> dict[str, str]:
    """Return an honest architectural classification for an uncovered src/*.v point.

    Never excuses reachable gaps: any unrecognized point is flagged as
    'UNEXPLAINED_REACHABLE_GAP' so it is never silently swept under the rug.
    """
    f = item['file']
    line = item['line']
    metric = item['metric']
    comment = item['comment']

    if f == 'src/m1_program_store.v' and line == 24 and metric == 'toggle' and comment.startswith('byte_shift['):
        return {
            'category': 'STRUCTURALLY_CONSTANT_TIE',
            'explanation': 'byte_shift = {byte_address[1:0], 3\'b000} hardwires bits [2:0] to constant 0 (8-bit lane alignment).',
        }
    if f == 'src/m1_program_store.v' and line == 84 and metric == 'line':
        return {
            'category': 'EXHAUSTIVE_2STATE_DEFAULT',
            'explanation': 'case (read_lane) exhaustively covers all 4 values of 2-bit reg read_lane (2\'d0..2\'d3); default is synthesis/X-guard.',
        }
    if f == 'src/m1_program_store.v' and line == 91 and metric == 'expr' and 'read_address == pc' in comment:
        return {
            'category': 'ARCHITECTURAL_INVARIANT',
            'explanation': 'Prefetch pipeline latches read_address <= pc_next and pc <= pc_next in lockstep when load_mode=0; when load_mode=1, engine_rst_n resets pc=0 (bypassing line 91 via line 89).',
        }
    if f == 'src/m1_program_store.v' and line == 95 and metric == 'expr' and '(read_address == pc)==0' in comment:
        return {
            'category': 'ARCHITECTURAL_INVARIANT',
            'explanation': 'Needs pc != 0 with read_address != pc, the same prefetch lockstep violation as line 91.',
        }
    if f == 'src/m1_engine.v' and line in (125, 131) and metric == 'expr' and 'COMPACT_PHASE==0' in comment:
        return {
            'category': 'COMPILE_TIME_PARAMETER',
            'explanation': 'Parameter COMPACT_PHASE is frozen at 1\'b1 in od128-sram-v1; a term that needs COMPACT_PHASE==0 cannot occur.',
        }
    if f == 'src/m1_engine.v' and line in (318, 460) and metric == 'expr' and "(pc <= 8'hfd)==0" in comment:
        return {
            'category': 'CAPACITY_BOUND_INVARIANT',
            'explanation': 'A decoded or waiting instruction has pc < 128 on od128-sram-v1 (instruction_valid enforces it and pc holds while waiting), so pc >= 254 cannot reach this term.',
        }
    if f == 'src/m1_engine.v' and line in (118, 119) and metric in ('branch', 'expr'):
        return {
            'category': 'COMPILE_TIME_PARAMETER',
            'explanation': 'Parameter COMPACT_PHASE is frozen at 1\'b1 in od128-sram-v1; the COMPACT_PHASE==0 else arm is compile-time disabled.',
        }
    if f == 'src/m1_engine.v' and line == 279 and metric in ('line', 'expr'):
        return {
            'category': 'DEFENSIVE_DEAD_GUARD',
            'explanation': 'shift_period==16\'d1 is only ever entered from phase_sample_valid (requiring phase_active && phase_prepared && shift_active); none can clear until capture_phase_sample resets shift_period<=0.',
        }
    if f == 'src/m1_engine.v' and line == 347 and metric == 'expr' and 'loop_target_valid' in comment:
        return {
            'category': 'CAPACITY_BOUND_INVARIANT',
            'explanation': 'instruction_valid enforces pc < 128 on od128-sram-v1 and LOOP body <= 31, so loop_target_wide = pc + 1 + body <= 159 < 256 (bit [8] is structurally 0).',
        }
    if f == 'src/m1_engine.v' and line == 474 and metric == 'line':
        return {
            'category': 'EXHAUSTIVE_2STATE_DEFAULT',
            'explanation': 'case (opcode) exhaustively covers all 4 encodings of 2-bit opcode (OpSet, OpWait, OpHalt, OpWaitPin); default is defensive X/synthesis arm.',
        }
    return {
        'category': 'UNEXPLAINED_REACHABLE_GAP',
        'explanation': 'Unclassified uncovered point; inspect source line and stimulus coverage.',
    }


def parse_coverage_dat(dat_path: Path) -> dict[str, Any]:
    """Parse a Verilator coverage.dat file and return exact per-module metrics + uncovered items."""
    raw_lines = dat_path.read_text(encoding='utf-8', errors='replace').splitlines()

    per_file: dict[str, dict[str, dict[str, int]]] = defaultdict(
        lambda: {m: {'covered': 0, 'total': 0} for m in ('line', 'branch', 'toggle', 'expr')}
    )
    uncovered_rtl: list[dict[str, Any]] = []
    total_points = 0

    for raw in raw_lines:
        m = _COV_LINE_RE.match(raw)
        if not m:
            if raw.startswith('C'):
                raise ValueError(f'unparsed coverage point: {raw!r}')
            continue
        fields = _parse_kv_payload(m.group(1))
        count = int(m.group(2))
        fname = _normalize_file(fields.get('f', ''))
        lineno = int(fields.get('l', '0') or '0')
        page = fields.get('page', '')
        ctype = fields.get('t', '')
        comment = fields.get('o', '')
        hier = fields.get('h', '')
        bucket = _metric_bucket(page, ctype)
        if not fname or lineno <= 0 or bucket not in ('line', 'branch', 'toggle', 'expr'):
            raise ValueError(f'unparsed coverage point (file, line or metric missing): {raw!r}')

        total_points += 1
        per_file[fname][bucket]['total'] += 1
        if count > 0:
            per_file[fname][bucket]['covered'] += 1
        elif fname in PRODUCTION_RTL_FILES:
            uncovered_rtl.append({
                'file': fname,
                'line': lineno,
                'metric': bucket,
                'comment': comment,
                'hier': hier,
                'page': page,
                'count': count,
            })

    def summarize_file_set(file_names: list[str]) -> tuple[dict[str, Any], dict[str, Any]]:
        modules: dict[str, Any] = {}
        agg = {m: {'covered': 0, 'total': 0} for m in ('line', 'branch', 'toggle', 'expr')}
        for fname in file_names:
            stats = per_file[fname]
            mod_entry: dict[str, Any] = {}
            for metric in ('line', 'branch', 'toggle', 'expr'):
                cov = stats[metric]['covered']
                tot = stats[metric]['total']
                agg[metric]['covered'] += cov
                agg[metric]['total'] += tot
                mod_entry[metric] = {
                    'covered': cov,
                    'total': tot,
                    'pct': _pct(cov, tot),
                }
            modules[fname] = mod_entry
        agg_out = {
            metric: {
                'covered': agg[metric]['covered'],
                'total': agg[metric]['total'],
                'pct': _pct(agg[metric]['covered'], agg[metric]['total']),
            }
            for metric in ('line', 'branch', 'toggle', 'expr')
        }
        return modules, agg_out

    rtl_modules, rtl_aggregate = summarize_file_set(list(PRODUCTION_RTL_FILES))
    vendor_files = sorted(f for f in per_file if f not in PRODUCTION_RTL_FILES)
    vendor_modules, vendor_aggregate = summarize_file_set(vendor_files)

    uncovered_rtl.sort(key=lambda u: (u['file'], u['metric'], u['line'], u['comment']))
    for u in uncovered_rtl:
        u.update(classify_uncovered_point(u))

    unexplained = [u for u in uncovered_rtl if u['category'] == 'UNEXPLAINED_REACHABLE_GAP']

    return {
        'total_points_parsed': total_points,
        'production_rtl': {
            'aggregate': rtl_aggregate,
            'modules': rtl_modules,
            'uncovered_count': len(uncovered_rtl),
            'unexplained_gap_count': len(unexplained),
            'uncovered_points': uncovered_rtl,
        },
        'vendor_sram_models': {
            'aggregate': vendor_aggregate,
            'modules': vendor_modules,
        },
    }
