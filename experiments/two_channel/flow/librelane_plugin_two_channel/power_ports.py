# SPDX-License-Identifier: Apache-2.0
"""Expose only the full-height supply straps as ports; leave every wire as it is."""
import hashlib
import json
from pathlib import Path
import re

import click
import odb
from reader import click_odb

from macros import NETS, columns, contains, find, rect, wires

DIE = 0, 0, 1724160, 710640
FIRST = {"VPWR": 12880, "VGND": 16980}      # centre of the first regular strap of each net
PITCH, HALF = 50000, 1050
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def regular(net, core, boxes):
    """Centres of the regular straps that no macro interrupts."""
    out = []
    for x in range(FIRST[net], core[2] - HALF + 1, PITCH):
        if not any(x + HALF > b[0] and x - HALF < b[2] for b in boxes): out.append(x)
    return out


def sort_ports(net, rows, core, found, preparation):
    """Every port rectangle must be a full-height strap, half of a macro column, or a repair strap beside a macro."""
    external = [r for r in rows if r[1] <= 10000 and DIE[3] - r[3] <= 10000]
    assert all(r[2] - r[0] == 2 * HALF for r in external), "undersized full-height strap"
    assert sorted((r[0] + r[2]) // 2 for r in external) == regular(net, core, [b for _, _, b in found]), \
        "full-height straps differ from the plan"
    rest = [r for r in rows if r not in external]
    macros = {}
    for name, _, box in found:
        halves = [r for r in rest if any((r[0], r[2]) == (c - HALF, c + HALF) for c in columns(preparation, net, box))]
        below = [r for r in halves if r[3] <= box[1]]
        above = [r for r in halves if r[1] >= box[3]]
        assert len(below) == len(above) == 36 and len(halves) == 72, (name, net, len(below), len(above), len(halves))
        rest = [r for r in rest if r not in halves]
        # pdngen adds one strap per supply in the narrow gap between the core edge and a macro.
        repair = [r for r in rest if r[1] < box[1] and r[3] > box[3] and r[2] < box[0] and core[0] < r[0]
                  and box[0] - core[0] < PITCH]
        assert len(repair) == (1 if box[0] - core[0] < PITCH else 0), (name, net, repair)
        rest = [r for r in rest if r not in repair]
        macros[name] = {"halves": len(halves), "repair": repair}
    assert not rest, ("unexplained supply ports", net, rest)
    return external, macros


def select_ports(db, directory, preparation, configured):
    block = db.getChip().getBlock()
    found = find(block, configured)
    core = rect(block.getCoreArea())
    assert rect(block.getDieArea()) == DIE, "unexpected die"
    directory.mkdir(parents=True, exist_ok=False)
    original_def = directory / "before.def"
    odb.write_def(block, str(original_def))
    plans, rows, macros = [], [], {}
    for name in NETS:
        term = block.findBTerm(name)
        assert term and str(term.getSigType()) == ("POWER" if name == "VPWR" else "GROUND"), "wrong supply terminal"
        real = wires(block, name)
        pins = list(term.getBPins())
        assert len(pins) == 1, "unexpected supply BPin membership"
        boxes = list(pins[0].getBoxes())
        for box in boxes:
            r = rect(box)
            assert box.getTechLayer().getName() == "Metal4", "wrong supply port layer"
            assert r[2] - r[0] >= 2 * HALF, "undersized supply port"
            assert contains(DIE, r), "supply port outside die"
            assert any(contains(w, r) for w in real), "supply port lacks its real conductor"
        external, macros[name] = sort_ports(name, [rect(b) for b in boxes], core, found, preparation)
        for box in boxes:
            keep = rect(box) in external
            rows.append({"net": name, "rectangle_dbu": rect(box), "external": keep})
            if not keep: plans.append(box)
    # All rejection conditions above precede the first edit.
    for box in plans:
        odb.dbBox.destroy(box)
    updated_def = directory / "after.def"
    odb.write_def(block, str(updated_def))
    before, after = split(original_def.read_bytes()), split(updated_def.read_bytes())
    assert before[0] == after[0] and before[2] == after[2], "non-pin DEF content changed"
    assert signal_pins(before[1]) == signal_pins(after[1]), "public signal pin changed"
    kept = {n: sum(r["external"] for r in rows if r["net"] == n) for n in NETS}
    assert len(rows) - len(plans) == sum(kept.values()) and min(kept.values()) == max(kept.values()) > 0
    return {"status": "PASS_EXISTING_FULL_HEIGHT_POWER_PORT_SELECTION", "removed_internal_rectangles": len(plans),
            "kept_full_height_straps": kept, "macros": macros, "ports": rows,
            "unchanged_non_pin_def_sha256": sha(before[0] + before[2]),
            "before_def_sha256": sha(original_def.read_bytes()), "after_def_sha256": sha(updated_def.read_bytes()),
            "scope": "Only power BPin membership changed; all non-pin DEF bytes and all public signal-pin entries are identical."}


def split(raw):
    parts = re.split(rb"(?m)^PINS \d+ ;\n|^END PINS\n", raw)
    assert len(parts) == 3, "unexpected DEF pin section"
    return parts


def signal_pins(raw):
    records = re.split(rb"(?m)^\s*- ", raw)
    return sorted(r for r in records if r.strip() and not r.startswith((b"VPWR ", b"VGND ")))


@click.command()
@click.option("--preparation", type=click.Path(exists=True, path_type=Path), required=True)
@click.option("--macros", required=True)
@click.option("--audit-directory", type=click.Path(path_type=Path), required=True)
@click_odb
def main(reader, preparation, macros, audit_directory, input_db):
    result = select_ports(reader.db, audit_directory, json.loads(preparation.read_bytes()), macros)
    result["input_odb_sha256"] = sha(Path(input_db).read_bytes())
    (audit_directory / "selection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result["status"], result["removed_internal_rectangles"], result["kept_full_height_straps"])


if __name__ == "__main__":
    main()
