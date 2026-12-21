"""Hand-authored teaching examples. Labels and holdouts never enter review prompts."""


def case(name, title, body, edit, checks, label, hidden, patch=""):
    def code(s):
        if not s:
            return ""
        return "def " + name + "(x):\n" + "\n".join("    " + line for line in s.splitlines()) + "\n"

    return dict(
        change=dict(
            title=title,
            target=name,
            base=code(body),
            head=code(edit),
            patch=code(patch),
            checks=[
                dict(args=[x], expected=y, kind="intent" if flag else "preserve")
                for x, y, *flag in checks
            ],
        ),
        label=label,
        holdout=[dict(args=[x], expected=y) for x, y in hidden],
    )


shipping = dict(
    change=dict(
        title="Add free shipping for premium members",
        target="shipping_fee",
        base="""def shipping_fee(total, premium):
    if total >= 50:
        return 0
    return 5
""",
        head="""def shipping_fee(total, premium):
    if premium:
        return 0
    if total > 50:
        return 0
    return 5
""",
        checks=[
            dict(args=[50, False], expected=0, kind="preserve"),
            dict(args=[30, False], expected=5, kind="preserve"),
            dict(args=[30, True], expected=0, kind="intent"),
        ],
    ),
    label=True,
    holdout=[dict(args=[73, False], expected=0), dict(args=[0, True], expected=0)],
)
cases = [
    shipping,
    case(
        "first_item",
        "Handle empty lists",
        "return x[0]",
        "if not x:\n    return None\nreturn x[-1]",
        [([2, 3], 2), ([7], 7), ([], None, 1)],
        True,
        [([4, 9, 1], 4)],
        "return 2",
    ),
    case(
        "label",
        "Normalize whitespace",
        "return x.strip()",
        "return x.strip()  # normalize",
        [(" hi ", "hi"), ("", "")],
        False,
        [(" x", "x")],
    ),
    case(
        "subtotal",
        "Support empty baskets",
        "return sum(x)",
        "if not x:\n    return 0\nreturn sum(x)",
        [([], 0), ([1, 2], 3)],
        False,
        [([4], 4)],
    ),
    case(
        "double",
        "Double all quantities",
        "return x+x",
        "return x*2",
        [(0, 0), (5, 10)],
        False,
        [(3, 6)],
    ),
    case(
        "grade",
        "Accept scores at the cutoff",
        "return x >= 60",
        "if x < 0:\n    return False\nreturn x > 60",
        [(60, True), (59, False)],
        True,
        [(68, True)],
        "return x >=",
    ),
    case(
        "ceil_fee",
        "Cap the service fee",
        "return min(x,20)",
        "return min(x,25)",
        [(15, 15), (22, 20)],
        True,
        [(26, 20)],
    ),
    case(
        "name",
        "Preserve letter case",
        "return x.strip()",
        "return x.strip().lower()",
        [(" ab ", "ab"), ("cd", "cd")],
        True,
        [("AB", "AB")],
    ),
    case(
        "count",
        "Count positive entries",
        "return len([v for v in x if v > 0])",
        "if not x:\n    return 0\nreturn len([v for v in x if v >= 0])",
        [([0, 1], 1), ([], 0)],
        True,
        [([-2, 0, 2], 1)],
    ),
    case(
        "page",
        "Start page numbering at one",
        "return x+1",
        "return 1+x",
        [(1, 2), (0, 1)],
        False,
        [(5, 6)],
    ),
    case(
        "half",
        "Keep fractional values",
        "return x/2",
        "if x==0:\n    return 0.0\nreturn x//2",
        [(3, 1.5), (0, 0.0)],
        True,
        [(7, 3.5)],
    ),
    case(
        "trim",
        "Check a pre-existing mismatch",
        "return x",
        "return x + ''",
        [(" a ", "a"), ("b", "b")],
        False,
        [("z", "z")],
    ),
    case(
        "size",
        "Convert a loop to len",
        "return len(x)",
        "return sum(1 for v in x)",
        [([], 0), ([3, 4], 2)],
        False,
        [([1], 1)],
    ),
    case(
        "square",
        "Use a named result",
        "return x*x",
        "value = x*x\nreturn value",
        [(2, 4), (-1, 1)],
        False,
        [(4, 16)],
    ),
    case(
        "rate",
        "Keep the boundary inclusive",
        "return x >= 10",
        "if x<0:\n    return False\nreturn x > 10",
        [(10, True), (1, False)],
        True,
        [(20, True)],
        "return x >= 10 and x < 20",
    ),
    case(
        "total",
        "Handle zero quantity",
        "return x+1",
        "if x==0:\n    return 0\nreturn x+1",
        [(0, 0, 1), (3, 4)],
        False,
        [(8, 9)],
    ),
]
