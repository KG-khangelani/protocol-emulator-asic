# SPDX-License-Identifier: Apache-2.0
"""Capture an isolated single-clock pulse through three simultaneously running v1 tops."""
from __future__ import annotations

from typing import NamedTuple

from experiments.arrival import proof as local
from experiments.arrival.stimulus import boot_rows
from experiments.protocol_pack.run import digest, run_cmd
from experiments.resident_io.traces import Trace, check
from experiments.token_stream.hdl import compile_system
from . import bound

class Trial(NamedTuple):
    name: str
    onset: int
    width: int = 1
    skew: int = 0
    second: int = -1
    deadline: int | None = None

    @property
    def full(self):
        return self.deadline is not None

    @property
    def last(self):
        return self.deadline if self.full else max(self.onset+self.width, self.second)+20

    def predictions(self, decode):
        t = self.onset if self.width else None
        duration = self.width or 1
        codes, halts = decode.expected(t, duration), decode.halts(t, duration)
        if self.skew:
            codes["phase63"] = decode.expected(t+self.skew, duration)["phase63"]
            halts["phase63"] = decode.halts(t+self.skew, duration)["phase63"]
        if self.second >= 0:
            check(codes["medium"] is None and codes["slow"] is not None, "bad first event")
            codes["medium"] = decode.expected(self.second)["medium"]
            halts["medium"] = decode.halts(self.second)["medium"]
        return codes, halts


def encode(path, group, loads, decode):
    length = max(map(len, loads.values()))
    rows = []
    for name in decode.THREE:
        data = loads[name]
        rows.append([data[0]]*(length-len(data))+data)
    body = [word for cycle in zip(*rows) for word in cycle]
    text, clocks, params = [], 0, {}
    for trial in group:
        text.append(" ".join(map(str, (length, *trial[1:5], trial.last))))
        text.extend(body)
        clocks += length+trial.last+16
        params[trial.name] = dict(**trial._asdict(), last=trial.last)
    path.write_bytes(("\n".join(text)+"\n").encode("ascii"))
    return dict(clocks=clocks, engine_edges=3*clocks, input_sha256=digest(path), cases=params)


def interpret(trial, observations, decode):
    """Only terminal values and the undifferentiated running marker enter the decoder."""
    check(len(observations) == 3, "need three status reads")
    wanted, halts = trial.predictions(decode)
    codes = {}
    for key, (tick, pc, gpio, mask) in zip(decode.THREE, observations):
        table = decode.tables()[key]
        check(mask == table.mask and (gpio & ~mask) == 0, "direction or GPIO")
        check(tick == (-1 if halts[key] is None else halts[key]), "wrong transition time")
        if pc < 0:
            check(pc == -1 and tick == -1 and gpio == 0, "running copy leaked information")
            codes[key] = None
        else:
            check(tick >= 0, "missing HALT")
            table.pins(pc, gpio, mask)
            codes[key] = (pc, gpio >> 2)
    check(codes == wanted, "wrong terminal values")
    # The short campaigns check only prefixes. Their active status can
    # change on later pulses. Never qualify that as a deadline read.
    comparisons = dict(codes=codes, halt_edges=halts)
    if trial.full:
        tick = decode.decode_three(codes, elapsed=trial.last)
        check(tick == (trial.onset if trial.width else None), "wrong full-horizon result")
        comparisons["deadline_tick"] = tick
    elif None not in codes.values():
        # Once every copy has halted, the same values persist to the deadline.
        tick = decode.decode_three(codes)
        correct = dict(skew=trial.onset+trial.skew, repeat=trial.second).get(trial.name, trial.onset)
        check(tick == correct, "wrong latched result")
        comparisons["latched_tick"] = tick
    return comparisons


def model_one(trial, name, image, decode):
    t = Trace()
    t.load("arm", image)
    start = trial.onset+(trial.skew if name == "phase63" else 0)
    first = -1
    gpio = 0
    mask = decode.tables()[name].mask
    for tick in range(-7, trial.last+1):
        stop = start <= tick < start+trial.width or (trial.second >= 0 and tick == trial.second)
        row = t.edge((tick == -1) | (2*stop) | gpio)
        check(row.status >> 5 in (1, 3, 5) and (tick < -1 or row.oe == mask)
              and (row.value & ~row.oe) == 0 and not row.oe & 3, "invalid public status")
        gpio = row.value
        if row.halted and first == -1:
            first = tick
        check(row.halted == (first >= 0), "unstable HALT")
    inspect = row.halted
    read = None
    for _ in range(8):
        row = t.edge(gpio, ui=0x66 if inspect else 0)
        gpio = row.value
        if inspect:
            read = read or row
            check(read == row, "unstable read")
        else:
            check(row.status >> 5 in (1, 3), "unexpected capture")
    return (first, row.status if inspect else -1, gpio if inspect else 0, row.oe)


def model(out, images, cases, decode):
    boots = boot_rows(images)
    jobs = {k: encode(out / (k+".txt"), group, boots, decode) for k, group in cases.items()}
    results = {t.name: interpret(t, [model_one(t, k, images[k].image, decode) for k in decode.THREE], decode)
               for t in cases["short"]}
    check(results["repeat"]["codes"] == results["late-only"]["codes"] and
          results["repeat"]["halt_edges"] != results["late-only"]["halt_edges"],
          "two-event ambiguity disappeared")
    jobs["short"]["observations"] = results
    return jobs


def replay(out, label, backend, job, cases, decode):
    path = out / (label+".txt")
    check(digest(path) == job["input_sha256"], "stimulus changed")
    cmd = [str(out / backend)] if backend == "verilated" else ["vvp", str(out / backend)]
    log = backend+"-"+label
    run_cmd([*cmd, f"+stream={path}"], out, log, 3600)
    lines = (out / (log+".log")).read_text(encoding="utf-8").splitlines()
    group = cases[label]
    check([s for s in lines if s.startswith("CHECKED")] == [f"CHECKED {len(group)} {job['clocks']}"]
          and digest(path) == job["input_sha256"], "incomplete bank")
    rows = [tuple(map(int, row.split()[1:])) for row in lines if row.startswith("READ")]
    check(len(rows) == 3*len(group), "missing status")
    results = {}
    for index, trial in enumerate(group):
        captured = rows[3*index:3*index+3]
        check([r[:2] for r in captured] == [(index, j) for j in range(3)], "wrong observation")
        results[trial.name] = interpret(trial, [r[2:] for r in captured], decode)
    if label == "short":
        check(results == job["observations"], "backend disagrees")
    print(log, job["clocks"], job["engine_edges"], flush=True)
    return dict(clocks=job["clocks"], engine_edges=job["engine_edges"], observations=results)


def hardware(out, production, pdk, jobs, cases, decode):
    rules, graph = local.run(out), bound.run(out)
    masks = [decode.tables()[n].mask for n in decode.THREE]
    check(masks in ([0, 28, 252], [0, 12, 252]), "unknown observation mask")
    bank = (bound.HERE / "bank.sv").read_text(encoding="ascii")
    check(bank.count("mask[1]=28;") == 1, "unexpected bench")
    bench = out / "bank.sv"
    bench.write_bytes(bank.replace("mask[1]=28;", f"mask[1]={masks[1]};").encode())
    build = compile_system(out, production, pdk, None, bench, "bank")
    build["bench_sha256"] = digest(bench)
    backends = {b+"-"+k: replay(out, k, b, jobs[k], cases, decode) for b, k in
                [("verilated", "short"), ("verilated", "long"), ("icarus", "short"), ("gates", "short")]}
    return dict(proofs=rules, graph=graph, build=build, backends=backends)
