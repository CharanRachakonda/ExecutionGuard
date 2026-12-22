"""Run a same-repository CI review against a pinned head without checking out the change."""

import json
import os
from pathlib import Path

from .jobs import parse, run
from .reporting import feedback


def main():
    env = os.environ
    provider = "gitlab" if env.get("CI_MERGE_REQUEST_IID") else "github"
    gitlab = provider == "gitlab"
    source = dict(
        provider=provider,
        repo=env["CI_PROJECT_PATH" if gitlab else "GITHUB_REPOSITORY"],
        ref=env["CI_MERGE_REQUEST_IID" if gitlab else "EG_PR_NUMBER"],
        language=env["EG_PROJECT_LANGUAGE"],
        directory=env.get("EG_PROJECT_PATH", ""),
    )
    expected = env["CI_COMMIT_SHA" if gitlab else "EG_HEAD"]
    mode = env.get("EG_PROJECT_MODE") or "verify"
    project = parse(
        {
            "kind": "project",
            "source": source,
            "mode": mode,
            "generate": env.get("EG_GENERATE") == "1",
        },
        fetch=True,
    )
    if project.revisions[1] != expected:
        raise ValueError("The revision has changed. Await the new run.")
    result = run(project)
    Path("verified-feedback.json").write_text(json.dumps(feedback(result), indent=2) + "\n")
    summary = f"ExecutionGuard · {result['status']} · {len(result['findings'])} verified findings · {result['ms']} ms"
    print(summary)
    if target := env.get("GITHUB_STEP_SUMMARY"):
        with open(target, "a") as f:
            f.write(summary + "\n")
    return {"verified": 1, "withheld": 0}.get(result["status"], 2)


if __name__ == "__main__":
    raise SystemExit(main())
