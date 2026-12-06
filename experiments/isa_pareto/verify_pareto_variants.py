# SPDX-License-Identifier: Apache-2.0
"""Functional RTL proofs of the two key E0072 Pareto variants in Icarus Verilog:
  1. minimal_complete_7op (od128-min): verifies SHIFT_STEP/SHIFT_BURST fault as expected, while
     DRIVE+SAMPLE rewrites of UART TX (18w), PS/2 RX (25w), I2C write_read (97w), and
     Manchester CDR RX (73w) pass their independent protocol oracles identically!
  2. council_non_abort_waitpin (WAIT_PIN[25:24]=2'b11, +0 FFs / -368.74 um2): verifies a
     33-word full-duplex arbitrary-TX0/arbitrary-RX externally-clocked SPI Mode-0 target with
     immediate CS-abort release (<=120 ns) and stalled-clock watchdog timeout!
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.assembler import assemble, json_bytes
from tools.production_sram import verify


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def prepare_models(out: Path, production: dict) -> Path:
    models = out / 'models'
    models.mkdir()
    for name, expected in production['model_sha256'].items():
        gz = ROOT / 'evidence/E0042-sram-prefetch-screen/feasibility/verilog' / f'{name}.gz'
        raw = gzip.decompress(gz.read_bytes())
        require(hashlib.sha256(raw).hexdigest() == expected, f'SRAM model mismatch: {name}')
        (models / name).write_bytes(raw)
    return models


def run_cocotb(out: Path, label: str, src_dir: Path, models: Path, test_module: str) -> dict:
    stage = out / label
    stage.mkdir()
    env = dict(os.environ)
    for key in ('GATES', 'G1_PHYSICAL', 'G2_PHYSICAL', 'COCOTB_TESTCASE', 'COCOTB_TEST_FILTER',
                'MAKEFLAGS', 'MFLAGS', 'COMPILE_ARGS', 'LEARNING_VCD', 'M0_LEARNING', 'COCOTB_PLUSARGS',
                'COCOTB_TEST_MODULES', 'SIM', 'SRC_DIR', 'SIM_BUILD', 'PYTHONPATH'):
        env.pop(key, None)
    env.update(
        GENERAL_IO='yes', G2_CURRENT='yes', G2_SRAM='yes', SRAM_MODEL_DIR=str(models),
        PARETO_FUNC_OUT=str(stage / 'records'),
        COCOTB_RANDOM_SEED='20261206', PYTHONHASHSEED='0',
    )
    cmd = [
        'make', '-C', 'test', 'SIM=icarus', f'SRC_DIR={src_dir}',
        f'SIM_BUILD={stage / "sim"}', f'COCOTB_TEST_MODULES={test_module}',
        f'COCOTB_RESULTS_FILE={stage / "results.xml"}', 'FST=', 'COCOTB_PLUSARGS=+NO_DUMP',
    ]
    log = stage / 'sim.log'
    with log.open('wb') as stream:
        proc = subprocess.run(cmd, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=600)
    require(proc.returncode == 0, f'{label} failed ({proc.returncode}); see {log}')
    cases = ET.parse(stage / 'results.xml').getroot().findall('.//testcase')
    require(len(cases) >= 1 and all(not list(c) for c in cases), f'{label}: cocotb testcase failed')
    return json.loads((stage / 'records/summary.json').read_bytes())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variants-dir', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()

    out = args.out.resolve()
    require(out.is_relative_to((ROOT / 'build').resolve()) and not out.exists(), 'choose fresh build/ dir')
    out.mkdir(parents=True)

    production = verify(ROOT)
    models = prepare_models(out, production)
    vdir = args.variants_dir.resolve()

    min_res = run_cocotb(out, 'minimal_complete_7op', vdir / 'minimal_complete_7op', models, 'test_pareto_min7_public')
    print(f"minimal_complete_7op functional: PASS ({min_res['cases_passed']} checks)", flush=True)

    ext_res = run_cocotb(out, 'council_non_abort_waitpin', vdir / 'council_non_abort_waitpin', models, 'test_pareto_spi_ext_public')
    print(f"council_non_abort_waitpin functional: PASS ({ext_res['cases_passed']} checks)", flush=True)

    require(verify(ROOT) == production, 'production lock changed')
    report = {
        'schema': 'protocol-emulator-pareto-functional-v1',
        'finished_utc': datetime.now(timezone.utc).isoformat(),
        'status': 'PASS_PARETO_FUNCTIONAL_VERIFICATION',
        'minimal_complete_7op': min_res,
        'council_non_abort_waitpin': ext_res,
    }
    (out / 'functional_report.json').write_bytes(json_bytes(report))
    print(report['status'], out / 'functional_report.json', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
