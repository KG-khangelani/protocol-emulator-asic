# SPDX-License-Identifier: Apache-2.0
"""Sail-style ISA specification conformance checker for od128-sram-v1 (interface 0x22).

Validates:
  1. Structural 32-bit bitfield partition integrity of docs/specs/od128-isa-reference-v1.json.
  2. Declarative bit-packing of all 9 opcodes against both tools/assembler.py (Python)
     and web/src/studio/od128_engine.mjs (Node.js ESM).
  3. Verbatim cycle-by-cycle pin, state, PC, and RX parity between tools/od128_sim.py
     and web/src/studio/od128_engine.mjs across all golden conformance vectors (including
     boundary waits, loops, WAIT_PIN hit/timeout/skip/abort-T3, shifts, and illegal-opcode FAULT).
  4. Integrity of docs/research/comparative-source-lock.json and comparative-programmable-io.md.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.assembler import FIELDS as ASSEMBLER_FIELDS, assemble as py_assemble
from tools.od128_sim import Od128Chip, STATE_NAMES

DEFAULT_SPEC_PATH = ROOT / "docs/specs/od128-isa-reference-v1.json"
DEFAULT_LOCK_PATH = ROOT / "docs/research/comparative-source-lock.json"
DEFAULT_STUDY_PATH = ROOT / "docs/research/comparative-programmable-io.md"
DEFAULT_EVIDENCE_DIR = ROOT / "evidence/E0086-comparative-programmable-io"
JS_ENGINE_PATH = ROOT / "web/src/studio/od128_engine.mjs"

REQUIRED_COMPARATIVE_SOURCES = {
    "CMP-PIO-1",
    "CMP-FLEXIO-1",
    "CMP-SAIL-1",
    "CMP-SHOC-1",
    "CMP-SEXTA-1",
    "CMP-CASPER-1",
}

NODE_RUNNER_SCRIPT = r"""
import fs from 'node:fs';
import { pathToFileURL } from 'node:url';

const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const mod = await import(pathToFileURL(payload.engine_path).href);
const { assemble, Od128Chip, STATE_NAMES } = mod;

const encodingResults = [];
for (const item of payload.encoding_cases) {
  try {
    const img = assemble(item.assembly_source);
    const w = img.words[item.target_pc];
    encodingResults.push({
      case_id: item.case_id,
      ok: true,
      word: w >>> 0,
      hex: (w >>> 0).toString(16).padStart(8, '0'),
    });
  } catch (err) {
    encodingResults.push({
      case_id: item.case_id,
      ok: false,
      error: String(err && err.message ? err.message : err),
    });
  }
}

const vectorResults = {};
for (const vec of payload.vectors) {
  let words;
  let asmWordsHex = null;
  if (vec.program_kind === 'assembly') {
    const img = assemble(vec.source_text);
    words = img.words;
    asmWordsHex = words.map((w) => (w >>> 0).toString(16).padStart(8, '0'));
  } else {
    words = vec.words_hex.map((h) => parseInt(h, 16) >>> 0);
  }

  const chip = new Od128Chip('v0.1.0');
  chip.loadWordsPublic(words, {
    tx0: vec.tx0 ?? 0,
    tx1: vec.tx1 ?? 0,
    idleInputs: vec.idle_inputs ?? 0,
  });
  const interfaceId = chip.outputs(0x67).uoOut;

  const trace = [];
  let edge = 0;
  for (const step of vec.stimulus_steps) {
    const cycles = step.cycles ?? 1;
    const rstN = step.rst_n ?? 1;
    const ena = step.ena ?? 1;
    const uiIn = step.ui_in ?? 0;
    const uioIn = step.uio_in ?? 0;
    for (let c = 0; c < cycles; c++) {
      edge += 1;
      const out = chip.tick({ rstN, ena, uiIn, uioIn });
      trace.push({
        edge,
        pc: chip.pc,
        state: STATE_NAMES[chip.state],
        uio_out: out.uioOut,
        uio_oe: out.uioOe,
        uo_out: out.uoOut,
        rx_result: chip.outputs(0x62).uoOut,
        rx_valid: chip.outputs(0x63).uoOut,
      });
    }
  }

  vectorResults[vec.id] = {
    interface_id: interfaceId,
    asm_words_hex: asmWordsHex,
    trace,
  };
}

process.stdout.write(JSON.stringify({ encoding_results: encodingResults, vector_results: vectorResults }));
"""


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_isa_spec(path: Path = DEFAULT_SPEC_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_bitfield_partition(spec: dict[str, Any]) -> list[str]:
    """Verify schema metadata and exact non-overlapping [31:0] bitfield partitions for all 9 instructions."""
    errors: list[str] = []
    if spec.get("schema") != "od128-isa-reference-v1":
        errors.append(f"Unexpected spec schema: {spec.get('schema')!r}")
    if spec.get("target") != "od128-sram-v1":
        errors.append(f"Unexpected spec target: {spec.get('target')!r}")
    if spec.get("runtime_interface_id") != "0x22" or spec.get("runtime_interface_id_int") != 0x22:
        errors.append("Runtime interface ID must be 0x22 (34)")

    hw = spec.get("hardware_parameters", {})
    expected_hw = {
        "word_width_bits": 32,
        "logical_program_capacity_words": 128,
        "physical_sram_words": 256,
        "gpio_pins": 8,
        "tx_payload_bytes": 2,
        "rx_result_bytes": 1,
        "input_synchronizer_stages": 2,
    }
    for key, expected_val in expected_hw.items():
        if hw.get(key) != expected_val:
            errors.append(f"hardware_parameters.{key} = {hw.get(key)!r}, expected {expected_val!r}")

    instructions = spec.get("instructions", [])
    if not isinstance(instructions, list) or not instructions:
        errors.append("instructions list is empty")
        return errors

    mnemonics = [inst.get("mnemonic") for inst in instructions]
    if len(mnemonics) != len(set(mnemonics)):
        errors.append("Duplicate instruction mnemonic in spec")
    if set(mnemonics) != set(ASSEMBLER_FIELDS.keys()):
        errors.append(
            f"Spec mnemonic set {sorted(set(mnemonics))} != assembler set {sorted(ASSEMBLER_FIELDS.keys())}"
        )

    for inst in instructions:
        mnem = inst.get("mnemonic", "<missing>")
        fields = inst.get("fields", [])
        if not fields:
            errors.append(f"{mnem}: empty fields list")
            continue

        if mnem in ASSEMBLER_FIELDS:
            req_asm, opt_asm = ASSEMBLER_FIELDS[mnem]
            if set(inst.get("assembler_required_operands", [])) != req_asm:
                errors.append(f"{mnem}: assembler_required_operands mismatch vs tools/assembler.py")
            if set(inst.get("assembler_optional_operands", [])) != opt_asm:
                errors.append(f"{mnem}: assembler_optional_operands mismatch vs tools/assembler.py")

        covered: dict[int, str] = {}
        seen_names: set[str] = set()
        for f in fields:
            fname = f.get("name", "<unnamed>")
            if fname in seen_names:
                errors.append(f"{mnem}: duplicate field name {fname!r}")
            seen_names.add(fname)
            msb = f.get("msb")
            lsb = f.get("lsb")
            if not isinstance(msb, int) or not isinstance(lsb, int) or not (0 <= lsb <= msb <= 31):
                errors.append(f"{mnem}.{fname}: invalid bit bounds [{msb}:{lsb}]")
                continue
            width = msb - lsb + 1
            max_representable = (1 << width) - 1
            kind = f.get("kind")
            if kind in ("fixed", "reserved_zero"):
                val = f.get("value")
                if not isinstance(val, int) or not (0 <= val <= max_representable):
                    errors.append(f"{mnem}.{fname}: fixed value {val!r} does not fit in {width} bits")
                if kind == "reserved_zero" and val != 0:
                    errors.append(f"{mnem}.{fname}: reserved_zero field must have value 0")
            elif kind in ("operand", "derived"):
                lo = f.get("min")
                hi = f.get("max")
                if not isinstance(lo, int) or not isinstance(hi, int) or not (0 <= lo <= hi <= max_representable):
                    errors.append(
                        f"{mnem}.{fname}: range [{lo}..{hi}] invalid for {width}-bit field (max {max_representable})"
                    )
            else:
                errors.append(f"{mnem}.{fname}: unknown field kind {kind!r}")

            for bit in range(lsb, msb + 1):
                if bit in covered:
                    errors.append(
                        f"{mnem}: bit {bit} overlaps between fields {covered[bit]!r} and {fname!r}"
                    )
                covered[bit] = fname

        missing_bits = sorted(set(range(32)) - set(covered.keys()))
        if missing_bits:
            errors.append(f"{mnem}: uncovered bit positions in [31:0]: {missing_bits}")

    return errors


def pack_instruction_from_spec(inst_spec: dict[str, Any], field_values: dict[str, int]) -> int:
    """Purely declarative 32-bit encoder driven solely by inst_spec['fields'] [msb:lsb] definitions."""
    word = 0
    consumed: set[str] = set()
    for f in inst_spec["fields"]:
        msb = f["msb"]
        lsb = f["lsb"]
        width = msb - lsb + 1
        mask = (1 << width) - 1
        kind = f["kind"]
        name = f["name"]
        if kind in ("fixed", "reserved_zero"):
            val = f["value"]
        else:
            if name not in field_values:
                raise ValueError(f"{inst_spec['mnemonic']}: missing field value for {name!r}")
            val = field_values[name]
            consumed.add(name)
            if not (f["min"] <= val <= f["max"]):
                raise ValueError(
                    f"{inst_spec['mnemonic']}.{name}: value {val} outside [{f['min']}..{f['max']}]"
                )
        if val & ~mask:
            raise ValueError(f"{inst_spec['mnemonic']}.{name}: value {val} exceeds {width} bits")
        word |= (val & mask) << lsb
    extra = set(field_values.keys()) - consumed
    if extra:
        raise ValueError(f"{inst_spec['mnemonic']}: unexpected field_values keys {sorted(extra)}")
    return word & 0xFFFFFFFF


def load_raw_words_public_py(
    chip: Od128Chip, words: list[int], *, tx0: int = 0, tx1: int = 0, idle_inputs: int = 0
) -> int:
    """Execute the exact public-pin bank-write + commit + flush sequence on Python Od128Chip."""
    chip.tick(rst_n=0, ena=0, ui_in=0, uio_in=0)
    raw_bytes = bytearray()
    for w in words:
        raw_bytes.extend((w & 0xFFFFFFFF).to_bytes(4, "little"))
    for offset, byte in enumerate(raw_bytes):
        if offset % 32 == 0:
            chip.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32)
        chip.tick(rst_n=1, ena=1, ui_in=0xC0 | (offset % 32), uio_in=byte)
    chip.tick(rst_n=1, ena=1, ui_in=0xE0, uio_in=len(words))
    chip.tick(rst_n=1, ena=1, ui_in=0xE1, uio_in=tx0 & 0xFF)
    chip.tick(rst_n=1, ena=1, ui_in=0xE4, uio_in=tx1 & 0xFF)
    chip.tick(rst_n=1, ena=0, ui_in=0x00, uio_in=idle_inputs & 0xFF)
    chip.tick(rst_n=1, ena=0, ui_in=0x00, uio_in=idle_inputs & 0xFF)
    return chip.read_runtime_register(7)


def run_vector_python(vector: dict[str, Any]) -> dict[str, Any]:
    """Execute one conformance vector on Python tools/od128_sim.py."""
    chip = Od128Chip()
    asm_words_hex: list[str] | None = None
    if vector["program_kind"] == "assembly":
        source_text = "\n".join(vector["source"]) + "\n"
        image = py_assemble(source_text)
        asm_words_hex = list(image["words"])
        payloads = {"TX0": vector.get("tx0", image["payloads"]["TX0"]), "TX1": vector.get("tx1", image["payloads"]["TX1"])}
        idle_inputs = vector.get("idle_inputs", image["idle_inputs"])
        chip.load_program(image, payloads=payloads, idle_inputs=idle_inputs)
        interface_id = chip.read_runtime_register(7)
    elif vector["program_kind"] == "raw_words":
        words = [int(h, 16) for h in vector["words_hex"]]
        interface_id = load_raw_words_public_py(
            chip,
            words,
            tx0=vector.get("tx0", 0),
            tx1=vector.get("tx1", 0),
            idle_inputs=vector.get("idle_inputs", 0),
        )
    else:
        raise ValueError(f"Unsupported program_kind: {vector['program_kind']!r}")

    trace: list[dict[str, Any]] = []
    edge = 0
    for step in vector["stimulus_steps"]:
        cycles = int(step.get("cycles", 1))
        rst_n = int(step.get("rst_n", 1))
        ena = int(step.get("ena", 1))
        ui_in = int(step.get("ui_in", 0))
        uio_in = int(step.get("uio_in", 0))
        for _ in range(cycles):
            edge += 1
            out = chip.tick(rst_n=rst_n, ena=ena, ui_in=ui_in, uio_in=uio_in)
            trace.append(
                {
                    "edge": edge,
                    "pc": chip.pc,
                    "state": STATE_NAMES[chip.state],
                    "uio_out": out["uio_out"],
                    "uio_oe": out["uio_oe"],
                    "uo_out": out["uo_out"],
                    "rx_result": chip.read_runtime_register(2),
                    "rx_valid": chip.read_runtime_register(3),
                }
            )
    return {
        "interface_id": interface_id,
        "asm_words_hex": asm_words_hex,
        "trace": trace,
    }


def run_node_batch(
    encoding_cases: list[dict[str, Any]],
    vectors: list[dict[str, Any]],
    *,
    js_engine_path: Path = JS_ENGINE_PATH,
) -> dict[str, Any]:
    """Execute all assembly encoding cases and conformance vectors on web/src/studio/od128_engine.mjs via Node.js."""
    node_vectors = []
    for vec in vectors:
        entry = {
            "id": vec["id"],
            "program_kind": vec["program_kind"],
            "tx0": vec.get("tx0", 0),
            "tx1": vec.get("tx1", 0),
            "idle_inputs": vec.get("idle_inputs", 0),
            "stimulus_steps": vec["stimulus_steps"],
        }
        if vec["program_kind"] == "assembly":
            entry["source_text"] = "\n".join(vec["source"]) + "\n"
        else:
            entry["words_hex"] = list(vec["words_hex"])
        node_vectors.append(entry)

    payload = {
        "engine_path": str(js_engine_path.resolve()),
        "encoding_cases": [
            {
                "case_id": c["case_id"],
                "assembly_source": c["assembly_source"],
                "target_pc": c["target_pc"],
            }
            for c in encoding_cases
        ],
        "vectors": node_vectors,
    }
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", NODE_RUNNER_SCRIPT],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Node.js conformance runner failed (rc={proc.returncode}): {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def validate_comparative_artifacts(root: Path = ROOT) -> dict[str, Any]:
    """Validate docs/research/comparative-source-lock.json and comparative-programmable-io.md."""
    errors: list[str] = []
    lock_path = root / "docs/research/comparative-source-lock.json"
    study_path = root / "docs/research/comparative-programmable-io.md"

    lock_ids: list[str] = []
    if not lock_path.is_file():
        errors.append(f"Missing comparative source lock: {lock_path}")
    else:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        if lock.get("schema") != "protocol-emulator-comparative-sources-v1":
            errors.append(f"Unexpected comparative source lock schema: {lock.get('schema')!r}")
        if lock.get("observed_date") != "2026-12-07":
            errors.append(f"Expected observed_date 2026-12-07, got {lock.get('observed_date')!r}")
        sources = lock.get("sources", [])
        lock_ids = [s.get("id") for s in sources]
        missing = sorted(REQUIRED_COMPARATIVE_SOURCES - set(lock_ids))
        if missing:
            errors.append(f"Missing required comparative source IDs: {missing}")
        for s in sources:
            sid = s.get("id", "<unknown>")
            if s.get("provenance") != "UPSTREAM_OTHER_TECH":
                errors.append(f"{sid}: provenance must be UPSTREAM_OTHER_TECH, got {s.get('provenance')!r}")
            if not s.get("claim_boundary"):
                errors.append(f"{sid}: missing explicit claim_boundary")
            if s.get("observed_date") != "2026-12-07":
                errors.append(f"{sid}: observed_date must be 2026-12-07")
        pio_entry = next((s for s in sources if s.get("id") == "CMP-PIO-1"), None)
        if pio_entry:
            xrefs = pio_entry.get("cross_references", [])
            if not any(x.get("entry_id") == "S9" for x in xrefs):
                errors.append("CMP-PIO-1 must cross-reference S9 in docs/research/source-lock.json")

    if not study_path.is_file():
        errors.append(f"Missing comparative study markdown: {study_path}")
    else:
        study_text = study_path.read_text(encoding="utf-8")
        for marker in ("Axis 1", "Axis 2", "Axis 3", "Axis 4", "UPSTREAM_OTHER_TECH", "MEASURED", "E0055"):
            if marker not in study_text:
                errors.append(f"comparative-programmable-io.md missing required section/citation marker: {marker!r}")

    return {
        "ok": len(errors) == 0,
        "source_lock_ids": lock_ids,
        "errors": errors,
    }


def check_conformance(
    spec: dict[str, Any],
    *,
    root: Path = ROOT,
    check_comparative_docs: bool = True,
) -> dict[str, Any]:
    """Run complete Sail-style ISA conformance audit against Python and JS implementations."""
    errors: list[str] = []

    partition_errors = validate_bitfield_partition(spec)
    errors.extend(f"PARTITION: {e}" for e in partition_errors)

    all_encoding_cases: list[dict[str, Any]] = []
    inst_by_case: dict[str, dict[str, Any]] = {}
    for inst in spec.get("instructions", []):
        for case in inst.get("encoding_cases", []):
            all_encoding_cases.append(case)
            inst_by_case[case["case_id"]] = inst

    vectors = spec.get("conformance_vectors", [])
    if not vectors:
        errors.append("CONFORMANCE: no conformance_vectors defined in spec")

    node_out = run_node_batch(all_encoding_cases, vectors, js_engine_path=root / "web/src/studio/od128_engine.mjs")
    js_enc_by_id = {item["case_id"]: item for item in node_out["encoding_results"]}
    js_vec_by_id = node_out["vector_results"]

    encoding_summary: list[dict[str, Any]] = []
    for case in all_encoding_cases:
        cid = case["case_id"]
        inst = inst_by_case[cid]
        expected_hex = case["expected_word_hex"].lower()
        expected_word = int(expected_hex, 16)

        try:
            spec_word = pack_instruction_from_spec(inst, case["field_values"])
            spec_hex = f"{spec_word:08x}"
        except Exception as exc:
            errors.append(f"ENCODING[{cid}]: declarative spec pack failed: {exc}")
            continue

        py_img = py_assemble(case["assembly_source"])
        py_hex = py_img["words"][case["target_pc"]].lower()
        py_word = int(py_hex, 16)

        js_res = js_enc_by_id.get(cid, {})
        if not js_res.get("ok"):
            errors.append(f"ENCODING[{cid}]: JS assembler failed: {js_res.get('error')}")
            continue
        js_hex = js_res["hex"].lower()
        js_word = int(js_hex, 16)

        case_ok = (spec_word == py_word == js_word == expected_word)
        if not case_ok:
            errors.append(
                f"ENCODING[{cid}]: mismatch spec=0x{spec_hex} py_asm=0x{py_hex} "
                f"js_asm=0x{js_hex} expected=0x{expected_hex}"
            )
        encoding_summary.append(
            {
                "case_id": cid,
                "mnemonic": inst["mnemonic"],
                "spec_word_hex": spec_hex,
                "python_assembler_hex": py_hex,
                "js_assembler_hex": js_hex,
                "expected_word_hex": expected_hex,
                "match": case_ok,
            }
        )

    vector_summaries: list[dict[str, Any]] = []
    total_compared_edges = 0
    total_py_js_mismatches = 0
    total_checkpoints_verified = 0
    opcodes_covered: set[str] = set()

    for vec in vectors:
        vid = vec["id"]
        opcodes_covered.update(vec.get("covers", []))
        py_res = run_vector_python(vec)
        js_res = js_vec_by_id[vid]

        if py_res["interface_id"] != 0x22 or js_res["interface_id"] != 0x22:
            errors.append(
                f"VECTOR[{vid}]: interface ID mismatch py=0x{py_res['interface_id']:02x} js=0x{js_res['interface_id']:02x}"
            )
        if vec["program_kind"] == "assembly" and py_res["asm_words_hex"] != js_res["asm_words_hex"]:
            errors.append(
                f"VECTOR[{vid}]: Python vs JS assembler words differ: py={py_res['asm_words_hex']} js={js_res['asm_words_hex']}"
            )

        py_trace = py_res["trace"]
        js_trace = js_res["trace"]
        vec_mismatches = 0
        if len(py_trace) != len(js_trace):
            errors.append(f"VECTOR[{vid}]: trace length mismatch py={len(py_trace)} js={len(js_trace)}")
            vec_mismatches += 1
        else:
            for py_row, js_row in zip(py_trace, js_trace):
                total_compared_edges += 1
                if py_row != js_row:
                    vec_mismatches += 1
                    total_py_js_mismatches += 1
                    if vec_mismatches <= 3:
                        errors.append(
                            f"VECTOR[{vid}] edge {py_row['edge']}: Python vs JS mismatch py={py_row} js={js_row}"
                        )

        exp = vec["expected"]
        final = py_trace[-1]
        final_checks = [
            ("terminal_state", final["state"], exp["terminal_state"]),
            ("terminal_pc", final["pc"], exp["terminal_pc"]),
            ("final_uio_out", final["uio_out"], exp["final_uio_out"]),
            ("final_uio_oe", final["uio_oe"], exp["final_uio_oe"]),
            ("final_rx_result", final["rx_result"], exp["final_rx_result"]),
            ("final_rx_valid", final["rx_valid"], exp["final_rx_valid"]),
        ]
        vec_ok = vec_mismatches == 0
        for label, got, want in final_checks:
            if got != want:
                vec_ok = False
                errors.append(f"VECTOR[{vid}]: {label} got {got!r}, expected {want!r}")

        trace_by_edge = {row["edge"]: row for row in py_trace}
        for cp in exp.get("checkpoints", []):
            edge_num = cp["edge"]
            if edge_num not in trace_by_edge:
                vec_ok = False
                errors.append(f"VECTOR[{vid}]: checkpoint edge {edge_num} out of range (max {len(py_trace)})")
                continue
            row = trace_by_edge[edge_num]
            for key, want in cp.items():
                if key == "edge":
                    continue
                total_checkpoints_verified += 1
                if row.get(key) != want:
                    vec_ok = False
                    errors.append(
                        f"VECTOR[{vid}] checkpoint edge {edge_num}.{key}: got {row.get(key)!r}, expected {want!r}"
                    )

        vector_summaries.append(
            {
                "id": vid,
                "program_kind": vec["program_kind"],
                "covers": vec.get("covers", []),
                "edges_compared": len(py_trace),
                "py_js_mismatches": vec_mismatches,
                "terminal_state": final["state"],
                "terminal_pc": final["pc"],
                "final_rx_result": final["rx_result"],
                "final_rx_valid": final["rx_valid"],
                "ok": vec_ok,
            }
        )

    missing_opcodes = sorted(set(ASSEMBLER_FIELDS.keys()) - opcodes_covered)
    if missing_opcodes:
        errors.append(f"COVERAGE: conformance_vectors do not cover all 9 opcodes; missing {missing_opcodes}")

    comparative_audit = validate_comparative_artifacts(root) if check_comparative_docs else {"ok": True, "errors": []}
    errors.extend(f"COMPARATIVE: {e}" for e in comparative_audit.get("errors", []))

    passed = len(errors) == 0
    return {
        "schema": "protocol-emulator-g9-conformance-v1",
        "goal": "G9",
        "status": "PASS_G9_COMPARATIVE_AND_ISA_SPEC" if passed else "FAIL_G9_CONFORMANCE",
        "executed_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target": spec.get("target"),
        "runtime_interface_id": spec.get("runtime_interface_id"),
        "frozen_silicon_commit": spec.get("frozen_silicon_commit"),
        "summary": {
            "opcodes_verified": len(spec.get("instructions", [])),
            "encoding_cases_verified": len(encoding_summary),
            "conformance_vectors_verified": len(vector_summaries),
            "total_edges_compared_py_vs_js": total_compared_edges,
            "total_py_js_mismatches": total_py_js_mismatches,
            "total_checkpoints_verified": total_checkpoints_verified,
            "comparative_sources_locked": len(comparative_audit.get("source_lock_ids", [])),
            "error_count": len(errors),
        },
        "encoding_checks": encoding_summary,
        "vector_checks": vector_summaries,
        "comparative_audit": comparative_audit,
        "errors": errors,
    }


def write_evidence(report: dict[str, Any], root: Path = ROOT, out_dir: Path = DEFAULT_EVIDENCE_DIR) -> None:
    """Write curated evidence/E0086-comparative-programmable-io/{result.json,README.md}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tracked_inputs = [
        "docs/specs/od128-isa-reference-v1.json",
        "docs/research/comparative-source-lock.json",
        "docs/research/comparative-programmable-io.md",
        "tools/assembler.py",
        "tools/od128_sim.py",
        "web/src/studio/od128_engine.mjs",
        "src/project.v",
        "src/m1_engine.v",
        "src/m1_program_store.v",
        "src/m1_data_store.v",
        "src/m1_input_sync.v",
    ]
    input_hashes = {rel: sha256_file(root / rel) for rel in tracked_inputs if (root / rel).is_file()}
    full_report = dict(report)
    full_report["inputs_sha256"] = input_hashes

    result_path = out_dir / "result.json"
    result_path.write_text(json.dumps(full_report, indent=2) + "\n", encoding="utf-8", newline="\n")

    s = full_report["summary"]
    vec_rows = "\n".join(
        f"| `{v['id']}` | `{v['program_kind']}` | `{v['edges_compared']}` | `{v['py_js_mismatches']}` | "
        f"`{v['terminal_state']}` (`pc={v['terminal_pc']}`) | `{'PASS' if v['ok'] else 'FAIL'}` |"
        for v in full_report["vector_checks"]
    )
    enc_rows = "\n".join(
        f"| `{e['case_id']}` | `{e['mnemonic']}` | `0x{e['spec_word_hex']}` | `0x{e['python_assembler_hex']}` | "
        f"`0x{e['js_assembler_hex']}` | `{'PASS' if e['match'] else 'FAIL'}` |"
        for e in full_report["encoding_checks"]
    )
    readme = f"""# E0086 — G9 Comparative Programmable-I/O Study & Sail-Style ISA Conformance

Generated deterministically via `.venv\\Scripts\\python.exe tools\\check_isa_spec_conformance.py --write-evidence` → **`{full_report['status']}`**.

## Summary

- **Target:** `{full_report['target']}` (runtime interface `{full_report['runtime_interface_id']}`, frozen commit `{full_report['frozen_silicon_commit']}`)
- **Comparative artifacts verified:** [`docs/research/comparative-source-lock.json`](../../docs/research/comparative-source-lock.json) (`{s['comparative_sources_locked']}` pinned `UPSTREAM_OTHER_TECH` sources, observed `2026-12-07`) and [`docs/research/comparative-programmable-io.md`](../../docs/research/comparative-programmable-io.md) (4-axis PIO/FlexIO/Sail comparison citing `E0055` `MEASURED` SPI-target data)
- **Sail-style ISA spec:** [`docs/specs/od128-isa-reference-v1.json`](../../docs/specs/od128-isa-reference-v1.json) (`{s['opcodes_verified']}` opcodes with exact non-overlapping `[31:0]` bitfield partitions)
- **3-way encoding parity (declarative JSON spec == Python `tools/assembler.py` == Node.js `web/src/studio/od128_engine.mjs`):** `{s['encoding_cases_verified']}/{s['encoding_cases_verified']}` PASS
- **Cycle-by-cycle R3 execution parity (`tools/od128_sim.py` vs. `web/src/studio/od128_engine.mjs`):** `{s['conformance_vectors_verified']}` vectors, **`{s['total_edges_compared_py_vs_js']}` edges compared, `{s['total_py_js_mismatches']}` disagreements**, `{s['total_checkpoints_verified']}` golden checkpoints verified

## 1. Declarative Bitfield Encoding Parity (`od128-isa-reference-v1.json` vs. Assemblers)

| Case | Mnemonic | Spec Pack | Python Assembler | JS Assembler | Status |
|---|---|---|---|---|---|
{enc_rows}

## 2. Cross-Implementation Conformance Vectors (Python vs. Node.js)

| Vector | Kind | Edges Compared | Py↔JS Mismatches | Terminal State | Status |
|---|---|---:|---:|---|---|
{vec_rows}

## 3. Reproduction & Negative Controls

```powershell
.venv\\Scripts\\python.exe tools\\check_isa_spec_conformance.py --write-evidence
.venv\\Scripts\\python.exe -m pytest -q -o cache_dir=build/pytest_g9 test\\test_isa_spec_conformance.py
```

`test/test_isa_spec_conformance.py` additionally verifies two mandatory negative controls:
1. Mutating a bitfield `[msb:lsb]` offset in an in-memory copy of `od128-isa-reference-v1.json` is immediately caught by `check_conformance`.
2. Injecting illegal/reserved 32-bit opcode words (including `WAIT_PIN[25:24]=2'b11` and serial `phase_op=2'b11`) causes both `tools/od128_sim.py` and `web/src/studio/od128_engine.mjs` to fail closed into `FAULTED`.

## Claim Boundary

This evidence establishes bit-exact specification conformance across the declarative ISA spec, assembler, Python simulator, and JavaScript Studio engine (which are linked to frozen `0x22` RTL and post-route netlists via `E0073` and `E0077`). External PIO, FlexIO, Sail, SHOC, SEXTA, and CASPER references remain `UPSTREAM_OTHER_TECH`; fabricated 130 nm silicon remains `NOT_EVALUATED`.
"""
    (out_dir / "README.md").write_text(readme, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, default=DEFAULT_SPEC_PATH, help="Path to od128-isa-reference-v1.json")
    parser.add_argument("--write-evidence", action="store_true", help="Write evidence/E0086-comparative-programmable-io/")
    parser.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    args = parser.parse_args(argv)

    spec = load_isa_spec(args.spec)
    report = check_conformance(spec, root=ROOT)

    if args.write_evidence:
        if report["status"] != "PASS_G9_COMPARATIVE_AND_ISA_SPEC":
            print("REFUSING TO WRITE PASSING EVIDENCE: conformance check failed", file=sys.stderr)
            for err in report["errors"]:
                print(f"  FAIL: {err}", file=sys.stderr)
            return 1
        write_evidence(report, root=ROOT, out_dir=DEFAULT_EVIDENCE_DIR)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        s = report["summary"]
        print(
            f"{report['status']}: {s['opcodes_verified']} opcodes, "
            f"{s['encoding_cases_verified']} encodings, "
            f"{s['conformance_vectors_verified']} vectors, "
            f"{s['total_edges_compared_py_vs_js']} Py<->JS edges compared "
            f"({s['total_py_js_mismatches']} mismatches), "
            f"{s['total_checkpoints_verified']} checkpoints"
        )
        for err in report["errors"]:
            print(f"  FAIL: {err}", file=sys.stderr)

    return 0 if report["status"] == "PASS_G9_COMPARATIVE_AND_ISA_SPEC" else 1


if __name__ == "__main__":
    raise SystemExit(main())
