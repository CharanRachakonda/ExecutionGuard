"""Authenticate provider events before parsing them. No integration is enabled by default."""

import hashlib
import hmac
import json
import os
import re

from fastapi import HTTPException

from .projects import Repository


def event(provider, headers, body, app_handler=None):
    if provider not in ("github", "gitlab"):
        raise HTTPException(404)
    secret = os.getenv("EG_" + provider.upper() + "_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(404, "Webhook disabled.")
    github = provider == "github"
    if github:
        expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        supplied = headers.get("x-hub-signature-256", "")
    else:
        expected = secret
        supplied = headers.get("x-gitlab-token", "")
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(401, "Signature rejected.")
    try:
        data = json.loads(body)
        if github and app_handler and data.get("installation"):
            return app_handler(data, headers)
        if github:
            if headers.get("x-github-event") != "pull_request" or data.get("action") not in (
                "opened",
                "reopened",
                "synchronize",
                "ready_for_review",
            ):
                return None
            pr = data["pull_request"]
            repo = data["repository"]["full_name"]
            if (
                pr.get("draft")
                or pr["head"]["repo"]["full_name"] != repo
                or pr["base"]["repo"]["full_name"] != repo
            ):
                return None
            ref, head = data["number"], pr["head"]["sha"]
        else:
            if headers.get("x-gitlab-event") != "Merge Request Hook":
                return None
            pr = data["object_attributes"]
            if (
                pr["action"] not in ("open", "reopen", "update")
                or pr.get("work_in_progress")
                or pr["source_project_id"] != pr["target_project_id"]
            ):
                return None
            repo = data["project"]["path_with_namespace"]
            ref, head = pr["iid"], pr["last_commit"]["id"]
        config = json.loads(os.getenv("EG_AUTOREVIEW", "{}")).get(provider + "/" + repo)
        if not config:
            return None
        if not re.fullmatch("[0-9a-f]{40}", head) or not (0 < int(ref) < 10**9):
            raise ValueError
        source = Repository(
            provider=provider,
            repo=repo,
            ref=str(ref),
            language=config["language"],
            directory=config.get("directory", ""),
        )
        return dict(
            kind="hook",
            source=source.model_dump(),
            expected=head,
            mode=config.get("mode", "model"),
            generate=config.get("generate", False),
            policies=config.get("policies", []),
        )
    except (ValueError, KeyError, AttributeError, TypeError):
        raise HTTPException(422, "Invalid event or repository configuration.") from None
