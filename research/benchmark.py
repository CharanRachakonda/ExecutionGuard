"""Run from the repository root with python -m research.benchmark."""

import argparse
import json
import platform
from pathlib import Path
from statistics import median

from guard.domain import Change, digest, execute, matches
from guard.review import review

from .cases import cases


def score(rows, key):
    tp = sum(r[key] and r["label"] for r in rows)
    fp = sum(r[key] and not r["label"] for r in rows)
    fn = sum(not r[key] and r["label"] for r in rows)
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        tn=len(rows) - tp - fp - fn,
        precision=tp / (tp + fp) if tp + fp else None,
        recall=tp / (tp + fn) if tp + fn else None,
    )


def evaluate(dataset, mode="local"):
    rows = []
    for item in dataset:
        c = Change.model_validate({**item["change"], "mode": mode})
        r = review(c)
        if not item["holdout"] or any(h["args"] in r["inputs"] for h in item["holdout"]):
            raise ValueError(f"{c.title} needs held-out inputs distinct from every review input.")
        holdout = None
        if r["findings"]:
            test = execute(r["findings"][0]["code"], c.target, [h["args"] for h in item["holdout"]])
            holdout = "rows" in test and all(
                matches(row, h["expected"])
                for row, h in zip(test["rows"], item["holdout"], strict=True)
            )
        rows.append(
            dict(
                title=c.title,
                label=item["label"],
                candidate=r["candidate"],
                debated=r["debated"],
                head_only=bool(
                    "rows" in r.get("head", {})
                    and any(
                        t.kind == "preserve" and not matches(r["head"]["rows"][i], t.expected)
                        for i, t in enumerate(c.checks)
                    )
                ),
                reproduced=r["reproduced"],
                first=bool(r["findings"]) and len(r["attempts"]) == 1,
                released=bool(r["findings"]),
                holdout=holdout,
                ms=r["ms"],
                attempts=len(r["attempts"]),
                status=r["status"],
                input_hash=r["input_hash"],
                usage=r["usage"],
                model=r["model"],
            )
        )
    return dict(
        python=platform.python_version(),
        mode=mode,
        dataset_hash=digest(dataset),
        rows=rows,
        median_ms=median(row["ms"] for row in rows),
        metrics={
            k: score(rows, k)
            for k in ("candidate", "debated", "head_only", "reproduced", "first", "released")
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--output", type=Path, default=Path("research/results.json"))
    parser.add_argument("--model", action="store_true")
    args = parser.parse_args()
    output = evaluate(
        json.loads(args.dataset.read_text()) if args.dataset else cases,
        "model" if args.model else "local",
    )
    print(json.dumps(output["metrics"], indent=2))
    args.output.write_text(json.dumps(output, indent=2) + "\n")
