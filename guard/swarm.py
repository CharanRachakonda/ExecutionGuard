"""Claim-level state transitions and isolated, bounded model conversations."""

import json
from dataclasses import asdict, dataclass, field
from time import perf_counter

from .domain import Check, digest, execute
from .model import Agent, ModelFailure, schema


@dataclass
class CandidateFinding:
    id: str
    index: int
    hypothesis: str
    state: str = "proposed"
    turns: list = field(default_factory=list)
    controls: list = field(default_factory=list)
    reason: str = ""
    attempts: list = field(default_factory=list)


class Orchestrator:
    def __init__(self, change, usage, sink, policy="debate"):
        self.change = change
        self.start = perf_counter()
        self.sink = sink
        self.policy = policy
        self.events = []
        self.claims = []
        self.checks = list(change.checks)
        self.context = dict(description=change.title, base=change.base, proposed=change.head)

        def role(name, mission):
            return Agent(name, mission, usage, self.emit)

        self.red = role(
            "red",
            "You are the Red Team. Identify concrete unintended return-value changes on preserved inputs.",
        )
        self.blue = role(
            "blue",
            "You are the Blue Team. Independently inspect guards, branches and intended differences. Challenge unsupported claims.",
        )
        self.designer = role(
            "tests",
            "You design focused Python input examples for a specific behavior. Do not write scripts.",
        )
        self.repairer = role(
            "repair",
            "You repair the proposed function. Preserve intended new behavior. Return the complete corrected Python function as a JSON string.",
        )

    def emit(self, kind, role, text, claim=None, round_no=None):
        event = dict(
            kind=kind,
            role=role,
            text=text,
            claim=claim,
            round=round_no,
            elapsed_ms=round(1000 * (perf_counter() - self.start)),
        )
        self.events.append(event)
        self.sink(event)

    def transition(self, c, state, reason):
        c.state = state
        c.reason = reason
        self.emit(state, "orchestrator", reason, c.id)

    def inputs(self, task, context, claim=None):
        response = self.designer.ask(task, context, schema(cases=None), claim)
        try:
            # String encoding permits nested arguments on schema-constrained endpoints.
            args = json.loads(response["cases"])
            if not isinstance(args, list):
                raise ValueError()
            return [
                v
                for v in args[:6]
                if isinstance(v, list)
                and len(v) <= 10
                and len(json.dumps(v, allow_nan=False)) <= 1024
            ]
        except (ValueError, TypeError):
            self.emit("invalid", "tests", "Invalid generated inputs discarded.", claim)
            return []

    def prepare(self):
        if self.change.infer:
            extra = self.inputs(
                'Set cases to a string containing a JSON array of argument lists for existing behavior that must stay unchanged. Include the changed boundary and normal cases. Example for one numeric parameter: "[[0],[1],[5]]".',
                self.context,
            )
            seen = {digest(t.args) for t in self.checks}
            tested = execute(self.change.base, self.change.target, extra)
            for args, row in zip(extra, tested.get("rows", [])):
                if "value" in row and digest(args) not in seen and len(self.checks) < 24:
                    self.checks.append(Check(args=args, expected=row["value"]))
                    seen.add(digest(args))
            self.emit(
                "generated",
                "tests",
                f"Added {len(self.checks) - len(self.change.checks)} expectations from the base revision.",
            )
        options = {f"T{i + 1}": t.model_dump() for i, t in enumerate(self.checks)}
        ids = [k for k, v in options.items() if v["kind"] == "preserve"]
        if not ids:
            raise ModelFailure(
                "No usable preservation examples. Supply a concrete example or improve the input generator."
            )
        self.context["examples"] = options
        proposals = self.red.ask(
            "List up to four distinct preserved examples likely to fail in proposed code. Pick by test ID. For each state the changed condition and expected result in one sentence. If none, return an empty claims list.",
            self.context,
            schema(claims={"type": "array", "maxItems": 4, "items": schema(test=ids, claim=None)}),
        )
        seen = set()
        for p in proposals["claims"]:
            if p["test"] in seen:
                continue
            seen.add(p["test"])
            c = CandidateFinding(
                "C" + str(len(self.claims) + 1), int(p["test"][1:]) - 1, p["claim"][:700]
            )
            self.claims.append(c)
            self.emit("proposed", "red", c.hypothesis, c.id, 1)
        if not self.claims:
            self.emit("withheld", "red", "No candidate was proposed.")
        for c in self.claims:
            self.debate(c)
        return [c for c in self.claims if c.state == "testable"]

    def debate(self, c):
        if self.policy == "single":
            self.transition(c, "testable", "Single-reviewer experiment.")
            return
        if self.policy == "collaborative":
            response = self.blue.ask(
                "Assess the proposed issue jointly. Keep it if it is a plausible regression.",
                dict(self.context, claim=c.hypothesis, test=self.checks[c.index].model_dump()),
                schema(observation=None, decision=["keep", "drop"]),
                c.id,
                1,
            )
            self.emit("response", "blue", response["observation"], c.id, 1)
            self.transition(
                c,
                "testable" if response["decision"] == "keep" else "withheld",
                response["observation"],
            )
            return
        for n in range(1, self.change.rounds + 1):

            def context():
                return dict(
                    self.context,
                    claim=c.hypothesis,
                    focus=self.checks[c.index].model_dump(),
                    discussion=c.turns,
                )

            if n > 1:
                reply = self.red.ask(
                    "Respond directly to Blue's latest objection using the fixed focus input. Defend or withdraw the claim. Give one sentence.",
                    context(),
                    schema(observation=None, decision=["defend", "withdraw"]),
                    c.id,
                    n,
                )
                c.turns.append(dict(role="red", round=n, **reply))
                self.emit(
                    "response", "red", reply["decision"] + " · " + reply["observation"], c.id, n
                )
                if reply["decision"] == "withdraw":
                    self.transition(c, "withheld", "Proposer withdrew after challenge.")
                    return
            challenge = self.blue.ask(
                "Check the exact focused input. State whether an existing guard prevents the reported behavior. Use refute only for a concrete contradiction, support for a plausible regression, disputed if uncertain. Give one sentence.",
                context(),
                schema(observation=None, decision=["support", "disputed", "refute"]),
                c.id,
                n,
            )
            c.turns.append(dict(role="blue", round=n, **challenge))
            self.emit(
                "response",
                "blue",
                challenge["decision"] + " · " + challenge["observation"],
                c.id,
                n,
            )
        if all(t["decision"] == "refute" for t in c.turns if t["role"] == "blue"):
            self.transition(c, "withheld", "Blue consistently refuted this claim across rounds.")
            return
        self.transition(c, "testable", "Execution will resolve the surviving claim.")

    def design(self, active):
        for c in active:
            focus = self.checks[c.index].args
            neighbors = self.inputs(
                "Return cases as a string containing a JSON array of nearby control argument lists with the same types and arity as focus. Change one argument at a time. Use the debate to choose boundary inputs.",
                dict(self.context, focus=focus, claim=c.hypothesis, discussion=c.turns),
                c.id,
            )
            c.controls = [x for x in neighbors if len(x) == len(focus) and x != focus]
            self.emit(
                "designed",
                "tests",
                f"Focus {json.dumps(focus)} · proposed controls {json.dumps(c.controls)}",
                c.id,
            )
            yield from c.controls

    def mark(self, failed):
        for c in self.claims:
            if c.state == "testable":
                if c.index in failed:
                    self.transition(c, "reproduced", "Pass on base and failure on proposed code.")
                else:
                    self.transition(c, "withheld", "Claim did not reproduce on its own input.")

    def patches(self, attempts, failed, rows):
        targets = [c for c in self.claims if c.state == "reproduced"]
        if self.change.patch.strip():
            yield self.change.patch, "Supplied patch"
        for n in range(1, self.change.repair_limit + 1):
            context = dict(
                self.context,
                failures=[
                    dict(expected=self.checks[i].model_dump(), actual=rows[i]) for i in failed
                ],
                claims=[c.hypothesis for c in targets],
                previous=[
                    dict(code=a["code"], diagnostic=a["reason"], failed=a.get("details", []))
                    for a in attempts[-2:]
                ],
            )
            answer = self.repairer.ask(
                "Make the smallest correction to proposed. Satisfy all expected outputs and retain new functionality. Return only a plain function in code. No Markdown, imports, decorators, annotations or defaults.",
                context,
                schema(code=None),
                round_no=n,
            )
            yield answer["code"].strip() + "\n", "Repair agent"

    def complete(self, result, status, reason):
        for c in self.claims:
            if c.state == "reproduced":
                c.attempts = [a["run"]["revision"] for a in result["attempts"]]
                self.transition(c, status, reason)
            elif c.state in ("testable", "proposed"):
                self.transition(c, "inconclusive", reason)
        self.emit(status, "verifier", reason)
        result.update(events=self.events, claims=[asdict(c) for c in self.claims])
