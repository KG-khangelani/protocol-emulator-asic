# SPDX-License-Identifier: Apache-2.0
"""Check every SRAM of the finished layout: power straps, bridges, clock and signal pins."""
import argparse
import hashlib
import json
from pathlib import Path

import odb

from macros import NETS, bridges, find, observe, supply_pins, wires


def drivers(net):
    return [t for t in net.getITerms() if t.isOutputSignal()] + [t for t in net.getBTerms() if str(t.getIoType()) == "INPUT"]


def signals(name, inst):
    """Every input has exactly one driver, every read bit has a load, and only constants drive the test inputs."""
    counts, clock = {"inputs": 0, "outputs": 0, "constant": 0}, None
    for t in inst.getITerms():
        leaf, net = t.getMTerm().getName(), t.getNet()
        if str(t.getSigType()) in ("POWER", "GROUND"): continue
        assert net is not None, (name, leaf, "unconnected")
        if t.isOutputSignal():
            assert [x.getMTerm().getName() for x in drivers(net)] == [leaf], (name, leaf, "driven twice")
            assert len(net.getITerms()) > 1, (name, leaf, "unused")
            counts["outputs"] += 1
            continue
        source = drivers(net)
        assert len(source) == 1, (name, leaf, "drivers", len(source))
        counts["inputs"] += 1
        tie = "tie" in source[0].getInst().getMaster().getName() if hasattr(source[0], "getInst") else False
        counts["constant"] += tie
        assert tie or not leaf.startswith("A_BIST"), (name, leaf, "test input is not constant")
        assert net.getWire() is not None, (name, leaf, "not routed")
        if leaf == "A_CLK":
            assert str(net.getSigType()) == "CLOCK", (name, "clock net type", str(net.getSigType()))
            clock = net.getName()
    assert counts["outputs"] == 32 and clock, (name, counts)
    return {**counts, "clock_net": clock}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--odb", required=True, type=Path)
    p.add_argument("--preparation", required=True, type=Path)
    p.add_argument("--macros", required=True)
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    db = odb.dbDatabase.create()
    odb.read_db(db, str(a.odb))
    block = db.getChip().getBlock()
    preparation = json.loads(a.preparation.read_bytes())
    supply = {n: wires(block, n) for n in NETS}
    rows = {}
    for name, inst, box in find(block, a.macros):
        pins = supply_pins(preparation, inst, box)
        # The straps, without the bridges that connect.py drew, must ask for exactly the bridges that are there.
        drawn = {n: [r for r in supply[n] if not (r[2] - r[0] == 2100 and r[3] - r[1] < 5000)] for n in NETS}
        planned = bridges(preparation, box, pins, drawn)
        missing = [b for b in planned if b["rectangle_dbu"] not in supply[b["net"]]]
        assert not missing, (name, "missing bridges", missing)
        rows[name] = {"box_dbu": box, "bridges": len(planned), "supply_rectangles": len(observe(pins, supply)), **signals(name, inst)}
    result = {"status": "PASS_EVERY_SRAM_POWERED_AND_CONNECTED", "odb_sha256": hashlib.sha256(a.odb.read_bytes()).hexdigest(),
              "macros": rows, "metrics": {
                  "sram__macro__count": len(rows),
                  "sram__power_bridge__count": sum(r["bridges"] for r in rows.values()),
                  "sram__supply_rectangle__count": sum(r["supply_rectangles"] for r in rows.values())}}
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["status"], json.dumps(rows))


if __name__ == "__main__":
    main()
