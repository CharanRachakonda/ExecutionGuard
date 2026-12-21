"""Deterministic comparison baseline and shared syntax utilities."""

import ast
import difflib
import json

from .domain import digest


def structure(src):
    try:
        return ast.dump(ast.parse(src))
    except (SyntaxError, ValueError, RecursionError):
        return None


def discuss(change, usage):
    left, right = structure(change.base), structure(change.head)
    changed = left != right
    guards = change.head.count("if ")
    claim = f"The edit to {change.target} may change a required return value."
    challenge = (
        f"Found {guards} conditional branches. Compare the preserved examples and check intended changes separately."
        if changed
        else "Both functions have the same syntax tree. The edit appears cosmetic."
    )
    return change.base != change.head, changed, claim, challenge, []


def probes(checks, extra):
    seen = {digest(c.args) for c in checks}

    def neighbors():
        yield from extra
        for check in checks:
            for i, x in enumerate(check.args):
                variants = []
                if type(x) is int:
                    variants = [x - 1, x + 1, 0, 1]
                elif type(x) is bool:
                    variants = [not x]
                elif isinstance(x, str):
                    variants = ["", x.strip(), x.upper(), x + " "]
                elif isinstance(x, list):
                    variants = [[], x[:1], x + x[:1]]
                for y in variants:
                    yield check.args[:i] + [y] + check.args[i + 1 :]

    for args in neighbors():
        if (
            isinstance(args, list)
            and len(args) <= 10
            and len(json.dumps(args)) < 1024
            and digest(args) not in seen
        ):
            seen.add(digest(args))
            yield args
            if len(seen) >= len(checks) + 8:
                break


def repairs(change, attempts, usage):
    if change.patch.strip():
        yield change.patch, "Supplied patch"
    # Reverse one changed line or hunk at a time, preserving unrelated edits.
    base, head = change.base.splitlines(), change.head.splitlines()
    for tag, i, j, k, stop in difflib.SequenceMatcher(
        None, base, head, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            continue
        if j - i == stop - k and stop - k > 1:
            for n in range(stop - k):
                yield (
                    "\n".join(head[: k + n] + [base[i + n]] + head[k + n + 1 :]) + "\n",
                    "Restore changed line",
                )
        yield "\n".join(head[:k] + base[i:j] + head[stop:]) + "\n", "Restore changed block"
    # Search bounded single-operator revisions for changes sharing a line.
    swaps = {
        ast.Lt: ast.LtE,
        ast.LtE: ast.Lt,
        ast.Gt: ast.GtE,
        ast.GtE: ast.Gt,
        ast.Eq: ast.NotEq,
        ast.NotEq: ast.Eq,
        ast.Add: ast.Sub,
        ast.Sub: ast.Add,
        ast.Div: ast.FloorDiv,
        ast.FloorDiv: ast.Div,
    }
    tree = ast.parse(change.head)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.slice, ast.UnaryOp)
            and isinstance(node.slice.op, ast.USub)
        ):
            old = node.slice
            node.slice = ast.Constant(value=0)
            yield ast.unparse(tree) + "\n", "Restore first index"
            node.slice = old
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in swaps:
            old = node.ops[0]
            node.ops[0] = swaps[type(old)]()
            yield ast.unparse(tree) + "\n", "Adjust comparison"
            node.ops[0] = old
        if isinstance(node, ast.BinOp) and type(node.op) in swaps:
            old = node.op
            node.op = swaps[type(old)]()
            yield ast.unparse(tree) + "\n", "Adjust arithmetic"
            node.op = old
