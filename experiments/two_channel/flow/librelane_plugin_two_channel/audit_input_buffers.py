# SPDX-License-Identifier: Apache-2.0
"""Check the connections before and after the nine input buffers of each SRAM."""
import argparse
import hashlib
import json
import re
from pathlib import Path

import odb

from macros import find

PINS = [*(f"A_ADDR[{i}]" for i in range(7)), "A_WEN", "A_DIN[15]"]


def inspect(path):
    db = odb.dbDatabase.create()
    odb.read_db(db, str(path))
    return db, db.getChip().getBlock()


def identify(pin):
    return pin.getInst().getName(), pin.getMTerm().getName()


def public_pins(block):
    return sorted((t.getName(), str(t.getIoType()), str(t.getSigType()),
                   sorted((s.getTechLayer().getName(), s.xMin(), s.yMin(), s.xMax(), s.yMax())
                          for pin in t.getBPins() for s in pin.getBoxes())) for t in block.getBTerms())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--before", required=True, type=Path)
    p.add_argument("--after", required=True, type=Path)
    p.add_argument("--macros", required=True)
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    before_db, before = inspect(a.before)
    after_db, after = inspect(a.after)
    first, second = find(before, a.macros), find(after, a.macros)      # same places on both sides
    original = {i.getName(): i for i in before.getInsts()}
    updated = {i.getName(): i for i in after.getInsts()}
    old_nets = {n.getName(): n for n in before.getNets()}
    nets = {n.getName(): n for n in after.getNets()}
    # The insertion API takes names as prefixes and appends a number, so bind each load by itself.
    added = set(updated) - set(original)
    rows = []
    for k, (name, inst, _) in enumerate(second):
        for index, pin in enumerate(PINS):
            named = [n for n in added if re.fullmatch(f"sram_input_buffer_m{k}_{index}_[0-9]+", n)]
            assert len(named) == 1, (k, index, named)
            net = inst.findITerm(pin).getNet().getName()
            assert re.fullmatch(f"sram_buffered_input_m{k}_{index}_[0-9]+", net), ("TARGET_NET_IDENTITY_CHANGED", name, pin, net)
            rows.append({"macro": name, "pin": pin, "buffer": named[0], "new_net": net,
                         "original_net": first[k][1].findITerm(pin).getNet().getName(),
                         "buffer_location_dbu": updated[named[0]].getLocation()})
    buffers, new_nets = {r["buffer"] for r in rows}, {r["new_net"] for r in rows}
    want = 9 * len(second)
    assert len(rows) == len(buffers) == len(new_nets) == want
    assert set(updated) == set(original) | buffers and not set(original) & buffers
    assert set(nets) == set(old_nets) | new_nets and not set(old_nets) & new_nets
    assert all(updated[n].getMaster().getName() == original[n].getMaster().getName() for n in original)
    assert all(updated[n].getMaster().getName() == "sg13cmos5l_buf_4" for n in buffers)
    restored = {n: {identify(t) for t in net.getITerms() if t.getInst().getName() not in buffers}
                for n, net in nets.items() if n not in new_nets}
    for r in rows:
        buffer, new = updated[r["buffer"]], nets[r["new_net"]]
        assert buffer.findITerm("A").getNet().getName() == r["original_net"], ("BUFFER_INPUT_CHANGED", r)
        assert buffer.findITerm("X").getNet().getName() == r["new_net"]
        assert {identify(t) for t in new.getITerms()} == {(r["buffer"], "X"), (r["macro"], r["pin"])}
        assert not new.getBTerms()
        assert buffer.findITerm("VDD").getNet().getName() == "VPWR"
        assert buffer.findITerm("VSS").getNet().getName() == "VGND"
        restored[r["original_net"]].add((r["macro"], r["pin"]))
    for n, net in old_nets.items():
        assert restored[n] == {identify(t) for t in net.getITerms()}, n
        assert {t.getName() for t in net.getBTerms()} == {t.getName() for t in nets[n].getBTerms()}, n
        assert str(net.getSigType()) == str(nets[n].getSigType())
    assert public_pins(before) == public_pins(after)
    moved = [n for n in original if original[n].getLocation() != updated[n].getLocation()
             or str(original[n].getOrient()) != str(updated[n].getOrient())]
    result = {"status": "PASS_NATIVE_BUFFERS_COLLAPSE_TO_ORIGINAL_CONNECTIVITY",
              "before_odb_sha256": hashlib.sha256(a.before.read_bytes()).hexdigest(),
              "after_odb_sha256": hashlib.sha256(a.after.read_bytes()).hexdigest(),
              "original_instances": len(original), "added_buffers": want,
              "original_instances_moved_by_native_legalization": moved, "connections": rows}
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["status"], want, "buffers")


if __name__ == "__main__":
    main()
