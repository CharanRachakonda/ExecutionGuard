"""Multi-file functional review. Only measured test outcomes can authorize a diff."""

from time import perf_counter

from .domain import digest
from .model import Agent, schema
from .projects import TEST_NAMES, context_map, diff_files, run_test, validate_files
from .providers import current


def project_review(p, progress=lambda s: None, sink=lambda e: None):
    start = perf_counter()

    def ms():
        return round(1000 * (perf_counter() - start))

    usage, events, attempts = [], [], []
    tests = dict(p.tests)
    report = dict(
        kind="project",
        input_hash=digest(p.model_dump()),
        language=p.language,
        provider=current().provider if p.mode == "model" else None,
        model=current().model if p.mode == "model" else None,
        usage=usage,
        events=events,
        attempts=attempts,
        findings=[],
        dependencies=context_map(p),
        changed=sorted(k for k in p.base.keys() | p.head.keys() if p.base.get(k) != p.head.get(k)),
        changes=diff_files(p.base, p.head),
        tests=tests,
        policies=p.policies,
        phases_ms={},
    )

    def emit(kind, role, text, claim=None, round_no=None):
        event = dict(kind=kind, role=role, text=text, claim=claim, round=round_no, elapsed_ms=ms())
        events.append(event)
        sink(event)

    def finish(status, reason):
        emit(status, "verifier", reason)
        return dict(report, status=status, reason=reason, ms=ms())

    def agent(role, mission):
        return Agent(role, mission, usage, emit)

    ctx = dict(
        language=p.language,
        task=p.title,
        modules=p.head,
        diff=report["changes"],
        dependencies=report["dependencies"],
        preserve=tests,
        intent=p.intent,
        policy_tests=p.policies,
    )
    emit(
        "submitted",
        "orchestrator",
        f"{len(p.head)} source files. {len(report['changed'])} changed.",
    )
    if p.mode == "model":
        begin = ms()
        red = agent(
            "red",
            "Propose a specific functional regression against the supplied task and expectations. Identify an example and the changed branch. Do not claim execution.",
        )
        blue = agent(
            "blue",
            "Check the claim against imports, branches, intended changes and test validity. Challenge unsupported interpretations.",
        )
        ctx["discussion"] = []
        votes = []
        for n in range(1, p.rounds + 1):
            for role, who, task, choices in [
                (
                    "red",
                    red,
                    "State or defend the regression, responding to prior challenges, or withdraw it.",
                    ["defend", "withdraw"],
                ),
                (
                    "blue",
                    blue,
                    "Can an intended change, guard or invalid test refute this finding?",
                    ["refute", "support", "disputed"],
                ),
            ]:
                reply = who.ask(task, ctx, schema(observation=None, decision=choices), round_no=n)
                ctx["discussion"].append({"role": role, **reply})
                emit("response", role, reply["decision"] + " · " + reply["observation"], round_no=n)
                if role == "blue":
                    votes.append(reply["decision"])
                if reply["decision"] == "withdraw":
                    report["phases_ms"]["Debate"] = ms() - begin
                    return finish("withheld", "Red withdrew the proposed finding.")
        report["phases_ms"]["Debate"] = ms() - begin
        if all(v == "refute" for v in votes):
            return finish("withheld", "Blue refuted the finding in every round.")

    if p.generate and p.mode == "model":
        begin = ms()
        name = TEST_NAMES[p.language]
        if name in (p.base | p.head | tests | p.intent):
            return finish("inconclusive", "Generated test filename is already in use.")
        code = agent(
            "tests",
            "Turn the debated behavior into one concrete preservation check. Account for the final Blue challenge.",
        ).ask(
            f"Write a self-contained test file named {name} that passes on the original behavior shown in the diff and tests the disputed behavior on the proposed modules. Use unittest for Python, node:test for JS/TS, a default-package main class with assert for Java, or a main returning nonzero on failure for C/C++. No Markdown or external packages.",
            ctx,
            schema(code=None),
        )["code"]
        try:
            validate_files(p.base | tests | {name: code}, p.language)
            validate_files(p.head | tests | p.intent | {name: code}, p.language)
        except ValueError:
            return finish("inconclusive", "Generated tests exceeded the project limits.")
        report["phases_ms"]["Test generation"] = ms() - begin
        tests[name] = code
        report["generated"] = name
        emit("generated", "tests", f"Added {name}. Its assumptions must hold on the base.")
    suite = tests | p.intent
    report["suite"] = digest(dict(tests=tests, intent=p.intent, policies=p.policies))

    def execute(label, files, checks):
        progress(label)
        begin = ms()
        rows = {}
        for name, code in checks.items():
            emit("checking", "sandbox", f"{label} · {name}")
            rows[name] = run_test(p.language, files, name, code)
            if rows[name]["status"] == "error":
                break
        report["phases_ms"][label] = ms() - begin
        return dict(revision=digest(files), suite=report["suite"], results=rows)

    def states(run):
        return {k: r["status"] for k, r in run["results"].items()}

    def passed(run, checks):
        return states(run) == dict.fromkeys(checks, "pass")

    base = report["base"] = execute("Base", p.base, tests)
    if not passed(base, tests):
        return finish(
            "inconclusive",
            "Preservation checks need a passing base. Inspect the build and test logs.",
        )
    head = report["head"] = execute("Proposal", p.head, suite)
    if "error" in states(head).values():
        return finish(
            "inconclusive", "The project runner could not complete the proposed revision."
        )
    failed = [name for name in tests if states(head)[name] != "pass"]
    report["failed"] = failed
    if not failed:
        if not passed(head, suite):
            return finish("inconclusive", "Only new expectations failed.")
        return finish("withheld", "No preservation test failed on the proposal.")
    for label, files, checks, prior in [
        ("Base", p.base, tests, base),
        ("Proposal", p.head, suite, head),
    ]:
        replay = execute(label + " replay", files, checks)
        prior["replay"] = replay
        if states(replay) != states(prior):
            return finish("inconclusive", f"{label} results changed during replay.")
    ctx.update(
        failed=failed,
        diagnostics={k: r["detail"] for k, r in head["results"].items() if r["status"] != "pass"},
    )
    report["reproduced"] = True

    def proposals():
        if p.patch:
            yield p.patch
        if p.mode != "model":
            return
        repair = agent(
            "repair",
            "Restore the required behavior in the source. Keep intentional changes. Never alter tests or skip execution.",
        )
        spec = schema(
            edits=dict(type="array", maxItems=6, items=schema(path=sorted(p.head), code=None))
        )
        for _ in range(p.repair_limit):
            ctx["previous"] = [
                dict(edits=a["edits"], reason=a["reason"], diagnostics=a.get("diagnostics"))
                for a in attempts[-2:]
            ]
            answer = repair.ask(
                "Return complete replacement source for each file you need to edit. Only include changed files. No Markdown.",
                ctx,
                spec,
            )
            yield {a["path"]: a["code"] for a in answer["edits"]}

    seen = {digest(p.head), digest(p.base)}
    for edits in proposals():
        candidate = p.head | edits
        attempt = dict(edits=edits, revision=digest(candidate), suite=report["suite"], reason="")
        attempts.append(attempt)
        try:
            if not edits or edits.keys() - p.head.keys() or attempt["revision"] in seen:
                raise ValueError("No change, duplicate patch or complete rollback.")
            validate_files(candidate | suite, p.language)
        except ValueError as e:
            attempt["reason"] = str(e)
            emit("rejected", "verifier", str(e))
            continue
        seen.add(attempt["revision"])
        run = attempt["run"] = execute("Repair " + str(len(attempts)), candidate, suite)
        if "error" in states(run).values():
            return finish("inconclusive", "Repair execution unavailable.")
        if not passed(run, suite):
            attempt["diagnostics"] = {
                k: r["detail"] for k, r in run["results"].items() if r["status"] != "pass"
            }
            attempt["reason"] = "Failed checks in " + ", ".join(attempt["diagnostics"])
            emit("rejected", "verifier", attempt["reason"])
            continue
        replay = execute("Repair replay", candidate, suite)
        run["replay"] = replay
        if not passed(replay, suite):
            return finish("inconclusive", "The repair did not pass replay.")
        prefix = p.source.directory + "/" if p.source and p.source.directory else ""
        for name in failed:
            report["findings"].append(
                dict(
                    summary=(
                        f"The proposal failed to build for {name}."
                        if states(head)[name] == "build_failed"
                        else f"Previously passing check {name} failed on the proposal."
                    ),
                    expectation="policy"
                    if name in p.policies
                    else "generated"
                    if name == report.get("generated")
                    else "preservation",
                    evidence=dict(
                        test=name, base="pass", head=states(head)[name], fixed="pass", replay="pass"
                    ),
                    suite=report["suite"],
                    revisions=[base["revision"], head["revision"], digest(candidate)],
                    patch=diff_files(p.head, candidate, prefix),
                )
            )
        return finish("verified", f"All {len(suite)} test files passed twice.")
    return finish("unresolved", "Failure reproduced. No verified repair was available.")
