# SPDX-License-Identifier: Apache-2.0
"""Directed full-address loader, guard, hold, legacy and useful large-ROM checks."""
from __future__ import annotations

from hashlib import sha256
import json

from experiments.resident_io.traces import Trace as V1Trace, check
from experiments.uart_training import firmware as old, run as training
from . import firmware, memory
from .assembler import assemble, load_plan
from .model import Trace
from .rtl import IDS


def targets(kind):
    n = {"full": 12, "seven": 10}[kind]
    texts = dict(train=firmware.train(kind, n), cross=firmware.crossing(kind), stairs=firmware.staircase(kind))
    return {k: assemble(text, kind) for k, text in texts.items()}


def program_info(image):
    return dict(words=len(image["words"]), target=image["target"], binary_sha256=image["binary_sha256"],
                compact_edges=len(load_plan(image)["steps"]), all_edges=len(load_plan(image, compact=False)["steps"]),
                operations=sorted(set(v["opcode"] for v in image["instructions"])))


def patch_word(tr, pc, value):
    check(0 <= pc < 255, "attempt to patch guard")
    memory.select(tr, pc//8)
    for j, b in enumerate(value.to_bytes(4, "little")):
        addr = 4*(pc%8)+j
        r = tr.edge(b, ui=0xc0 | addr)
        check(r.count == 255 and not r.error and r.status == 0, "patch")
        memory.observe(tr, 0x80 | addr, b)


def commit(tr, length):
    r = tr.edge(length, ui=0xe0)
    check(r.status == 32 and r.pc == 0 and r.count == 255 and not r.error, "bad activation")
    memory.observe(tr, 0xa5, 0)
    memory.observe(tr, 0xa0, length)
    for _ in range(2):
        check(tr.edge(enable=False).status == 32, "wrong idle")


def stairs(tr, image):
    tr.load("linear", image, compact=False)
    # Select another program byte without disarming before issuing word zero.
    memory.observe(tr, 0x9c, 8)
    held = []
    visited = []
    for pc in range(255):
        step = tr.edge()
        expected = (pc+1, pc+1, 32+((pc+1) % 32)) if pc < 254 else (254, 254, 190)
        check((step.pc, step.value, step.status) == expected and step.oe == 255,
              ("linear fetch", pc, step))
        visited.append(pc)
        if pc in (0, 126, 127, 128, 253, 254):
            for _ in range(3):
                check(tr.edge(enable=False) == step, "disabled execution moved")
            held.append(step.pc)
    check(tr.edge() == step and tr.edge() == step, "unstable terminal")
    return dict(words_executed=len(set(visited)), paused_after=held, terminal=step.status)


def boundaries(tr):
    tr.mark("boundaries")
    # The preceding image initialized every word. Patch raw words to
    # reach intentional faults that the source assembler would reject.
    jump = 0xfd000000
    halt = 0x80000000
    cases = {
        # destination, word at destination, length, PC sequence including fault, state sequence
        "short": (254, halt, 254, [254, 254], [0, 3]),
        "direct": (255, None, 255, [255, 255], [0, 3]),
        "fall": (254, 0x00010101, 255, [254, 255, 255], [0, 0, 3]),
        "delayed": (254, 0x40000001, 255, [254, 254, 255, 255], [0, 1, 0, 3]),
        "bad_loop": (254, 0x61000000, 255, [254, 254], [0, 3]),
        "loop": (253, 0x61000000, 255, [253, 255, 255], [0, 0, 3]),
        "bad_skip": (254, 0xfe000000, 255, [254, 254], [0, 3]),
        "skip": (253, 0xfe000000, 255, [253, 255, 255], [0, 0, 3]),
        "last_jump": (254, jump | 1 << 16, 255, [254, 1, 1], [0, 0, 2])
    }
    patch_word(tr, 1, halt)
    verdicts = {}
    for name, (dest, word, length, pcs, states) in cases.items():
        patch_word(tr, 0, jump | dest << 16)
        if word is not None:
            patch_word(tr, dest, word)
        commit(tr, length)
        for pc, state in zip(pcs, states, strict=True):
            step = tr.edge()
            check((step.pc, step.status, step.error) == (pc, state*64+32+(pc % 32), 0),
                  ("guard state", name, pc, state, step))
            check(tr.edge(enable=False) == step, "paused guard changed")
        check(tr.edge() == step, ("sticky terminal", name))
        verdicts[name] = dict(pc=step.pc, state=step.status >> 6)
    # Check the interface difference on actual raw manual step and burst.
    for name, opcode in (("manual", 0xa0400000), ("burst", 0xa0600040)):
        patch_word(tr, 0, jump | 240 << 16)
        patch_word(tr, 240, opcode)
        commit(tr, 255)
        check(tr.edge().pc == 240, "missed high-word jump")
        step = tr.edge()
        seven = tr.chip.kind == "seven"
        check((step.status >> 6, step.oe) == ((3, 0) if seven else (int(name == "burst"), 1)),
              "decoder differential")
        verdicts[name] = dict(pc=step.pc, state=step.status >> 6)
    return verdicts


def crossing(tr, image):
    tr.load("crossing", image)
    pcs = [126, 127, 128, 127, 128, 127, 128, 129, 129, 1, 1]
    for j, (r, pc) in enumerate(zip(tr.run([0]*len(pcs)), pcs, strict=True)):
        direction = int(j >= 2)
        check((r.pc, r.status >> 6, r.value, r.oe) ==
              (pc, 2 if j == 10 else int(j == 8), int(j in (2, 4, 6)), direction), "loop crossing")
    return pcs


def legacy(tr):
    """Run the same lower-half load and waveform as E0117, with the ID translated."""
    tr.mark("legacy")
    classic = V1Trace()
    program = old.compile_train("split", 6).image
    load = classic.load("public", program)
    run = [0]*(81*434+4)
    classic.run(run)
    old_result = json.loads(training.EVIDENCE.read_bytes())["model"]["traces"]["six"]
    check(classic.summary() == old_result, "old trace changed")
    projections = bytearray()
    for i in range(load+len(run)):
        controls, ui, ext, status, value, oe = classic.records[6*i:6*i+6]
        r = tr.edge(ext, ui=ui, reset=not (controls & 2), enable=controls & 1)
        if ui == 0x67:
            check(i == 1 and status == 0x22 and r.status == IDS[tr.chip.kind], "legacy ABI mismatch")
            status = r.status
        if ui >= 0xc0:
            value = 0
        check((r.status, r.value, r.oe) == (status, value, oe), ("different lower-half edge", i))
        projections.extend((0 if ui == 0x67 else status, value, oe))
    return dict(**old_result, compared_sha256=sha256(projections).hexdigest())


def long_program(tr, image):
    n = 12 if tr.chip.kind == "full" else 10
    info = program_info(image)
    check(not {"WAIT", "LOOP"}.intersection(info["operations"]) and
          info["words"] == (253 if n == 12 else 243), "wrong training program")
    tr.load("long", image)
    # A second payload pair is installed with data writes alone.
    results = []
    for i, pair in enumerate(((0xa5, 0x3c), (0x00, 0xff))):
        if i:
            for ui, b in zip((0xe1, 0xe4), pair, strict=True):
                step = tr.edge(b, ui=ui)
                check(step.status == 32 and not step.valid and not step.oe, "payload restart")
            tr.edge(enable=False)
            tr.edge(enable=False)
        levels = "1"+"01"*(n*5)+"".join("0"+format(b, "08b")[::-1]+"1" for b in pair)
        wire = bytes(int(c) for c in levels for _ in range(434))
        rows = tr.run([0]*(len(wire)+3))
        check(bytes(r.value for r in rows) == wire+bytes([1]*3)
              and all(r.oe == 1 and not r.error for r in rows)
              and all((r.status >> 6 == 2) == (j >= len(wire)) for j, r in enumerate(rows))
              and {r.pc for r in rows} | {0} == set(range(info["words"])), "high address framing")
        results.append(dict(payloads=list(pair), halt=len(wire)+1, pc=rows[-1].pc,
                            wire_sha256=sha256(wire).hexdigest()))
    return results


def model(kind, out=None):
    tr = Trace(kind)
    programs = targets(kind)
    result = dict(memory=memory.memory(tr), invalid=memory.rejected(tr))
    result["linear"] = stairs(tr, programs["stairs"])
    result["guard"] = boundaries(tr)
    result["crossing"] = crossing(tr, programs["cross"])
    result["legacy"] = legacy(tr)
    result["long"] = long_program(tr, programs["train"])
    result["programs"] = {k: program_info(v) for k, v in programs.items()}
    result["trace"] = tr.save(out / "store.hex") if out else tr.summary()
    return result
