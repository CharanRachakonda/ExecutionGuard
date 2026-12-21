"""Single-use Linux runner. Only JSON crosses the process boundary."""

import ast
import ctypes as c
import json
import resource
import sys

FUNCTIONS = {
    f.__name__: f
    for f in (
        abs,
        all,
        any,
        bool,
        dict,
        enumerate,
        float,
        int,
        len,
        list,
        max,
        min,
        range,
        reversed,
        round,
        sorted,
        str,
        sum,
        tuple,
        zip,
    )
}
METHODS = set(
    [
        "lower",
        "upper",
        "strip",
        "lstrip",
        "rstrip",
        "split",
        "join",
        "replace",
        "startswith",
        "endswith",
        "count",
        "get",
        "append",
        "index",
    ]
)
ALLOWED = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Return,
    ast.If,
    ast.Assign,
    ast.AugAssign,
    ast.For,
    ast.Expr,
    ast.Break,
    ast.Continue,
    ast.Pass,
    ast.IfExp,
    ast.BoolOp,
    ast.BinOp,
    ast.UnaryOp,
    ast.Compare,
    ast.Call,
    ast.Attribute,
    ast.Subscript,
    ast.Slice,
    ast.Name,
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Dict,
    ast.Load,
    ast.Store,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.And,
    ast.Or,
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.cmpop,
    ast.ListComp,
    ast.comprehension,
    ast.GeneratorExp,
)


def isolate():
    for key, limit in [
        (resource.RLIMIT_CPU, 2),
        (resource.RLIMIT_AS, 128 << 20),
        (resource.RLIMIT_FSIZE, 0),
        (resource.RLIMIT_CORE, 0),
    ]:
        resource.setrlimit(key, (limit, limit))
    lib = c.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = c.c_void_p
    context = c.c_void_p(lib.seccomp_init(0x00050001))  # default EPERM
    if not context:
        raise RuntimeError("Cannot create filter")
    for name in b"write exit exit_group brk mmap munmap mremap mprotect madvise futex clock_gettime rt_sigreturn sigaltstack getpid".split():
        nr = lib.seccomp_syscall_resolve_name(name)
        if nr >= 0 and lib.seccomp_rule_add(context, 0x7FFF0000, nr, 0):
            raise RuntimeError("Cannot add filter")
    if lib.seccomp_load(context):
        raise RuntimeError("Cannot load filter")


def build(source, target):
    tree = ast.parse(source)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("Supply exactly one Python function.")
    fn = tree.body[0]
    if (
        fn.name != target
        or fn.decorator_list
        or fn.returns
        or fn.args.defaults
        or fn.args.kwonlyargs
        or fn.args.kwarg
        or fn.args.vararg
    ):
        raise ValueError(
            "Use the same plain positional function without decorators, annotations or defaults."
        )
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED):
            raise ValueError(f"{type(node).__name__} is outside the supported Python subset.")
        if isinstance(node, ast.FunctionDef) and node != fn:
            raise ValueError("Nested functions are unsupported.")
        if isinstance(node, ast.arg) and node.annotation:
            raise ValueError("Remove type annotations.")
        if isinstance(node, ast.Attribute) and (
            node.attr not in METHODS or not isinstance(node.ctx, ast.Load)
        ):
            raise ValueError("Unsupported method or attribute.")
        if isinstance(node, ast.Call) and not (
            isinstance(node.func, ast.Attribute)
            or (isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS)
        ):
            raise ValueError("Only supported built-in functions and methods may be called.")
    scope = {"__builtins__": FUNCTIONS}
    exec(compile(tree, "<review>", "exec"), scope)
    return scope[target]


def run(data):
    try:
        fn = build(data["code"], data["target"])
    except (ValueError, SyntaxError, TypeError) as e:
        return {"error": str(e)[:300]}
    results = []
    for args in data["inputs"]:
        try:
            value = fn(*args)
        except (
            ArithmeticError,
            IndexError,
            KeyError,
            ValueError,
            TypeError,
            NameError,
            AttributeError,
        ) as e:
            results.append({"exception": type(e).__name__})
            continue
        try:
            encoded = json.dumps(value, allow_nan=False)
            if len(encoded) > 4096:
                return {"error": "Result exceeds 4 KiB."}
            results.append({"value": json.loads(encoded)})
        except (ValueError, TypeError, RecursionError):
            return {"error": "Return values must be finite, serializable JSON."}
    return {"rows": results}


if __name__ == "__main__":
    payload = json.load(sys.stdin)
    isolate()
    print(json.dumps(run(payload), allow_nan=False))
