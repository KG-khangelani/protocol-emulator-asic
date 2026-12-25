# SPDX-License-Identifier: Apache-2.0
"""Host-Python verification & negative-control tests for G13 (E0090 / D93).

Runs entirely WITHOUT Docker so host CI / TeamCity can verify:
  1. Fuzzer determinism & 100% functional covergroup closure on tools/od128_sim.py.
  2. Retained evidence/E0090-verilator-coverage-and-bus-fuzzer/{README.md,result.json}
     schema, per-module Verilator coverage arithmetic, 0-mismatch proof, live
     deterministic trace replay parity, and 20-file production SRAM lock match.
  3. Fail-closed negative controls:
     - Deliberate 1-bit edge mismatch is detected immediately.
     - Unhit mandatory covergroup bin raises CoverageIncompleteError.
     - Tampered retained E0090/result.json (nonzero mismatch, bad production lock,
       fudged coverage percentage, or unexplained gap) is rejected.
     - Unclassified uncovered RTL point is flagged UNEXPLAINED_REACHABLE_GAP.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.dv_coverage_fuzzer.coverage_parser import (
    PRODUCTION_RTL_FILES,
    classify_uncovered_point,
    parse_coverage_dat,
)
from experiments.dv_coverage_fuzzer.covergroups import (
    COVERGROUP_SPEC,
    CoverageIncompleteError,
    FunctionalCoverageTracker,
)
from experiments.dv_coverage_fuzzer.fuzzer import DEFAULT_SEED, EDGE_STRUCT, _spi_abort_is_clean, generate_corpus
from experiments.dv_coverage_fuzzer.run_dv_coverage import (
    EVIDENCE_DIR,
    PASS_STATUS,
    verify_retained_evidence,
)
from tools.od128_sim import FAULTED, HALTED, RUN, WAITING, Od128Chip


def _replay_trace_on_sim(trace_bytes: bytes) -> tuple[int, int]:
    """Independently replay packed 8-byte edge records on a fresh Od128Chip."""
    assert len(trace_bytes) > 0 and len(trace_bytes) % EDGE_STRUCT.size == 0
    chip = Od128Chip()
    mismatches = 0
    edges = len(trace_bytes) // EDGE_STRUCT.size
    for idx in range(edges):
        rst_n, ena, ui_in, uio_in, exp_uo, exp_uio, exp_oe, _flags = EDGE_STRUCT.unpack_from(
            trace_bytes, idx * EDGE_STRUCT.size
        )
        out = chip.tick(rst_n=rst_n, ena=ena, ui_in=ui_in, uio_in=uio_in)
        if (out['uo_out'], out['uio_out'], out['uio_oe']) != (exp_uo, exp_uio, exp_oe):
            mismatches += 1
    return edges, mismatches


@pytest.mark.parametrize(
    ('uio_oe', 'state', 'expected'),
    (
        (0x00, RUN, True),
        (0x30, WAITING, True),
        (0x08, RUN, False),
        (0x38, WAITING, False),
        (0x00, HALTED, False),
        (0x00, FAULTED, False),
    ),
)
def test_spi_abort_requires_miso_release_and_live_rearm(uio_oe: int, state: int, expected: bool) -> None:
    """Abort coverage requires tri-stated MISO plus RUN/WAITING, while ignoring unrelated output enables."""
    assert _spi_abort_is_clean(uio_oe, state) is expected


def test_fuzzer_determinism_and_seed_sensitivity(tmp_path: Path) -> None:
    """Same seed produces byte-identical traces & covergroups; different seed diverges."""
    trace_a = tmp_path / 'a.bin'
    trace_b = tmp_path / 'b.bin'
    res_a = generate_corpus(seed=0x11223344, num_random_programs=12, steps_per_program=40, trace_path=trace_a)
    res_b = generate_corpus(seed=0x11223344, num_random_programs=12, steps_per_program=40, trace_path=trace_b)
    res_c = generate_corpus(seed=0x55667788, num_random_programs=12, steps_per_program=40, trace_path=None)

    assert res_a['total_edges'] == res_b['total_edges']
    assert res_a['trace_sha256'] == res_b['trace_sha256']
    assert trace_a.read_bytes() == trace_b.read_bytes()
    assert res_a['functional_coverage'] == res_b['functional_coverage']
    assert res_a['functional_coverage']['all_mandatory_hit'] is True
    assert res_a['functional_coverage']['overall_coverage_pct'] == 100.0
    assert res_a['trace_sha256'] != res_c['trace_sha256']


def test_retained_e0090_evidence_full_audit_and_live_replay() -> None:
    """Audit retained E0090 result.json/README.md + live full-corpus deterministic replay."""
    data = verify_retained_evidence(EVIDENCE_DIR, replay_fuzzer=True)
    assert data['status'] == PASS_STATUS
    assert data['verilator_simulation']['mismatches'] == 0
    assert data['verilator_simulation']['total_edges'] >= 200000
    assert data['fuzzer']['num_random_programs'] >= 200
    assert data['fuzzer']['master_seed'] == DEFAULT_SEED

    # Confirm all 8 covergroups & all 63 bins are hit 100%
    fc = data['functional_coverage']
    assert set(fc['covergroups'].keys()) == set(COVERGROUP_SPEC.keys())
    assert fc['total_bins'] == sum(len(v) for v in COVERGROUP_SPEC.values())
    assert fc['total_bins_hit'] == fc['total_bins']
    assert fc['overall_coverage_pct'] == 100.0

    # Confirm high structural Verilator coverage across all 5 src/*.v modules
    rtl = data['verilator_coverage']['production_rtl']
    assert set(rtl['modules'].keys()) == set(PRODUCTION_RTL_FILES)
    assert rtl['aggregate']['line']['pct'] >= 95.0
    assert rtl['aggregate']['branch']['pct'] >= 98.0
    assert rtl['aggregate']['toggle']['pct'] >= 99.0
    assert rtl['aggregate']['expr']['pct'] >= 94.0
    assert rtl['unexplained_gap_count'] == 0

    # Confirm README mentions key verifiable artifacts
    readme = (EVIDENCE_DIR / 'README.md').read_text(encoding='utf-8')
    assert PASS_STATUS in readme
    assert data['production']['profile_sha256'] in readme
    assert data['fuzzer']['trace_sha256'] in readme


def test_negative_control_deliberate_edge_mismatch_rejected(tmp_path: Path) -> None:
    """Negative control: flipping 1 bit in an expected output byte MUST be caught."""
    trace_path = tmp_path / 'sample.bin'
    generate_corpus(seed=0x20261207, num_random_programs=4, steps_per_program=20, trace_path=trace_path)
    prefix = bytearray(trace_path.read_bytes()[: 512 * EDGE_STRUCT.size])

    # Baseline clean prefix must match 0 mismatches
    edges, mismatches = _replay_trace_on_sim(bytes(prefix))
    assert edges == 512 and mismatches == 0

    # Flip bit 0 of exp_uo at edge 25 -> must report exact 1 mismatch!
    prefix[25 * EDGE_STRUCT.size + 4] ^= 0x01
    edges_bad, mismatches_bad = _replay_trace_on_sim(bytes(prefix))
    assert edges_bad == 512 and mismatches_bad == 1


def test_negative_control_unhit_mandatory_covergroup_bin_rejected() -> None:
    """Negative control: missing even a single mandatory covergroup bin MUST fail."""
    tracker = FunctionalCoverageTracker()
    # Hit every bin EXCEPT one mandatory bin
    for cg, bins in COVERGROUP_SPEC.items():
        for b_name, _ in bins:
            if (cg, b_name) != ('CG_ADVERSARIAL_BUS', 'i2c_stretch_timeout'):
                tracker.hit(cg, b_name)

    summary = tracker.summary()
    assert summary['all_mandatory_hit'] is False
    assert summary['covergroups']['CG_ADVERSARIAL_BUS']['unhit_bins'] == ['i2c_stretch_timeout']

    with pytest.raises(CoverageIncompleteError, match='CG_ADVERSARIAL_BUS.i2c_stretch_timeout'):
        tracker.assert_all_mandatory_hit()


def test_negative_control_tampered_retained_evidence_rejected(tmp_path: Path) -> None:
    """Negative controls: tampered E0090/result.json MUST fail verify_retained_evidence."""
    clean_data = json.loads((EVIDENCE_DIR / 'result.json').read_bytes())

    def make_tampered(name: str, mutate_fn) -> Path:
        d = tmp_path / name
        d.mkdir()
        shutil.copy(EVIDENCE_DIR / 'README.md', d / 'README.md')
        mutated = copy.deepcopy(clean_data)
        mutate_fn(mutated)
        (d / 'result.json').write_text(json.dumps(mutated, indent=2) + '\n', encoding='utf-8', newline='\n')
        return d

    # 1. Nonzero mismatch count
    d_mismatch = make_tampered('nonzero_mismatch', lambda m: m['verilator_simulation'].update(mismatches=1))
    with pytest.raises(ValueError, match='nonzero Verilator mismatches'):
        verify_retained_evidence(d_mismatch, replay_fuzzer=False)

    # 2. Tampered production profile hash
    d_prod = make_tampered('bad_prod_hash', lambda m: m['production'].update(profile_sha256='0' * 64))
    with pytest.raises(ValueError, match='production profile_sha256 mismatch'):
        verify_retained_evidence(d_prod, replay_fuzzer=False)

    # 3. Fudged coverage percentage
    def fudge_pct(m):
        m['verilator_coverage']['production_rtl']['modules']['src/m1_engine.v']['line']['pct'] = 100.0
    d_pct = make_tampered('fudged_pct', fudge_pct)
    with pytest.raises(ValueError, match='pct mismatch'):
        verify_retained_evidence(d_pct, replay_fuzzer=False)

    # 4. Unexplained reachable gap
    def add_gap(m):
        m['verilator_coverage']['production_rtl']['unexplained_gap_count'] = 1
    d_gap = make_tampered('unexplained_gap', add_gap)
    with pytest.raises(ValueError, match='unexplained reachable RTL coverage gaps'):
        verify_retained_evidence(d_gap, replay_fuzzer=False)

    # 5. Incomplete functional covergroup
    def drop_cg(m):
        m['functional_coverage']['all_mandatory_hit'] = False
    d_cg = make_tampered('drop_cg', drop_cg)
    with pytest.raises(ValueError, match='functional coverage incomplete'):
        verify_retained_evidence(d_cg, replay_fuzzer=False)


def test_coverage_parser_honest_classification_and_synthetic_dat(tmp_path: Path) -> None:
    """Verify coverage_parser handles synthetic coverage.dat and flags unknown gaps honestly."""
    unknown = classify_uncovered_point({
        'file': 'src/m1_engine.v',
        'line': 340,
        'metric': 'line',
        'comment': 'if',
    })
    assert unknown['category'] == 'UNEXPLAINED_REACHABLE_GAP'

    dat = tmp_path / 'synthetic.dat'
    dat.write_text(
        "# SystemC::Coverage-3\n"
        "C '\x01f\x02src/m1_input_sync.v\x01l\x029\x01page\x02v_line/m1_input_sync\x01o\x02block\x01t\x02line' 10\n"
        "C '\x01f\x02src/m1_engine.v\x01l\x02340\x01page\x02v_line/m1_engine\x01o\x02if\x01t\x02line' 0\n",
        encoding='utf-8',
        newline='\n',
    )
    parsed = parse_coverage_dat(dat)
    rtl = parsed['production_rtl']
    assert rtl['modules']['src/m1_input_sync.v']['line'] == {'covered': 1, 'total': 1, 'pct': 100.0}
    assert rtl['modules']['src/m1_engine.v']['line'] == {'covered': 0, 'total': 1, 'pct': 0.0}
    assert rtl['unexplained_gap_count'] == 1
    assert rtl['uncovered_points'][0]['category'] == 'UNEXPLAINED_REACHABLE_GAP'


def test_coverage_parser_counts_points_containing_verilog_literals(tmp_path: Path) -> None:
    """A never-hit point whose text holds an apostrophe must be counted, and no point may be skipped."""
    dat = tmp_path / 'literal.dat'
    point = (
        "C '\x01f\x02src/m1_engine.v\x01l\x02{line}\x01page\x02v_expr/m1_engine"
        "\x01o\x02((pc <= 8'hfd)==0) => 0\x01t\x02expr' 0\n"
    )
    dat.write_text(point.format(line=318) + point.format(line=999), encoding='utf-8', newline='\n')
    rtl = parse_coverage_dat(dat)['production_rtl']
    assert rtl['aggregate']['expr'] == {'covered': 0, 'total': 2, 'pct': 0.0}
    assert [u['category'] for u in rtl['uncovered_points']] == [
        'CAPACITY_BOUND_INVARIANT', 'UNEXPLAINED_REACHABLE_GAP']

    whole = point.format(line=318)
    for broken in ("C '\x01f\x02src/m1_engine.v 0\n", "C '' 0\n", whole.replace('src/m1_engine.v', ''),
                   whole.replace('\x01l\x02318', ''), whole.replace('v_expr', 'v_new').replace('t\x02expr', 't\x02new')):
        dat.write_text(broken, encoding='utf-8', newline='\n')
        with pytest.raises(ValueError, match='unparsed coverage point'):
            parse_coverage_dat(dat)
