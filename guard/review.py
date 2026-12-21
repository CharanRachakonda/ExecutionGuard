import difflib
import os
from time import perf_counter

from .agents import discuss, probes, repairs, structure
from .domain import Change, digest, execute, matches


def diff(a, b, name):
    return "\n".join(
        difflib.unified_diff(
            a.splitlines(),
            b.splitlines(),
            "a/" + name + ".py",
            "b/" + name + ".py",
            lineterm="",
        )
    )


def review(change: Change, progress=lambda stage: None):
    started = perf_counter()
    usage, attempts = [], []
    phases = {}
    last = started

    def stage(label):
        nonlocal last
        now = perf_counter()
        phases[label] = round(1000 * (now - last))
        last = now
        progress(label)

    result = dict(
        title=change.title,
        target=change.target,
        origin=change.origin,
        mode=change.mode,
        model=os.getenv("EG_MODEL") if change.mode == "model" else None,
        input_hash=digest(change.model_dump()),
        changes=diff(change.base, change.head, change.target),
        attempts=attempts,
        usage=usage,
        phases_ms=phases,
        findings=[],
        reproduced=False,
    )

    def finish(status, reason):
        stage("Decision")
        return dict(
            result,
            status=status,
            reason=reason,
            ms=round(1000 * (perf_counter() - started)),
        )

    candidate, survives, claim, challenge, extra = discuss(change, usage)
    result.update(
        candidate=candidate,
        debated=candidate and survives,
        claim=claim,
        challenge=challenge,
    )
    stage("Debate")
    checks = change.checks
    n = len(checks)
    inputs = [c.args for c in checks] + list(probes(checks, extra))
    stage("Test design")
    base = execute(change.base, change.target, inputs)
    head = execute(change.head, change.target, inputs)
    result.update(base=base, head=head, inputs=inputs, checks=[c.model_dump() for c in checks])
    stage("Execution")
    if "error" in base or "error" in head:
        return finish("inconclusive", base.get("error") or head["error"])
    before, after = base["rows"], head["rows"]
    if any(row.get("exception") == "NameError" for row in before + after):
        return finish(
            "inconclusive", "A name could not be resolved. Supply a self-contained function."
        )
    # Only developer-supplied preserve checks can establish a new regression.
    failed = [
        i
        for i, c in enumerate(checks)
        if c.kind == "preserve"
        and matches(before[i], c.expected)
        and not matches(after[i], c.expected)
    ]
    invalid = [
        i
        for i, c in enumerate(checks)
        if c.kind == "preserve" and not matches(before[i], c.expected)
    ]
    guards = [
        i
        for i in range(n, len(inputs))
        if "value" in before[i] and matches(after[i], before[i]["value"])
    ]
    suite = {i: c.expected for i, c in enumerate(checks)}
    suite.update({i: before[i]["value"] for i in guards})
    signature = digest([[inputs[i], value] for i, value in suite.items()])
    result.update(
        witnesses=failed,
        invalid=invalid,
        guards=guards,
        suite=signature,
        reproduced=bool(failed),
    )
    if invalid:
        return finish(
            "inconclusive",
            "A preserved expectation already fails on the base. Check the contract.",
        )
    if not failed:
        if any(not matches(after[i], c.expected) for i, c in enumerate(checks)):
            return finish(
                "inconclusive",
                "An intended change is missing. No new failure of a preserved example was observed.",
            )
        return finish("withheld", "No regression reproduced on the supplied examples.")
    if not any(matches(after[i], v) for i, v in suite.items()):
        return finish(
            "inconclusive",
            "Add a passing control to check that repairs preserve working behavior.",
        )
    for label, code, rows in (("base", change.base, before), ("head", change.head, after)):
        replay = execute(code, change.target, inputs)
        result[label]["replay_ms"] = replay["ms"]
        if "rows" not in replay or digest(replay["rows"]) != digest(rows):
            return finish("inconclusive", f"The {label} observations changed during replay.")
    stage("Reproduction")
    seen = {digest(change.head)}
    for code, source in repairs(change, attempts, usage):
        if digest(code) in seen or len(code) > 8000:
            continue
        seen.add(digest(code))
        run = execute(code, change.target, inputs)
        bad = (
            []
            if "error" in run
            else [i for i, v in suite.items() if not matches(run["rows"][i], v)]
        )
        reason = run.get("error") or (
            "Failed checks " + ", ".join(str(i + 1) for i in bad) if bad else ""
        )
        if not reason and structure(code) == structure(change.base):
            reason = "This revision only reverts the change."
        attempts.append(
            dict(
                code=code,
                source=source,
                run=run,
                failed=bad,
                reason=reason,
                suite=signature,
            )
        )
        stage(f"Attempt {len(attempts)}")
        if not reason:
            # Rebuild independently before releasing a recommendation.
            rerun = execute(code, change.target, inputs)
            attempts[-1]["replay"] = rerun
            if digest(rerun.get("rows")) != digest(run["rows"]):
                attempts[-1]["reason"] = "Replay disagreed or failed."
                return finish("inconclusive", "The repair could not be reproduced.")
            evidence = [
                dict(
                    args=inputs[i],
                    expected=suite[i],
                    base=before[i],
                    head=after[i],
                    fixed=run["rows"][i],
                )
                for i in failed
            ]
            result["findings"] = [
                dict(
                    summary=f"{change.target} regressed on {len(failed)} preserved {'example' if len(failed) == 1 else 'examples'}.",
                    evidence=evidence,
                    patch=diff(change.head, code, change.target),
                    code=code,
                    revisions=[base["revision"], head["revision"], run["revision"]],
                    suite=signature,
                )
            ]
            return finish("verified", f"Repair passed all {len(suite)} checks twice.")
        if len(attempts) >= 6:
            break
    return finish(
        "unresolved",
        "A regression was reproduced, but no repair passed every check. Feedback withheld.",
    )
