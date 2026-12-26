# SPDX-License-Identifier: Apache-2.0
"""Join the straps above and below each SRAM to its power pins without crossing its interior."""
from collections import Counter
import hashlib
import json
from pathlib import Path

import click
import odb
from reader import click_odb

from macros import NETS, bridges, find, observe, supply_pins, wires


def identity(block):
    """Everything but the supply wires: instances, places, connections and public pins."""
    instances = sorted((i.getName(), i.getMaster().getName(), i.getLocation(), str(i.getOrient()),
                        str(i.getPlacementStatus())) for i in block.getInsts())
    nets = sorted((n.getName(), str(n.getSigType()),
                   sorted(t.getInst().getName() + "/" + t.getMTerm().getName() for t in n.getITerms()),
                   sorted(t.getName() for t in n.getBTerms())) for n in block.getNets())
    pins = sorted((t.getName(), str(t.getIoType()), str(t.getSigType()),
                   sorted((b.getTechLayer().getName(), b.xMin(), b.yMin(), b.xMax(), b.yMax())
                          for p in t.getBPins() for b in p.getBoxes())) for t in block.getBTerms())
    return hashlib.sha256(json.dumps([instances, nets, pins], sort_keys=True).encode()).hexdigest()


def connect(db, preparation, configured):
    block = db.getChip().getBlock()
    found = find(block, configured)
    original = identity(block)
    before = {n: wires(block, n) for n in NETS}
    pins = {name: supply_pins(preparation, inst, box) for name, inst, box in found}
    added = {name: bridges(preparation, box, pins[name], before) for name, _, box in found}
    every = [a for rows in added.values() for a in rows]
    assert len({(a["net"], a["rectangle_dbu"]) for a in every}) == 144 * len(found), "macros share a bridge"
    # All rejection conditions above precede the first edit.
    layer = db.getTech().findLayer("Metal4")
    swires = {n: odb.dbSWire_create(block.findNet(n), "ROUTED") for n in before}
    for a in every:
        assert odb.dbSBox_create(swires[a["net"]], layer, *a["rectangle_dbu"], "STRIPE") is not None
    assert identity(block) == original
    after = {n: wires(block, n) for n in before}
    for net in before:
        assert Counter(after[net]) == Counter(before[net]) + Counter(a["rectangle_dbu"] for a in every if a["net"] == net)
    seen = {name: observe(rows, after) for name, rows in pins.items()}
    return {"status": "PASS_GEOMETRY_CONNECTIONS_GRID_CHECK_PENDING", "logical_identity_before_and_after": original,
            "macros": {name: {"box_dbu": box, "added_rectangles": added[name], "supply_rectangles": seen[name]}
                       for name, _, box in found},
            "before_wire_counts": {n: len(v) for n, v in before.items()},
            "after_wire_counts": {n: len(v) for n, v in after.items()}}


@click.command()
@click.option("--preparation", type=click.Path(exists=True, path_type=Path), required=True)
@click.option("--macros", required=True)
@click.option("--report", type=click.Path(path_type=Path), required=True)
@click_odb
def main(reader, preparation, macros, report, input_db):
    result = connect(reader.db, json.loads(preparation.read_bytes()), macros)
    result.update(input_odb_sha256=hashlib.sha256(Path(input_db).read_bytes()).hexdigest(),
                  preparation_sha256=hashlib.sha256(preparation.read_bytes()).hexdigest())
    report.write_text(json.dumps(result, indent=2) + "\n")
    print(result["status"], len(result["macros"]), "macros")


if __name__ == "__main__":
    main()
