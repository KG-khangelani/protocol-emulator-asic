# SPDX-License-Identifier: Apache-2.0
"""Compile bounded input-dependent GPIO programs to the frozen od128 target."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assembler import CAPACITY, TARGET, artifacts, assemble, json_bytes


def fields(obj, allowed, required):
    if not isinstance(obj, dict) or set(obj) - set(allowed) or not set(required) <= set(obj):
        raise ValueError(f"expected required fields {required}, allowed {allowed}")


def integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"expected integer {lo}..{hi}, got {value!r}")
    return value


def compile_program(spec):
    keys = ("schema", "inputs", "outputs", "body")
    fields(spec, keys, keys)
    if spec["schema"] != "event-program-v1":
        raise ValueError("unsupported event program schema")
    ins, outs = spec["inputs"], spec["outputs"]
    occupied = set()
    for pins in (ins, outs):
        if not isinstance(pins, dict):
            raise ValueError("expected named pin map")
        for name, n in pins.items():
            if not isinstance(name, str) or not name.isidentifier():
                raise ValueError("invalid pin name")
            n = integer(n, 0, 7)
            if n in occupied:
                raise ValueError(f"overlapping pin {n}")
            occupied.add(n)
    if ins.keys() & outs.keys():
        raise ValueError("pin names must be unique")
    code = [f".target {TARGET}"]
    words = labels = 0

    def emit(text):
        nonlocal words
        words += 1
        if words > CAPACITY:
            raise ValueError(f"event program exceeds {CAPACITY} words")
        code.append(text)

    def node(obj):
        nonlocal labels
        fields(obj, ("pulses", "await"), ())
        elapsed = 0
        pulses = obj.get("pulses", [])
        if not isinstance(pulses, list):
            raise ValueError("pulses must be a list")
        for pulse in pulses:
            fields(pulse, ("drive", "ticks"), ("drive", "ticks"))
            drive = pulse["drive"]
            if not isinstance(drive, dict) or not drive or drive.keys() - outs.keys():
                raise ValueError("drive requires named output pins")
            ticks = integer(pulse["ticks"], 1, 65537)
            mask = sum(1 << outs[k] for k in drive)
            value = sum(integer(bit, 0, 1) << outs[k] for k, bit in drive.items())
            emit(f"SET mask={mask} value={value} oe={mask}")
            if ticks > 1:
                emit(f"WAIT cycles={ticks - 2}")
            emit(f"SET mask={mask} value=0 oe=0")
            elapsed += ticks + 1
        if "await" not in obj:
            emit("HALT")
            return elapsed + 1
        gate = obj["await"]
        keys = ("input", "level", "timeout", "match", "miss")
        fields(gate, keys, keys)
        pin = gate["input"]
        if not isinstance(pin, str) or pin not in ins:
            raise ValueError("await requires a named input")
        level = integer(gate["level"], 0, 1)
        timeout = integer(gate["timeout"], 0, 65535)
        label = f"miss_{labels}"
        labels += 1
        emit(f"WAIT_PIN pin={ins[pin]} level={level} timeout={timeout} on_timeout={label}")
        matched = node(gate["match"])
        code.append(f"{label}:")
        missed = node(gate["miss"])
        return elapsed + timeout + 1 + max(matched, missed)

    bound = node(spec["body"])
    source = "\n".join(code) + "\n"
    image = assemble(source)
    return source, image, {"schema": "event-program-cost-v1", "target": TARGET,
                           "words": words, "free_words": CAPACITY - words,
                           "max_accepted_edges_to_halt": bound, "binary_sha256": image["binary_sha256"]}


def unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate JSON key {key!r}")
        data[key] = value
    return data


def build(path, out):
    source, image, cost = compile_program(json.loads(path.read_bytes(), object_pairs_hook=unique))
    files = {**artifacts(image), "program.asm": source.encode(), "cost.json": json_bytes(cost)}
    out.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        (out / name).write_bytes(data)
    return cost


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.spec, args.out), indent=2))
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(2, f"error: {exc}\n")
