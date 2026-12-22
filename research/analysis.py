"""Summarize matched experiments without mixing reference-system results or guessing prices."""

import argparse
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import median

from .benchmark import score


def metrics(rows, key):
    m = score(rows, key)
    n = 2 * m["tp"] + m["fp"] + m["fn"]
    m["f1"] = 2 * m["tp"] / n if n else None
    m["coverage"] = (m["tp"] + m["fp"]) / len(rows)
    return m


def paired(rows, left, right, reps=2000):
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[row.get("group", i)].append(row)

    def delta(sample):
        positives = [int(r[right]) - int(r[left]) for r in sample if r["label"]]
        return sum(positives) / len(positives) if positives else None

    rng = random.Random(42)
    values = list(groups.values())
    samples = []
    for _ in range(reps):
        value = delta(r for group in rng.choices(values, k=len(values)) for r in group)
        if value is not None:
            samples.append(value)
    samples.sort()
    bounds = (
        [samples[int(len(samples) * q)] for q in (0.025, 0.975)]
        if samples and len(groups) > 1
        else None
    )
    return dict(
        left=left, right=right, groups=len(groups), recall_delta=delta(rows), bootstrap95=bounds
    )


def summary(result, baseline=None, prices=None):
    rows = [dict(row) for row in result["rows"]]
    if not rows:
        raise ValueError("No observations.")
    model = "E5" in rows[0]
    stages = (
        ["E1", "E2", "E3", "E4", "reproduced", "E5"]
        if model
        else ["candidate", "debated", "head_only", "reproduced", "first", "released"]
    )
    final = stages[-1]
    usage = []
    for row in rows:
        if model:
            row["reproduced"] = row["trace"]["reproduced"]
            row["ms"] = row["trace"]["ms"]
            row["input_hash"] = row["trace"]["input_hash"]
            usage.extend(row["collaboration_usage"])
            usage.extend(row["trace"]["usage"])
        if type(row["label"]) is not bool or any(type(row[x]) is not bool for x in stages):
            raise ValueError("Expected binary labels and decisions.")
    comparisons = [paired(rows, "reproduced", final)]
    if baseline is not None:
        ids = [r["input_hash"] for r in rows]
        if (
            len(set(ids)) != len(ids)
            or set(ids) != set(baseline)
            or any(type(v) is not bool for v in baseline.values())
        ):
            raise ValueError("Reference decisions must align one-to-one by input hash.")
        stages.append("reference")
        for r in rows:
            r["reference"] = baseline[r["input_hash"]]
        comparisons.append(paired(rows, "reference", final))
    times = sorted(row["ms"] for row in rows)
    cost = 0
    for u in usage:
        if (
            not prices
            or u["model"] not in prices
            or any(type(u.get(k)) is not int for k in ("input_tokens", "output_tokens"))
        ):
            cost = None
            break
        rates = prices[u["model"]]
        cost += (rates["input"] * u["input_tokens"] + rates["output"] * u["output_tokens"]) / 1e6
    return dict(
        observations=len(rows),
        metrics={k: metrics(rows, k) for k in stages},
        comparisons=comparisons,
        median_ms=median(times),
        p95_ms=times[math.ceil(len(times) * 0.95) - 1],
        suppressed=sum(r["reproduced"] and r["label"] and not r[final] for r in rows),
        hidden_pass=sum(r["holdout"] is True for r in rows),
        hidden_checked=sum(r["holdout"] is not None for r in rows),
        logged_calls=len(usage),
        estimated_inference_usd=cost,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("results", type=Path)
    p.add_argument("--reference", type=Path)
    p.add_argument("--prices", type=Path)
    args = p.parse_args()

    def read(path):
        return json.loads(path.read_text()) if path else None

    print(
        json.dumps(summary(read(args.results), read(args.reference), read(args.prices)), indent=2)
    )
