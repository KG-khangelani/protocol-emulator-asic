# SPDX-License-Identifier: Apache-2.0
"""What the ODB scripts share: the SRAMs of a design and their supply pins."""
import json

MASTER = "RM_IHPSG13_1P_256x32_c2_bm_bist"
SIZE = 416640, 118780              # nm
NETS = "VPWR", "VGND"
COLUMNS = 36                       # supply columns of each net in one SRAM
nm = lambda text: round(float(text) * 1000)
rect = lambda b: (b.xMin(), b.yMin(), b.xMax(), b.yMax())


def overlaps(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def contains(a, b):
    return a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]


def find(block, configured):
    """[(name, instance, box)] left to right. Exactly the configured SRAMs, in their places, and no other block."""
    want = json.loads(configured) if isinstance(configured, str) else configured
    assert block.getDbUnitsPerMicron() == 1000, "unexpected database units"
    blocks = {i.getName(): i for i in block.getInsts() if i.isBlock() or i.getMaster().getName() == MASTER}
    assert set(blocks) == set(want), ("macros differ from the configuration", sorted(blocks), sorted(want))
    out = []
    for name, (x, y, orient) in want.items():
        i = blocks[name]
        box = rect(i.getBBox())
        assert i.getMaster().getName() == MASTER, (name, i.getMaster().getName())
        assert box == (x, y, x + SIZE[0], y + SIZE[1]), (name, box)
        assert orient == "FS" and str(i.getOrient()) in ("MX", "FS"), (name, orient, str(i.getOrient()))
        assert i.isFixed(), (name, "not fixed")
        out.append((name, i, box))
    out.sort(key=lambda m: m[2])
    assert not any(overlaps(a[2], b[2]) for k, a in enumerate(out) for b in out[:k]), "overlapping macros"
    return out


def wires(block, net):
    """Metal4 supply rectangles of one net."""
    return [rect(s) for w in block.findNet(net).getSWires() for s in w.getWires()
            if not s.isVia() and s.getTechLayer().getName() == "Metal4"]


def supply_pins(preparation, instance, box):
    """[(pin, net, rectangle)] of one FS macro, in chip coordinates. The macro must be tied to the right nets."""
    out = []
    for name, rows in preparation["power_rectangles"].items():
        net = "VGND" if name == "VSS!" else "VPWR"
        assert instance.findITerm(name).getNet().getName() == net, (instance.getName(), name)
        for row in rows:
            x0, y0, x1, y1 = map(nm, row)
            out.append((name, net, (box[0] + x0, box[3] - y1, box[0] + x1, box[3] - y0)))
    assert len(out) == 104, "unexpected SRAM supply pins"
    return out


def columns(preparation, net, box):
    """Centres of the straps that meet the macro's supply columns."""
    out = [box[0] + nm(c) for c in preparation["column_centres"][net]]
    assert len(out) == COLUMNS == len(set(out))
    return out


def bridges(preparation, box, pins, before):
    """The 144 short Metal4 pieces that one macro needs, each checked before anything is drawn."""
    out = []
    for net in NETS:
        for centre in columns(preparation, net, box):
            for side in ("lower", "upper"):
                edge = box[1] if side == "lower" else box[3]
                near = [r for r in before[net] if r[0] == centre - 1050 and r[2] == centre + 1050 and
                        (0 <= edge - r[3] <= 2000 if side == "lower" else 0 <= r[1] - edge <= 2000)]
                assert len(near) == 1, (net, centre, side, near)
                wire = near[0]
                bridge = ((wire[0], wire[3] - 1000, wire[2], edge + 1000) if side == "lower"
                          else (wire[0], edge - 1000, wire[2], wire[1] + 1000))
                assert overlaps(bridge, wire)
                own = [r for _, n, r in pins if n == net and overlaps(bridge, r)]
                assert own and all(bridge[0] >= r[0] and bridge[2] <= r[2] for r in own)
                assert not any(overlaps(bridge, r) for _, n, r in pins if n != net)
                assert bridge[3] <= box[1] + 1000 if side == "lower" else bridge[1] >= box[3] - 1000
                out.append({"net": net, "side": side, "rectangle_dbu": bridge, "existing_wire_dbu": wire})
    assert len(out) == 144 and len({(a["net"], a["rectangle_dbu"]) for a in out}) == 144
    return out


def observe(pins, supply):
    """Every SRAM supply rectangle must touch its own net and never the other one."""
    out = []
    for pin, net, rectangle in pins:
        own = [r for r in supply[net] if overlaps(rectangle, r)]
        other = [r for r in supply["VGND" if net == "VPWR" else "VPWR"] if overlaps(rectangle, r)]
        assert own and not other, (pin, rectangle, own, other)
        out.append({"pin": pin, "net": net, "rectangle_dbu": rectangle, "overlaps": own})
    return out
