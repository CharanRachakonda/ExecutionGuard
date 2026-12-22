"""Opt-in delivery for pinned repository reviews only."""

import os
from urllib.parse import quote

import httpx

from .domain import Change, digest
from .projects import Project, diff_files
from .repository import Source, load, load_project


def allowed(source):
    return (
        source.provider + "/" + source.repo in os.getenv("EG_PUBLISH_REPOS", "").split(",")
        and os.getenv("EG_" + source.provider.upper() + "_WRITE_TOKEN")
        and len(source.ref) < 40
    )


def feedback(report):
    return {
        "status": report["status"],
        "findings": report["findings"] if report["status"] == "verified" else [],
    }


def validate_evidence(change: Change | Project, report, current):
    if not change.source or not feedback(report)["findings"] or change.mode != "model":
        raise ValueError("Only verified agent reviews of repository imports may be published.")
    project = isinstance(change, Project)
    source = change.source
    fields = (
        ("base", "head", "tests", "intent", "revisions")
        if project
        else ("base", "head", "target", "origin")
    )
    if any(current[k] != getattr(change, k) for k in fields):
        raise ValueError("The repository revisions or editor changed. Import again and rerun.")
    if report["input_hash"] != digest(change.model_dump()):
        raise ValueError("Review no longer matches this input.")
    records = report["findings"]
    f = records[0]
    fixed = change.head | report["attempts"][-1]["edits"] if project else f["code"]
    if f["revisions"] != [digest(change.base), digest(change.head), digest(fixed)]:
        raise ValueError("Evidence does not match the submitted revisions.")
    if project:
        prefix = source.directory + "/" if source.directory else ""
        if f["patch"] != diff_files(change.head, fixed, prefix) or any(
            x["suite"] != report["suite"] or x["revisions"] != f["revisions"] for x in records
        ):
            raise ValueError("Publication does not match the verified project.")


def publish(change: Change | Project, report, *, app_token=None):
    project = isinstance(change, Project)
    source = change.source if project else Source.model_validate(change.source)
    if not source or len(source.ref) == 40:
        raise ValueError("A pull request or merge request is required.")
    if app_token:
        if not project or source.provider != "github":
            raise ValueError("Only GitHub project reviews support app delivery.")
        current = load_project(source, token=app_token)
    else:
        if not allowed(source):
            raise ValueError("Enable this PR or MR repository and configure a write credential.")
        current = load_project(source) if project else load(source)
    validate_evidence(change, report, current)
    records = report["findings"]
    f = records[0]
    # Avoid forwarding arbitrary agent prose, descriptions or unrelated review data.
    path = (source.directory or ".") if project else source.path
    revision = change.revisions[-1] if project else current["origin"].split()[-1]
    body = f"**ExecutionGuard** · {len(records)} reproduced regression(s) in `{path}` · head `{revision}`\n\n"
    for finding in records:
        import json

        body += finding["summary"] + " (" + finding["expectation"] + ")\n\n"
        body += "    " + json.dumps(finding["evidence"], ensure_ascii=True) + "\n\n"
    body += "Verified on the reviewed examples only. Suggested diff\n\n" + "\n".join(
        "    " + line for line in f["patch"].splitlines()
    )
    body = body.replace("@", "@\u200b")
    if len(body) > 50000:
        raise ValueError("Feedback exceeds the publication size limit.")
    url = (
        f"https://api.github.com/repos/{source.repo}/issues/{source.ref}/comments"
        if source.provider == "github"
        else f"https://gitlab.com/api/v4/projects/{quote(source.repo, safe='')}/merge_requests/{source.ref}/notes"
    )
    response = httpx.post(
        url,
        headers={
            "Authorization": "Bearer "
            + (app_token or os.environ["EG_" + source.provider.upper() + "_WRITE_TOKEN"])
        },
        json={"body": body},
        timeout=15,
    )
    response.raise_for_status()
    return str(response.json()["id"])
