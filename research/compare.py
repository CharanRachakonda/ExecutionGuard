"""Paired, trace-based comparison. E1 through E3 never publish to repositories."""

import argparse
import json
from pathlib import Path

from guard.domain import Change, digest, execute, matches
from guard.review import review
from guard.swarm import Orchestrator

from .benchmark import score
from .cases import cases


def one(item):
    c = Change.model_validate({**item["change"], "mode": "model", "patch": ""})
    if c.infer:
        raise ValueError("Provide fixed examples for matched experiments.")
    usage = []
    collaborative = Orchestrator(c, usage, lambda e: None, "collaborative")
    accepted = collaborative.prepare()
    trace = review(c)
    if not item["holdout"] or any(h["args"] in trace["inputs"] for h in item["holdout"]):
        raise ValueError("Replace overlapping holdout inputs before scoring.")
    hold = None
    if trace["findings"]:
        test = execute(trace["findings"][0]["code"], c.target, [h["args"] for h in item["holdout"]])
        hold = "rows" in test and all(
            matches(r, h["expected"]) for r, h in zip(test["rows"], item["holdout"], strict=True)
        )
    return dict(
        title=c.title,
        group=item.get("group", trace["input_hash"]),
        label=item["label"],
        E1=trace["candidate"],
        E2=bool(accepted),
        E3=trace["debated"],
        E4=bool(trace["findings"]) and len(trace["attempts"]) == 1,
        E5=bool(trace["findings"]),
        holdout=hold,
        trace=trace,
        collaboration=collaborative.events,
        collaboration_usage=usage,
    )


def compare(dataset):
    rows = []
    for item in dataset:
        print("Running", item["change"]["title"], flush=True)
        rows.append(one(item))
    return dict(
        dataset_hash=digest(dataset),
        rows=rows,
        metrics={k: score(rows, k) for k in ("E1", "E2", "E3", "E4", "E5")},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", type=Path)
    p.add_argument("--limit", type=int)
    p.add_argument("--output", type=Path, default=Path("comparison.json"))
    args = p.parse_args()
    data = json.loads(args.dataset.read_text()) if args.dataset else cases
    result = compare(data[: args.limit])
    args.output.write_text(json.dumps(result, indent=2))
    print(json.dumps(result["metrics"], indent=2))
