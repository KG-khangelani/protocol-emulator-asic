# SPDX-License-Identifier: Apache-2.0
"""Run full-ISA differential fuzzer (Icarus/Verilator/submitted netlist) + SymbiYosys Z3 proofs."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.assembler import json_bytes
from tools.production_sram import verify

HERE = Path(__file__).resolve().parent
DEFAULT_G4_ZIP = ROOT / 'evidence/E0047-g4-submission-candidate/ci-43543626249/14094673928.zip'
NETLIST_MEMBER = 'tt_submission/tt_um_khangelani_protocol_emulator.v'


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_cmd(cmd: list[str], out: Path, label: str, timeout: int, env=None, expect_rc: int | None = 0) -> dict:
    log = out / f'{label}.log'
    rec = {'command': cmd, 'started_utc': datetime.now(timezone.utc).isoformat()}
    t0 = time.monotonic()
    with log.open('wb') as stream:
        proc = subprocess.run(cmd, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout)
    rec['returncode'] = proc.returncode
    rec['elapsed_seconds'] = round(time.monotonic() - t0, 4)
    rec['log_sha256'] = digest(log)
    if expect_rc is not None:
        require(proc.returncode == expect_rc, f'{label}: rc={proc.returncode} != {expect_rc}; see {log}')
    else:
        require(proc.returncode != 0, f'{label}: expected nonzero rc (mutant must fail!), got 0')
    rec['status'] = 'PASS_EXPECTED_FAIL' if expect_rc is None else 'PASS'
    return rec


def run_formal_theorems(out: Path) -> dict:
    fdir = out / 'formal'
    fdir.mkdir(parents=True)
    # 1. Production m1_engine.v: unbounded prove + reachability cover
    prove_sby = fdir / 'theorems.sby'
    prove_sby.write_text(
        "[tasks]\nprove\ncover\n\n"
        "[options]\nprove: mode prove\nprove: depth 6\ncover: mode cover\ncover: depth 8\n\n"
        "[engines]\nsmtbmc z3\n\n"
        "[script]\n"
        "read -formal m1_engine.v\n"
        "read -formal formal_isa_theorems.sv\n"
        "prep -top m1_isa_theorems_formal\n\n"
        "[files]\n"
        f"{ROOT / 'src/m1_engine.v'}\n"
        f"{HERE / 'formal_isa_theorems.sv'}\n",
        encoding='utf-8',
    )
    prove_rec = run_cmd(['sby', '-f', '-d', str(fdir / 'prove'), str(prove_sby), 'prove'], fdir, 'sby-prove', 300)
    cover_rec = run_cmd(['sby', '-f', '-d', str(fdir / 'cover'), str(prove_sby), 'cover'], fdir, 'sby-cover', 300)

    # 2. Deliberate mutant: clear shift_active on on_timeout=skip -> Z3 MUST reject!
    mutant_v = fdir / 'm1_engine_mutant.v'
    orig = (ROOT / 'src/m1_engine.v').read_text(encoding='utf-8')
    target = "else if (instruction[25] && !loop_active && (pc <= 8'd253))\n                                        pc_next = pc + 8'd2;"
    mutated = "else if (instruction[25] && !loop_active && (pc <= 8'd253)) begin\n                                        pc_next = pc + 8'd2; shift_active_next = 1'b0;\n                                    end"
    require(orig.count(target) == 1, 'mutant hook not unique in m1_engine.v')
    mutant_v.write_text(orig.replace(target, mutated), encoding='utf-8')
    mut_sby = fdir / 'mutant.sby'
    mut_sby.write_text(
        "[options]\nmode prove\ndepth 6\n\n"
        "[engines]\nsmtbmc z3\n\n"
        "[script]\n"
        "read -formal m1_engine_mutant.v\n"
        "read -formal formal_isa_theorems.sv\n"
        "prep -top m1_isa_theorems_formal\n\n"
        "[files]\n"
        f"{mutant_v}\n"
        f"{HERE / 'formal_isa_theorems.sv'}\n",
        encoding='utf-8',
    )
    mut_rec = run_cmd(['sby', '-f', '-d', str(fdir / 'mutant'), str(mut_sby)], fdir, 'sby-mutant', 300, expect_rc=None)
    mut_log = (fdir / 'sby-mutant.log').read_text(encoding='utf-8')
    require('Assert failed' in mut_log or 'FAIL' in mut_log, 'mutant log did not report assertion failure')
    return {
        'prove': prove_rec,
        'cover': cover_rec,
        'mutant_falsification': mut_rec,
        'theorems': [
            'T1: WAIT_PIN(timeout=0, on_timeout=skip) outside LOOP preserves all shift & phase registers (k-induction PASS)',
            'T2: LOOP(count=0, end=L) outside LOOP jumps to pc+1+body in 1 cycle & preserves shift/phase (k-induction PASS)',
            'T3: WAIT_PIN(on_timeout=label) clears loop/shift/phase & preserves GPIO (Abort-Coupling Obstruction, k-induction PASS)',
        ],
    }


def prepare_models(out: Path, production: dict) -> Path:
    models = out / 'models'
    models.mkdir()
    for name, expected in production['model_sha256'].items():
        gz = ROOT / 'evidence/E0042-sram-prefetch-screen/feasibility/verilog' / f'{name}.gz'
        raw = gzip.decompress(gz.read_bytes())
        require(hashlib.sha256(raw).hexdigest() == expected, f'SRAM model mismatch: {name}')
        (models / name).write_bytes(raw)
    return models


def run_diff_backend(out: Path, label: str, simulator: str, models: Path,
                     *, netlist: Path | None = None, pdk_root: Path | None = None) -> dict:
    stage = out / label
    stage.mkdir()
    env = dict(os.environ)
    for key in ('GATES', 'G1_PHYSICAL', 'G2_PHYSICAL', 'COCOTB_TESTCASE', 'COCOTB_TEST_FILTER',
                'MAKEFLAGS', 'MFLAGS', 'COMPILE_ARGS', 'LEARNING_VCD', 'M0_LEARNING', 'COCOTB_PLUSARGS',
                'COCOTB_TEST_MODULES', 'SIM', 'SRC_DIR', 'SIM_BUILD', 'PYTHONPATH'):
        env.pop(key, None)
    env.update(
        GENERAL_IO='yes', G2_CURRENT='yes', G2_SRAM='yes', SRAM_MODEL_DIR=str(models),
        OD128_DIFF_OUT=str(stage / 'diff'), OD128_DIFF_NETLIST='1' if netlist else '0',
        COCOTB_RANDOM_SEED='20261206', PYTHONHASHSEED='0',
    )
    cmd = [
        'make', '-C', 'test', f'SIM={simulator}', f'SRC_DIR={ROOT / "src"}',
        f'SIM_BUILD={stage / "sim"}', 'COCOTB_TEST_MODULES=test_od128_diff_public',
        f'COCOTB_RESULTS_FILE={stage / "results.xml"}', 'FST=', 'COCOTB_PLUSARGS=+NO_DUMP',
    ]
    if netlist is not None:
        cmd.extend(('GATES=yes', f'GATE_LEVEL_NETLIST={netlist}', f'PDK_ROOT={pdk_root}'))
    rec = run_cmd(cmd, stage, 'diff-sim', 1800, env)
    cases = ET.parse(stage / 'results.xml').getroot().findall('.//testcase')
    require(len(cases) == 1 and all(not list(c) for c in cases), f'{label}: differential cocotb failed')
    summary = json.loads((stage / 'diff/diff_summary.json').read_bytes())
    require(summary['mismatches'] == 0, f'{label}: nonzero mismatches')
    print(f"{label}: PASS ({summary['total_compared_edges']} edges, 0 mismatches, {rec['elapsed_seconds']}s)", flush=True)
    return {'simulator': simulator, 'kind': 'submitted_netlist' if netlist else 'rtl',
            'elapsed_seconds': rec['elapsed_seconds'], **summary}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--with-netlist', action='store_true')
    parser.add_argument('--pdk-root', type=Path, default=ROOT / 'build/local-gl/pdk')
    args = parser.parse_args()

    out = args.out.resolve()
    require(out.is_relative_to((ROOT / 'build').resolve()) and not out.exists(), 'choose fresh build/ dir')
    out.mkdir(parents=True)

    production = verify(ROOT)
    models = prepare_models(out, production)

    result = {
        'schema': 'protocol-emulator-full-isa-sim-formal-v1',
        'started_utc': datetime.now(timezone.utc).isoformat(),
        'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'runtime': {'python': sys.version, 'platform': platform.platform()},
        'production_profile_sha256': production['profile_sha256'],
        'od128_sim_sha256': digest(ROOT / 'tools/od128_sim.py'),
    }

    print('Running SymbiYosys + Z3 formal proofs + cover + mutant falsification...', flush=True)
    result['formal'] = run_formal_theorems(out)
    print(f"formal: PASS (prove={result['formal']['prove']['elapsed_seconds']}s, "
          f"cover={result['formal']['cover']['elapsed_seconds']}s, "
          f"mutant_caught={result['formal']['mutant_falsification']['elapsed_seconds']}s)", flush=True)

    result['differential'] = {}
    result['differential']['icarus'] = run_diff_backend(out, 'icarus', 'icarus', models)
    result['differential']['verilator'] = run_diff_backend(out, 'verilator', 'verilator', models)
    require(result['differential']['icarus']['digest_sha256'] == result['differential']['verilator']['digest_sha256'],
            'Icarus and Verilator differential digests diverged!')

    if args.with_netlist:
        netlist_path = out / 'tt_um_khangelani_protocol_emulator.v'
        with zipfile.ZipFile(DEFAULT_G4_ZIP) as zf:
            raw = zf.read(NETLIST_MEMBER)
        require(hashlib.sha256(raw).hexdigest() == production['qualified_netlist_sha256'], 'netlist sha mismatch')
        netlist_path.write_bytes(raw)
        result['differential']['icarus_netlist'] = run_diff_backend(
            out, 'icarus-netlist', 'icarus', models, netlist=netlist_path, pdk_root=args.pdk_root.resolve(),
        )

    require(verify(ROOT) == production, 'production lock changed')
    result['status'] = 'PASS_FULL_ISA_SIM_DIFF_AND_FORMAL'
    result['finished_utc'] = datetime.now(timezone.utc).isoformat()
    (out / 'result.json').write_bytes(json_bytes(result))
    print(result['status'], out, flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
