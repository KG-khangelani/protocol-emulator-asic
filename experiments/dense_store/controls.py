# SPDX-License-Identifier: Apache-2.0
"""Four actual RTL changes with known public casualties, all on the shared store."""
from __future__ import annotations

from hashlib import sha256
import re
import subprocess

from experiments.resident_io.traces import check
from . import firmware, hdl, rtl
from .assembler import assemble
from .model import Trace

CHANGES = {
    "stale": (b"present ? byte_mask : 32'hffffffff", b"byte_mask"),
    "alias": (b"{program_bank, byte_address[4:2]}", b"{1'b0, program_bank[3:0], byte_address[4:2]}"),
    "unlock": (b"load_mode && load_write && !load_error", b"load_mode && load_write"),
    "shadow": (b"instruction = word_zero;", b"instruction = memory_data;"),
}
STORE = "m1_program_store.v"


def mutate(name, data):
    before, after = CHANGES[name]
    check(data[STORE].count(before) == 1, "lost mutation site")
    data[STORE] = data[STORE].replace(before, after)


def experiment(name):
    tr = Trace("full")
    tr.mark("control")
    tr.edge(reset=True)
    if name == "stale":
        for i, b in enumerate((0x33, 0x11, 0x22, 0x5a)):
            tr.edge(b, ui=0xc0+i)
        tr.edge(reset=True)
        tr.edge(0xf0, ui=0xc3)
        tr.edge(ui=0x80)
        field, wrong = "value", 0x33
    elif name == "alias":
        for n in range(129):
            if n % 8 == 0:
                tr.edge(n//8, ui=0xe5)
            tr.edge(n, ui=0xc0 | 4*(n%8))
        field, wrong = "count", 128
    elif name == "unlock":
        tr.edge(0x37, ui=0xc0)
        tr.edge(2, ui=0xe0)
        tr.edge(1, ui=0xe0)
        field, wrong = "status", 32
    else:
        check(name == "shadow", "unknown change")
        lines = [f"SET mask=255 value={b} oe=255" for b in (1, 2, 3, 4)]
        tr.load("short", assemble(firmware.source("full", [*lines, "HALT"]), "full"))
        tr.edge(ui=0x8c)
        tr.edge()
        field, wrong = "value", 4
    from .model import Observation
    seen = bytearray(tr.records[-8:])
    slot = Observation._fields.index(field)
    check(seen[slot] != wrong, "control has no effect")
    seen[slot] = wrong
    data = rtl.sources()
    mutate(name, data)
    record = dict(trace=tr.summary(), altered_store_sha256=sha256(data[STORE]).hexdigest(),
                  field=field, wrong=wrong, offset=tr.summary()["edges"]-1,
                  expected=tr.records[-8:].hex(), got=seen.hex(), detected_by=list(hdl.RTL))
    return tr, record


def run(out, name):
    folder = out / name
    folder.mkdir()
    tr, record = experiment(name)
    trace = tr.save(folder / "bad.hex")
    build = hdl.build(folder, "full", mutation=lambda data: mutate(name, data))
    check(build["sources"][STORE] == record["altered_store_sha256"], "wrong mutation")
    for backend in hdl.RTL:
        command = hdl.command(folder, backend, "bad", trace["edges"])
        test = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        (folder / (backend+"-counterexample.log")).write_bytes(test.stdout)
        failures = re.findall(rb"edge (\d+) stimulus [0-9a-f]{6} expected ([0-9a-f]{16}) got ([0-9a-f]{16})",
                              test.stdout.lower())
        want = tuple(str(record[k]).encode("ascii") for k in ("offset", "expected", "got"))
        check(test.returncode != 0 and failures == [want], ("missing public failure", name, backend, failures))
        print(name, backend, "rejected as expected", record["offset"], flush=True)
    return record
