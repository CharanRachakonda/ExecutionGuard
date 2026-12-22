"""Reproducible paired synthetic regressions on the supported HumanEval subset."""

import argparse
import ast
import copy
import gzip
import hashlib
import json
from pathlib import Path

from guard.agents import probes
from guard.domain import Change, digest, execute, matches

from .benchmark import evaluate

SHA256 = "b796127e635a67f93fb35c04f4cb03cf06f38c8072ee7cee8833d7bee06979ef"


def literal_checks(text):
    """Never run a dataset's tests in the orchestrator."""
    rows = {}
    for check in ast.walk(ast.parse(text)):
        if not isinstance(check, ast.Assert):
            continue
        expr = check.test
        if (
            not isinstance(expr, ast.Compare)
            or len(expr.ops) != 1
            or not isinstance(expr.ops[0], ast.Eq)
        ):
            continue
        call = expr.left
        if (
            not isinstance(call, ast.Call)
            or call.keywords
            or not isinstance(call.func, ast.Name)
            or call.func.id != "candidate"
        ):
            continue
        try:
            args = [ast.literal_eval(a) for a in call.args]
            expected = ast.literal_eval(expr.comparators[0])
            row = json.loads(json.dumps(dict(args=args, expected=expected), allow_nan=False))
            if len(json.dumps(row)) <= 900:
                rows[digest(row["args"])] = row
        except (TypeError, ValueError):
            continue
    return list(rows.values())[:20]


def mutations(fn):
    swaps = {
        ast.Add: ast.Sub,
        ast.Sub: ast.Add,
        ast.Lt: ast.GtE,
        ast.Gt: ast.LtE,
        ast.GtE: ast.Lt,
        ast.LtE: ast.Gt,
        ast.Eq: ast.NotEq,
        ast.NotEq: ast.Eq,
    }
    for node in ast.walk(fn):
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in swaps:
            prev = node.ops[0]
            node.ops[0] = swaps[type(prev)]()
            yield ast.unparse(fn)
            node.ops[0] = prev
        if isinstance(node, ast.BinOp) and type(node.op) in swaps:
            prev = node.op
            node.op = swaps[type(prev)]()
            yield ast.unparse(fn)
            node.op = prev
    for node in ast.walk(fn):
        if isinstance(node, ast.Return) and node.value:
            prev = node.value
            node.value = ast.Constant(None)
            yield ast.unparse(fn)
            node.value = prev


def pair(item):
    checks = literal_checks(item["test"])
    if len(checks) < 3:
        return []
    target = item["entry_point"]
    fn = next(
        n
        for n in ast.parse(item["prompt"] + item["canonical_solution"]).body
        if isinstance(n, ast.FunctionDef) and n.name == target
    )
    fn.returns = None
    for arg in fn.args.args:
        arg.annotation = None
    if ast.get_docstring(fn):
        fn.body.pop(0)
    base = ast.unparse(fn)
    inputs = [row["args"] for row in checks]

    def results(code):
        run = execute(code, target, inputs)
        return [matches(r, c["expected"]) for r, c in zip(run.get("rows", []), checks)]

    if results(base) != [True] * len(checks):
        return []
    clone = copy.deepcopy(fn)
    clone.body.insert(0, ast.Pass())
    negative = ast.unparse(clone)
    if results(negative) != [True] * len(checks):
        return []
    # The same behavior-preserving edit is present in both arms.
    for mutant in mutations(clone):
        match = results(mutant)
        if not match or all(match):
            continue
        for n in range(len(checks) - 1, -1, -1):
            visible = [c for i, c in enumerate(checks) if i != n]
            c = Change(
                base=base,
                head=mutant,
                title="Preserve the behavior of " + target,
                target=target,
                checks=visible,
            )
            if checks[n]["args"] in list(probes(c.checks, [])):
                continue
            return [
                dict(
                    group=item["task_id"],
                    label=label,
                    change={**c.model_dump(), "head": code},
                    holdout=[checks[n]],
                )
                for label, code in [(True, mutant), (False, negative)]
            ]
    return []


def build(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Unexpected dataset version")
    source = [json.loads(line) for line in gzip.open(path)]
    dataset = []
    for item in source:
        dataset.extend(pair(item))
    return dataset, len(source)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path)
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    dataset, total = build(args.input)
    args.dataset.write_text(json.dumps(dataset, indent=2))
    print(len(dataset), "changes", flush=True)
    result = evaluate(dataset)
    for case, row in zip(dataset, result["rows"], strict=True):
        row["group"] = case["group"]
    result.update(source_sha256=SHA256, source_tasks=total, eligible_tasks=len(dataset) // 2)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["metrics"])
