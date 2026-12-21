"""Opt-in delivery for pinned repository reviews only."""

import os
from urllib.parse import quote

import httpx

from .domain import Change, digest
from .repository import Source, load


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


def publish(change: Change, report):
    if not change.source or not feedback(report)["findings"] or change.mode != "model":
        raise ValueError("Only verified agent reviews of repository imports may be published.")
    source = Source.model_validate(change.source)
    if not allowed(source):
        raise ValueError("Enable this PR or MR repository and configure a write credential.")
    current = load(source)
    if any(current[k] != getattr(change, k) for k in ("base", "head", "target", "origin")):
        raise ValueError("The repository revisions or editor changed. Import again and rerun.")
    if report["input_hash"] != digest(change.model_dump()):
        raise ValueError("Review no longer matches this input.")
    records = report["findings"]
    f = records[0]
    if f["revisions"] != [digest(change.base), digest(change.head), digest(f["code"])]:
        raise ValueError("Evidence does not match the submitted revisions.")
    # Avoid forwarding arbitrary agent prose, descriptions or unrelated review data.
    body = f"**ExecutionGuard** · {len(records)} reproduced regression(s) in `{source.path}` · head `{current['origin'].split()[-1]}`\n\n"
    for finding in records:
        import json

        body += finding["summary"] + " (" + finding["expectation"] + ")\n\n"
        body += "    " + json.dumps(finding["evidence"], ensure_ascii=True) + "\n\n"
    body += "Verified on the reviewed examples only. Suggested function diff\n\n" + "\n".join(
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
            + os.environ["EG_" + source.provider.upper() + "_WRITE_TOKEN"]
        },
        json={"body": body},
        timeout=15,
    )
    response.raise_for_status()
    return str(response.json()["id"])
