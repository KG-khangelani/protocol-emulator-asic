# SPDX-License-Identifier: Apache-2.0
"""Replay each masked signal from the actual Yosys witness VCD."""
from __future__ import annotations

import hashlib

from experiments.protocol_pack.run import require

from .directed import MUTATIONS, pack, trial

FIELDS = {"tick", "drive", "mask", "expected", "observed", "matched"}


def frames(path):
    scope = []
    keys = {}
    values = {}
    now = None
    with path.open(encoding="ascii") as stream:
        for line in stream:
            if line.startswith("$scope "):
                scope.append(line.split()[2])
            elif line.startswith("$upscope "):
                scope.pop()
            elif line.startswith("$var ") and scope == ["witness"]:
                _, _, width, symbol, name, *_ = line.split()
                if name in FIELDS:
                    require(symbol not in keys and all(k[0] != name for k in keys.values()),
                            "duplicate witness signal")
                    keys[symbol] = (name, int(width))
            elif line.startswith("#"):
                stamp = int(line[1:])
                if now is not None and now % 10 == 0:
                    require(values.keys() == FIELDS, "missing witness probes")
                    yield dict(values)
                require(stamp == (0 if now is None else now+5), "VCD spacing")
                now = stamp
            elif line.startswith("b"):
                bits, ident = line[1:].split()
                if ident in keys:
                    name, width = keys[ident]
                    require(len(bits) == width and set(bits) <= set("01x"), "invalid VCD value")
                    values[name] = bits
    require(now is not None and now % 10 == 0, "missing closing timestamp")


def decode(bits, mask):
    """Unknown values are allowed only outside a sampled probe."""
    if "x" in bits:
        unknown = int(bits.replace("1", "0").replace("x", "1"), 2)
        require(not (unknown & mask), "unknown observed bit")
    return int(bits.replace("x", "0"), 2) & mask


def projection(name, rows=None):
    t = trial(name)
    mutation = MUTATIONS.get(name)
    if rows is not None:
        rows = tuple(rows)
        require(len(rows) == len(t.drives), "wrong number of samples")
    h = hashlib.sha256()
    checked = 0
    for tick, drive in enumerate(t.drives):
        wanted = t.checks.get(tick, {})
        mask, expected = pack(t.widths, wanted)
        last_bad = mutation is not None and tick == len(t.drives)-1
        actual = expected
        if last_bad:
            diff = mutation.differences
            require(t.labels[mutation.label] == tick and
                    all(wanted[k] != v for k, v in diff.items()), "ineffective mutation")
            _, actual = pack(t.widths, {**wanted, **diff})
        if rows is not None:
            row = rows[tick]
            require(all(int(row[k], 2) == v for k, v in (
                ("tick", tick), ("drive", drive), ("mask", mask),
                ("expected", expected), ("matched", int(not last_bad)))), f"stimulus {tick}")
            observed = decode(row["observed"], mask)
            require(observed == actual, f"wrong observed bits at sample {tick}")
            actual = observed
        checked += len(wanted)
        h.update(f"{tick}:{drive:x}:{mask:x}:{expected:x}:{actual:x}\n".encode())
    out = dict(checked_samples=len(t.checks), checked_fields=checked,
               projection_sha256=h.hexdigest())
    if mutation:
        tick = t.labels[mutation.label]
        out["fault"] = dict(tick=tick, label=mutation.label,
                            expected={k: t.checks[tick][k] for k in mutation.differences},
                            observed=mutation.differences)
    else:
        out["steps"] = t.labels
    return out
