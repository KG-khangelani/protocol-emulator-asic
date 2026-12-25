# SPDX-License-Identifier: Apache-2.0
"""Reusable Python <-> Node.js bit-exact dual-simulator bridge for frozen v1.0.0 (0x22).

Assembles od128-sram-v1 programs with tools/assembler.py (<= 128 words, zero RTL
modifications), executes scenarios on both tools/od128_sim.py (Python) and
web/src/studio/od128_engine.mjs (Node.js), and asserts bit-exact cycle-by-cycle
trace parity across (ui_in, uio_in, uio_out, uio_oe, uo_out, pc, state,
rx_result, rx_valid). Also supports raw-word execution for negative controls.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.assembler import CAPACITY, SCHEMA, TARGET, AssemblyError, assemble
from tools.od128_sim import FAULTED, HALTED, STATE_NAMES, Od128Chip

HERE = Path(__file__).resolve().parent
NODE_RUNNER = HERE / "sim_cross_check.mjs"


def uio_in_for_edge(edge: int, stimulus: list[dict[str, int]], idle_inputs: int) -> int:
    val = idle_inputs & 0xFF
    for pulse in stimulus:
        if pulse["start_edge"] <= edge <= pulse["end_edge"]:
            val |= 1 << pulse["pin"]
    return val & 0xFF


def driven_high_runs(trace: list[dict[str, int]], pin: int) -> list[tuple[int, int]]:
    """Return list of (start_edge, width_clocks) intervals where pin is driven HIGH (oe=1 and out=1)."""
    mask = 1 << pin
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for row in trace:
        high = bool((row["oe"] & mask) and (row["out"] & mask))
        if high and start is None:
            start = row["edge"]
        elif not high and start is not None:
            runs.append((start, row["edge"] - start))
            start = None
    if start is not None:
        runs.append((start, trace[-1]["edge"] - start + 1))
    return runs


def decode_serial_byte(
    trace: list[dict[str, int]],
    pin: int,
    start_edge: int,
    period: int,
    *,
    msb_first: bool = True,
) -> int:
    """Decode an 8-bit serial byte driven on pin from start_edge with uniform bit-period verification."""
    by_edge = {row["edge"]: row for row in trace}
    mask = 1 << pin
    byte_val = 0
    for bit_idx in range(8):
        samples: list[int] = []
        for offset in range(period):
            row = by_edge[start_edge + bit_idx * period + offset]
            if not (row["oe"] & mask):
                raise AssertionError(f"Pin {pin} not driven at edge {row['edge']}")
            samples.append(1 if (row["out"] & mask) else 0)
        if len(set(samples)) != 1:
            raise AssertionError(f"Non-uniform serial bit {bit_idx} on pin {pin}: {samples}")
        bit = samples[0]
        if msb_first:
            byte_val = (byte_val << 1) | bit
        else:
            byte_val |= bit << bit_idx
    return byte_val


def _load_raw_words_public(
    chip: Od128Chip,
    raw_words: list[int],
    *,
    tx0: int = 0,
    tx1: int = 0,
    idle_inputs: int = 0,
) -> int:
    """Load arbitrary 32-bit raw words through public pins using the verified load_plan."""
    hex_words = [f"{w & 0xFFFFFFFF:08x}" for w in raw_words]
    binary = b"".join(int(w, 16).to_bytes(4, "little") for w in hex_words)
    raw_image = {
        "schema": SCHEMA,
        "target": TARGET,
        "interface_id": 0x22,
        "words": hex_words,
        "binary_sha256": hashlib.sha256(binary).hexdigest(),
        "payloads": {"TX0": tx0 & 0xFF, "TX1": tx1 & 0xFF},
        "idle_inputs": idle_inputs & 0xFF,
    }
    return chip.load_program(raw_image, payloads={"TX0": tx0 & 0xFF, "TX1": tx1 & 0xFF}, idle_inputs=idle_inputs & 0xFF)


def _run_python_scenario(
    mode: str,
    image_or_words: dict[str, Any] | list[int],
    scenario: dict[str, Any],
) -> dict[str, Any]:
    chip = Od128Chip()
    if mode == "asm":
        assert isinstance(image_or_words, dict)
        image = image_or_words
        idle_inputs = scenario.get("idle_inputs", image["idle_inputs"]) & 0xFF
        tx0 = scenario.get("tx0", image["payloads"]["TX0"]) & 0xFF
        tx1 = scenario.get("tx1", image["payloads"]["TX1"]) & 0xFF
        hex_words = list(image["words"])
        load_steps = chip.load_program(image, payloads={"TX0": tx0, "TX1": tx1})
    elif mode == "raw_words":
        assert isinstance(image_or_words, list)
        raw_words = [int(w, 16) if isinstance(w, str) else int(w) for w in image_or_words]
        idle_inputs = scenario.get("idle_inputs", 0) & 0xFF
        tx0 = scenario.get("tx0", 0) & 0xFF
        tx1 = scenario.get("tx1", 0) & 0xFF
        hex_words = [f"{w & 0xFFFFFFFF:08x}" for w in raw_words]
        load_steps = _load_raw_words_public(chip, raw_words, tx0=tx0, tx1=tx1, idle_inputs=idle_inputs)
    else:
        raise ValueError(f"Unsupported mode: {mode!r}")

    rows: list[dict[str, int]] = []
    terminal_edge: int | None = None
    terminal_seen = 0
    max_edges = int(scenario.get("max_edges", 500))
    stop_after_terminal = int(scenario.get("stop_after_terminal", 4))
    ui_in_by_edge: dict[str, int] = {
        str(k): int(v) & 0xFF for k, v in scenario.get("ui_in_by_edge", {}).items()
    }

    for edge in range(1, max_edges + 1):
        pad_in = uio_in_for_edge(edge, scenario.get("stimulus", []), idle_inputs)
        ui_in = ui_in_by_edge.get(str(edge), 0x00)
        out = chip.tick(rst_n=1, ena=1, ui_in=ui_in, uio_in=pad_in)
        rows.append({
            "edge": edge,
            "ui_in": ui_in,
            "in": pad_in,
            "out": out["uio_out"],
            "oe": out["uio_oe"],
            "status": out["uo_out"],
            "pc": chip.pc,
            "state": chip.state,
            "rx_result": chip.read_runtime_register(2),
            "rx_valid": chip.read_runtime_register(3),
        })
        if chip.state in (HALTED, FAULTED):
            if terminal_edge is None:
                terminal_edge = edge
            terminal_seen += 1
            if stop_after_terminal > 0 and terminal_seen >= stop_after_terminal:
                break

    trace_canonical = json.dumps(rows, separators=(",", ":"))
    trace_sha256 = hashlib.sha256(trace_canonical.encode("utf-8")).hexdigest()
    return {
        "name": scenario["name"],
        "tx0": tx0,
        "tx1": tx1,
        "words": hex_words,
        "word_count": len(hex_words),
        "load_edges": load_steps,
        "runtime_edges": len(rows),
        "terminal_edge": terminal_edge,
        "terminal_state": STATE_NAMES[chip.state],
        "final_pc": chip.pc,
        "final_rx_result": chip.read_runtime_register(2),
        "final_rx_valid": chip.read_runtime_register(3),
        "interface_id": f"0x{chip.read_runtime_register(7):02x}",
        "trace_sha256": trace_sha256,
        "trace": rows,
    }


def _require_same_scenarios(py_results: list[dict[str, Any]], js_results: list[dict[str, Any]]) -> None:
    """A dropped, extra or reordered Node result must not pass as a shorter comparison."""
    names = [[r["name"] for r in results] for results in (py_results, js_results)]
    if not names[0] or names[0] != names[1]:
        raise ValueError(f"Python ran scenarios {names[0]}, Node returned {names[1]}")


def cross_verify_asm_program(
    asm_path: Path,
    scenarios: list[dict[str, Any]],
) -> dict[str, Any]:
    """Assemble and bit-exact cross-verify an od128-sram-v1 .asm program on Python & Node."""
    asm_source = asm_path.read_text(encoding="utf-8")
    image = assemble(asm_source)
    if len(image["words"]) > CAPACITY:
        raise ValueError(f"{asm_path.name} exceeds {CAPACITY}-word capacity ({len(image['words'])} words)")

    py_results = [_run_python_scenario("asm", image, sc) for sc in scenarios]

    rel_asm = asm_path.resolve().relative_to(ROOT).as_posix()
    node_req = json.dumps({"mode": "asm", "asm_path": rel_asm, "scenarios": scenarios})
    proc = subprocess.run(
        ["node", str(NODE_RUNNER)],
        input=node_req,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    js_results = json.loads(proc.stdout)["results"]
    _require_same_scenarios(py_results, js_results)

    paired: list[dict[str, Any]] = []
    all_bit_exact = True
    for py_r, js_r in zip(py_results, js_results, strict=True):
        words_match = py_r["words"] == js_r["words"]
        trace_match = (
            py_r["trace"] == js_r["trace"]
            and py_r["trace_sha256"] == js_r["trace_sha256"]
            and py_r["terminal_state"] == js_r["terminal_state"]
            and py_r["terminal_edge"] == js_r["terminal_edge"]
            and py_r["final_pc"] == js_r["final_pc"]
            and py_r["final_rx_result"] == js_r["final_rx_result"]
            and py_r["final_rx_valid"] == js_r["final_rx_valid"]
            and py_r["interface_id"] == js_r["interface_id"] == "0x22"
        )
        if not (words_match and trace_match):
            all_bit_exact = False
        paired.append({
            "python": py_r,
            "node": js_r,
            "words_exact_match": words_match,
            "trace_bit_exact_match": trace_match,
        })

    return {
        "target": TARGET,
        "interface_id": "0x22",
        "asm_path": rel_asm,
        "source_sha256": image["source_sha256"],
        "binary_sha256": image["binary_sha256"],
        "word_count": len(image["words"]),
        "capacity_words": CAPACITY,
        "utilization_pct": round(100.0 * len(image["words"]) / CAPACITY, 2),
        "assembler_warnings": list(image["warnings"]),
        "rtl_files_modified": 0,
        "backends_compared": ["tools/od128_sim.py", "web/src/studio/od128_engine.mjs"],
        "paired_scenarios": paired,
        "all_bit_exact": all_bit_exact and len(image["warnings"]) == 0,
    }


def cross_verify_raw_words(
    raw_words: list[str | int],
    scenarios: list[dict[str, Any]],
) -> dict[str, Any]:
    """Bit-exact cross-verify raw 32-bit instruction words on Python & Node (e.g., negative controls)."""
    int_words = [int(w, 16) if isinstance(w, str) else int(w) for w in raw_words]
    py_results = [_run_python_scenario("raw_words", int_words, sc) for sc in scenarios]

    node_req = json.dumps({
        "mode": "raw_words",
        "raw_words": [f"{w & 0xFFFFFFFF:08x}" for w in int_words],
        "scenarios": scenarios,
    })
    proc = subprocess.run(
        ["node", str(NODE_RUNNER)],
        input=node_req,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    js_results = json.loads(proc.stdout)["results"]
    _require_same_scenarios(py_results, js_results)

    paired: list[dict[str, Any]] = []
    all_bit_exact = True
    for py_r, js_r in zip(py_results, js_results, strict=True):
        trace_match = (
            py_r["trace"] == js_r["trace"]
            and py_r["trace_sha256"] == js_r["trace_sha256"]
            and py_r["terminal_state"] == js_r["terminal_state"]
            and py_r["terminal_edge"] == js_r["terminal_edge"]
            and py_r["final_pc"] == js_r["final_pc"]
            and py_r["final_rx_result"] == js_r["final_rx_result"]
            and py_r["final_rx_valid"] == js_r["final_rx_valid"]
        )
        if not trace_match:
            all_bit_exact = False
        paired.append({
            "python": py_r,
            "node": js_r,
            "trace_bit_exact_match": trace_match,
        })

    return {
        "target": TARGET,
        "interface_id": "0x22",
        "raw_words": [f"{w & 0xFFFFFFFF:08x}" for w in int_words],
        "backends_compared": ["tools/od128_sim.py", "web/src/studio/od128_engine.mjs"],
        "paired_scenarios": paired,
        "all_bit_exact": all_bit_exact,
    }


__all__ = [
    "AssemblyError",
    "CAPACITY",
    "TARGET",
    "cross_verify_asm_program",
    "cross_verify_raw_words",
    "decode_serial_byte",
    "driven_high_runs",
    "uio_in_for_edge",
]
