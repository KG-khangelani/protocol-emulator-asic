# SPDX-License-Identifier: Apache-2.0
"""Build and qualify the Path 1 protocol versatility pack on unchanged v0.1.0 RTL/netlist."""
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
from tools.assembler import artifacts, assemble, json_bytes
from tools.production_sram import verify

HERE = Path(__file__).resolve().parent
PROGRAMS = ('ws2812b_tx', 'jtag_tap_scan', 'ps2_rx')
TEST_GROUPS = ('ws2812b_public_suite', 'jtag_tap_public_suite', 'ps2_rx_public_suite')
DEFAULT_G4_ZIP = ROOT / 'evidence/E0047-g4-submission-candidate/ci-43543626249/14094673928.zip'
NETLIST_MEMBER = 'tt_submission/tt_um_khangelani_protocol_emulator.v'
MAX_NETLIST_ARCHIVE_BYTES = 16 * 1024 * 1024
MAX_NETLIST_COMPRESSED_BYTES = 4 * 1024 * 1024
MAX_NETLIST_BYTES = 8 * 1024 * 1024
MAX_NETLIST_COMPRESSION_RATIO = 100


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_bounded_netlist(path: Path) -> bytes:
    with path.open('rb') as archive:
        archive_size = os.fstat(archive.fileno()).st_size
        require(0 < archive_size <= MAX_NETLIST_ARCHIVE_BYTES,
                f'netlist archive size exceeds limit: {archive_size}')
        with zipfile.ZipFile(archive) as zf:
            info = zf.getinfo(NETLIST_MEMBER)
            require(not info.is_dir(), f'netlist member is not a file: {NETLIST_MEMBER}')
            # Other codecs can allocate unbounded output inside ZipExtFile.read()
            # on supported Python versions, before its read limit is applied.
            require(info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    f'unsupported netlist compression method: {info.compress_type}')
            require(0 < info.compress_size <= MAX_NETLIST_COMPRESSED_BYTES,
                    f'compressed netlist size exceeds limit: {info.compress_size}')
            require(0 < info.file_size <= MAX_NETLIST_BYTES,
                    f'netlist size exceeds limit: {info.file_size}')
            require(info.file_size <= info.compress_size * MAX_NETLIST_COMPRESSION_RATIO,
                    'netlist compression ratio exceeds limit')
            with zf.open(info) as stream:
                raw = stream.read(MAX_NETLIST_BYTES + 1)
    require(len(raw) == info.file_size, 'netlist member size does not match ZIP metadata')
    return raw


def fresh_output(path: Path) -> Path:
    out = path.resolve()
    require(out.is_relative_to((ROOT / 'build').resolve()), 'output must be under build/')
    require(not out.exists(), f'output already exists: {out}')
    out.mkdir(parents=True)
    return out


def run_cmd(command: list[str], directory: Path, label: str, timeout: int, env=None) -> dict:
    log = directory / f'{label}.log'
    receipt = {'command': command, 'started_utc': datetime.now(timezone.utc).isoformat()}
    started = time.monotonic()
    try:
        with log.open('wb') as stream:
            proc = subprocess.run(command, cwd=ROOT, env=env, stdout=stream,
                                  stderr=subprocess.STDOUT, timeout=timeout)
        receipt['returncode'] = proc.returncode
        require(proc.returncode == 0, f'{label} failed ({proc.returncode}); see {log}')
        receipt['status'] = 'PASS_COMMAND'
    except Exception as exc:
        receipt.update(status='FAILED', error=str(exc))
        raise
    finally:
        receipt['elapsed_seconds'] = round(time.monotonic() - started, 4)
        receipt['log_sha256'] = digest(log) if log.is_file() else None
        (directory / f'{label}.json').write_bytes(json_bytes(receipt))
    return receipt


def build_programs(output: Path) -> dict:
    output.mkdir()
    summary = {}
    for name in PROGRAMS:
        src_path = HERE / f'{name}.asm'
        image = assemble(src_path.read_text(encoding='utf-8'))
        require(not image['warnings'], f'{name} emitted unexpected warnings: {image["warnings"]}')
        files = artifacts(image)
        folder = output / name
        folder.mkdir()
        for fname, raw in files.items():
            (folder / fname).write_bytes(raw)
        summary[name] = {
            'words': len(image['words']),
            'bytes': len(files['program.bin']),
            'source_sha256': image['source_sha256'],
            'binary_sha256': image['binary_sha256'],
            'schedule_status': image['schedule']['status'],
            'halt_edge': image['schedule']['halt_edge'],
        }
    manifest = {'schema': 'protocol-emulator-path1-build-v1', 'programs': summary}
    (output / 'manifest.json').write_bytes(json_bytes(manifest))
    return manifest


def prepare_models(output: Path, production: dict) -> Path:
    models = output / 'models'
    models.mkdir()
    for name, expected in production['model_sha256'].items():
        gz = ROOT / 'evidence/E0042-sram-prefetch-screen/feasibility/verilog' / f'{name}.gz'
        raw = gzip.decompress(gz.read_bytes())
        require(hashlib.sha256(raw).hexdigest() == expected, f'SRAM model mismatch: {name}')
        (models / name).write_bytes(raw)
    return models


def load_records(directory: Path) -> list[dict]:
    lines = (directory / 'records.jsonl').read_text(encoding='utf-8').splitlines()
    records = [json.loads(line) for line in lines if line.strip()]
    require(len(records) == 24, f'expected 24 cases, observed {len(records)}')
    for item in records:
        gz = directory / f"{item['name']}.json.gz"
        raw = gzip.decompress(gz.read_bytes())
        require(hashlib.sha256(raw).hexdigest() == item['trace_sha256'], f"trace hash mismatch: {item['name']}")
        require(item['accepted'] == item['expected_acceptance'], f"case failed: {item['name']}")
    return sorted(records, key=lambda r: r['name'])


def run_backend(output: Path, label: str, simulator: str, models: Path, programs_dir: Path,
                strict_env: dict, *, netlist: Path | None = None, pdk_root: Path | None = None) -> dict:
    stage = output / label
    stage.mkdir()
    env = dict(strict_env)
    for key in ('GATES', 'G1_PHYSICAL', 'G2_PHYSICAL', 'COCOTB_TESTCASE', 'COCOTB_TEST_FILTER',
                'MAKEFLAGS', 'MFLAGS', 'COMPILE_ARGS', 'LEARNING_VCD', 'M0_LEARNING', 'COCOTB_PLUSARGS',
                'COCOTB_TEST_MODULES', 'SIM', 'SRC_DIR', 'SIM_BUILD', 'PYTHONPATH'):
        env.pop(key, None)
    env.update(
        GENERAL_IO='yes', G2_CURRENT='yes', G2_SRAM='yes', SRAM_MODEL_DIR=str(models),
        PROTOCOL_PACK_BUILD=str(programs_dir), PROTOCOL_PACK_RECORDS=str(stage / 'records'),
        COCOTB_RANDOM_SEED='20261202', PYTHONHASHSEED='0',
    )
    command = [
        'make', '-C', 'test', f'SIM={simulator}', f'SRC_DIR={ROOT / "src"}',
        f'SIM_BUILD={stage / "sim"}', 'COCOTB_TEST_MODULES=test_protocol_pack_public',
        f'COCOTB_RESULTS_FILE={stage / "results.xml"}', 'FST=', 'COCOTB_PLUSARGS=+NO_DUMP',
    ]
    if netlist is not None:
        require(pdk_root is not None, '--pdk-root required for gate-level netlist run')
        command.extend(('GATES=yes', f'GATE_LEVEL_NETLIST={netlist}', f'PDK_ROOT={pdk_root}'))
    receipt = run_cmd(command, stage, 'public-pins', 1800, env)
    cases = ET.parse(stage / 'results.xml').getroot().findall('.//testcase')
    require(len(cases) == len(TEST_GROUPS) and {c.get('name') for c in cases} == set(TEST_GROUPS),
            f'{label}: unexpected JUnit test groups')
    require(all(not list(c) for c in cases), f'{label}: one or more cocotb tests failed or skipped')
    log = (stage / 'public-pins.log').read_text(encoding='utf-8')
    expected_banner = 'Running on Icarus Verilog' if simulator == 'icarus' else 'Running on Verilator'
    require(expected_banner in log, f'{label}: simulator banner missing')
    records = load_records(stage / 'records')
    print(f'{label}: PASS ({len(records)} cases, {receipt["elapsed_seconds"]}s)', flush=True)
    return {
        'simulator': simulator,
        'kind': 'submitted_netlist' if netlist is not None else 'rtl',
        'groups': len(cases),
        'case_count': len(records),
        'elapsed_seconds': receipt['elapsed_seconds'],
        'junit_sha256': digest(stage / 'results.xml'),
        'records': records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--simulator', choices=('icarus', 'verilator'), action='append')
    parser.add_argument('--with-netlist', action='store_true',
                        help='Also execute on the submitted v0.1.0 CMOS5L gate-level netlist.')
    parser.add_argument('--netlist-zip', type=Path, default=DEFAULT_G4_ZIP)
    parser.add_argument('--pdk-root', type=Path, default=ROOT / 'build/local-gl/pdk')
    args = parser.parse_args()

    simulators = args.simulator or ['icarus', 'verilator']
    out = fresh_output(args.out)
    result: dict = {
        'schema': 'protocol-emulator-path1-verification-v1',
        'status': 'RUNNING',
        'started_utc': datetime.now(timezone.utc).isoformat(),
        'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'runtime': {'python': sys.version, 'platform': platform.platform()},
        'backends': {},
    }
    save = lambda: (out / 'result.json').write_bytes(json_bytes(result))
    save()

    try:
        production = verify(ROOT)
        result['production'] = {
            'profile': production['profile'],
            'profile_sha256': production['profile_sha256'],
            'qualified_run_id': production['qualified_run_id'],
            'qualified_netlist_sha256': production['qualified_netlist_sha256'],
            'source_sha256': production['source_sha256'],
        }
        result['build'] = build_programs(out / 'programs')
        strict = dict(os.environ, PROTOCOL_EMULATOR_LOCKED_WORKBENCH='1')
        result['doctor'] = run_cmd([sys.executable, 'tools/doctor.py'], out, 'doctor', 120, strict)
        result['oracle_tests'] = run_cmd(
            [sys.executable, '-m', 'unittest', 'discover', '-s', 'test', '-p', 'test_protocol_pack_oracles.py'],
            out, 'oracle-tests', 120, strict,
        )
        models = prepare_models(out, production)

        for sim in simulators:
            result['backends'][sim] = run_backend(out, sim, sim, models, out / 'programs', strict)
            save()

        if args.with_netlist:
            netlist_path = out / 'tt_um_khangelani_protocol_emulator.v'
            raw_netlist = read_bounded_netlist(args.netlist_zip)
            actual_sha = hashlib.sha256(raw_netlist).hexdigest()
            require(actual_sha == production['qualified_netlist_sha256'],
                    f'submitted netlist digest mismatch: {actual_sha}')
            netlist_path.write_bytes(raw_netlist)
            result['submitted_netlist'] = {
                'archive': str(args.netlist_zip.relative_to(ROOT).as_posix()),
                'member': NETLIST_MEMBER,
                'sha256': actual_sha,
            }
            result['backends']['icarus_netlist'] = run_backend(
                out, 'icarus-netlist', 'icarus', models, out / 'programs', strict,
                netlist=netlist_path, pdk_root=args.pdk_root.resolve(),
            )
            save()

        # Verify byte-for-byte identical public-pin traces across every backend that ran!
        names = list(result['backends'])
        ref_name = names[0]
        ref_records = result['backends'][ref_name]['records']
        for other in names[1:]:
            require(result['backends'][other]['records'] == ref_records,
                    f'backend trace records differ between {ref_name} and {other}')
        result['cross_backend_trace_match'] = names
        require(verify(ROOT) == production, 'production locked inputs changed during execution')
        result['status'] = (
            'PASS_PATH1_RTL_AND_SUBMITTED_NETLIST'
            if args.with_netlist and len(simulators) == 2
            else 'PASS_PATH1_BOTH_RTL_SIMULATORS'
            if len(simulators) == 2
            else 'PASS_PATH1_SINGLE_SIMULATOR'
        )
        result['scope'] = (
            'Firmware-only WS2812B, JTAG TAP, and PS/2 RX qualification on unchanged v0.1.0 '
            '(od128-sram-v1) RTL/netlist; zero RTL or physical-lock edits; no fabricated-silicon claim.'
        )
        return 0
    except Exception as exc:
        result.update(status='FAILED', error=str(exc))
        raise
    finally:
        result['finished_utc'] = datetime.now(timezone.utc).isoformat()
        save()
        print(result['status'], out, flush=True)


if __name__ == '__main__':
    raise SystemExit(main())
