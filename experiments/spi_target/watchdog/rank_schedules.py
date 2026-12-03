"""Replay a 20-simulation selection budget against the frozen E0056 traces."""
import argparse
from collections import Counter
from fractions import Fraction
import gzip
import hashlib
import json
from math import comb
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EVIDENCE = ROOT / "evidence/E0056-spi-target-watchdog"
sys.path.insert(0, str(HERE.parent))
from stress import assess

BUDGET = 20
FEATURES = ("bit", "polarity", "phase_ns", "edge_distance_ns", "since_sck_ns")


def load_frozen(name, checksums):
    raw = (EVIDENCE / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != checksums[name]:
        raise ValueError(f"E0056 input checksum mismatch: {name}")
    return json.loads(gzip.decompress(raw) if name.endswith(".gz") else raw)


def requester_features(frame):
    abort = frame["abort"]
    phase = (abort - 10) % 20  # E0056 core rises at 10 + 20*n ns.
    last_sck = max(t for t in frame["rises"] + frame["falls"] if t <= abort)
    return dict(bit=frame["bit"], polarity=frame["polarity"], phase_ns=phase,
                edge_distance_ns=min(phase, 20 - phase), since_sck_ns=abort - last_sck)


def fit(samples, depth=3):
    """CART with exact split comparisons and a fixed feature/threshold tie order."""
    total = sum(y for _, y in samples)
    best_score = Fraction(total * total, len(samples))
    best = None
    if depth:
        for feature in FEATURES:
            ordered = sorted(samples, key=lambda row: row[0][feature])
            left_sum = 0
            for i, (x, y) in enumerate(ordered[:-1], 1):
                left_sum += y
                if x[feature] == ordered[i][0][feature]:
                    continue
                score = Fraction(left_sum ** 2, i) + Fraction((total - left_sum) ** 2, len(samples) - i)
                if score > best_score:
                    best_score = score
                    best = feature, x[feature]
    if best is None:
        return {"mean_ns": total / len(samples), "n": len(samples)}
    feature, threshold = best
    return {"feature": feature, "threshold": threshold,
            "left": fit([row for row in samples if row[0][feature] <= threshold], depth - 1),
            "right": fit([row for row in samples if row[0][feature] > threshold], depth - 1)}


def predict(tree, x):
    while "feature" in tree:
        tree = tree["left" if x[tree["feature"]] <= tree["threshold"] else "right"]
    return tree["mean_ns"]


def evaluate(scores, labels):
    order = sorted(scores, key=lambda k: (-scores[k], hashlib.sha256(k.encode()).digest()))
    chosen = order[:BUDGET]
    cutoff = scores[chosen[-1]]
    fixed = [labels[k] for k in order if scores[k] > cutoff]
    tied = Counter(labels[k] for k in order if scores[k] == cutoff)
    take = BUDGET - len(fixed)
    possibilities = comb(sum(tied.values()), take)
    # For each possible tied maximum, count subsets with exactly that maximum.
    seen = ways = weighted = hits = 0
    optimum = max(labels[k] for k in order)
    for delay, count in sorted(tied.items()):
        seen += count
        cumulative = comb(seen, take)
        gap = optimum - max([delay, *fixed])
        weighted += (cumulative - ways) * gap
        if gap == 0:
            hits += cumulative - ways
        ways = cumulative
    return {"picks": chosen, "worst_in_fold_ns": optimum,
            "picked_worst_ns": max(labels[k] for k in chosen),
            "expected_gap_ns": round(weighted / possibilities, 6),
            "worst_hit_probability": round(hits / possibilities, 6)}


def benchmark():
    checksums = json.loads((EVIDENCE / "manifest.json").read_bytes())["retained_sha256"]
    schedules = load_frozen("stress-cases.json.gz", checksums)
    cases = {k: v for k, v in schedules.items() if k.startswith("edge-")}
    commands = {k: case["frames"][0]["command"] for k, case in cases.items()}
    if Counter(commands.values()) != {0xA4: 480, 0xA5: 480}:
        raise ValueError("Unexpected E0056 edge schedule population")
    xs = {k: requester_features(case["frames"][0]) for k, case in cases.items()}
    runs = load_frozen("runs.json", checksums)
    labels = {}
    for backend in ("production-rtl", "submitted-netlist"):
        run, = (r for r in runs if r["variant"] == "selected" and r["suite"] == "stress"
                and r["report"]["backend"] == backend)
        traces = load_frozen(run["pins"], checksums)
        labels[backend] = {}
        for k, case in cases.items():
            record = assess(k, case, traces[k])
            if record["errors"]:
                raise ValueError(f"{backend} {k}: {record['errors']}")
            labels[backend][k], = record["abort_ns"]
    folds = {}
    wins = []
    for train, held in ((0xA4, 0xA5), (0xA5, 0xA4)):
        tree = fit([(xs[k], labels["production-rtl"][k]) for k in cases if commands[k] == train])
        test = [k for k in cases if commands[k] == held]
        scores = {"tree": {k: predict(tree, xs[k]) for k in test},
                  "nearest_edge": {k: -xs[k]["edge_distance_ns"] for k in test},
                  "uniform": dict.fromkeys(test, 0)}
        results = {}
        for backend, delays in labels.items():
            metrics = {method: evaluate(rank, delays) for method, rank in scores.items()}
            wins.append(all(metrics["tree"]["expected_gap_ns"] < metrics[m]["expected_gap_ns"]
                            for m in ("nearest_edge", "uniform")))
            peak = max(delays[k] for k in test)
            results[backend] = {"worst_cases": sorted(k for k in test if delays[k] == peak),
                                "methods": metrics}
        folds[f"{train:02X}_to_{held:02X}"] = {"tree": tree, "results": results}
    return {"budget": BUDGET, "schedules": len(cases), "folds": folds,
            "tree_wins_all_comparisons": all(wins)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = benchmark()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps(result, indent=2) + "\n").encode())
    print(f"Scored {result['schedules']} schedules. Tree wins all comparisons: {result['tree_wins_all_comparisons']}")
