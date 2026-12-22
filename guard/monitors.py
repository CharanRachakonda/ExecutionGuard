"""Admin-managed repository rules and GitHub App registration for one trusted workspace."""

import json
import os
import secrets
import sqlite3
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import Field

from . import github_app as gh
from .domain import Record
from .model import configured
from .projects import python_only, ready
from .reporting import publish

REG_COOKIE = "__Host-eg-register"
FIELDS = {
    "id": "APP_ID",
    "slug": "APP_SLUG",
    "pem": "APP_PRIVATE_KEY",
    "webhook_secret": "WEBHOOK_SECRET",
    "client_id": "CLIENT_ID",
    "client_secret": "CLIENT_SECRET",
}


class Remove(Record):
    repo: str = Field(pattern=gh.NAME, max_length=140)


def seal():
    import base64
    import hashlib

    return Fernet(
        base64.urlsafe_b64encode(hashlib.sha256(os.environ["EG_APP_SEAL"].encode()).digest())
    )


def registration_ready():
    return bool(
        os.getenv("EG_APP_SEAL")
        and os.getenv("EG_GITHUB_OWNER_ID", "").isdigit()
        and gh.public_url()
        and not gh.configured()
    )


def activate(data):
    if data["owner"] != os.environ["EG_GITHUB_OWNER_ID"] or data["origin"] != gh.public_url():
        raise ValueError("The app backup belongs to another workspace.")
    for k, v in FIELDS.items():
        os.environ["EG_GITHUB_" + v] = str(data[k])


def setup(sql):
    sql("CREATE TABLE IF NOT EXISTS github_monitors (repo TEXT PRIMARY KEY, rule TEXT NOT NULL)")
    sql(
        "CREATE TABLE IF NOT EXISTS github_sessions (id TEXT PRIMARY KEY,owner TEXT,expires INTEGER)"
    )
    sql("CREATE TABLE IF NOT EXISTS github_applied (job TEXT PRIMARY KEY, result TEXT)")
    sql("CREATE TABLE IF NOT EXISTS github_registration (id INTEGER PRIMARY KEY, sealed TEXT)")
    if os.getenv("EG_APP_SEAL"):
        old = sql("SELECT sealed FROM github_registration WHERE id=1")
        if not old and os.getenv("EG_GITHUB_BACKUP"):
            backup = json.loads(seal().decrypt(os.environ["EG_GITHUB_BACKUP"].encode()))
            activate(backup["app"])
            for m in backup["rules"]:
                rule = gh.Monitor.model_validate(m)
                sql(
                    "INSERT OR IGNORE INTO github_monitors VALUES (?,?)",
                    (rule.repo, rule.model_dump_json()),
                )
            save_registration(sql, backup["app"])
        elif old:
            activate(json.loads(seal().decrypt(old[0]["sealed"].encode())))


def save_registration(sql, data):
    encrypted = seal().encrypt(json.dumps(data).encode()).decode()
    sql("INSERT INTO github_registration VALUES (1,?)", (encrypted,))
    activate(data)


def lookup(sql, repo):
    row = sql("SELECT rule FROM github_monitors WHERE repo=?", (repo,))
    return gh.Monitor.model_validate_json(row[0]["rule"]) if row else None


def active(sql, event):
    if not event or not event.get("installation"):
        return None
    monitor = lookup(sql, event["source"]["repo"])
    if (
        not monitor
        or not monitor.enabled
        or monitor.installation != event["installation"]
        or monitor.repo_id != event["repo_id"]
        or monitor.source(event["source"]["ref"]).model_dump() != event["source"]
        or not (monitor.pushes if event.get("branch") else monitor.pulls)
    ):
        return None
    return monitor


def app_event(data, headers, sql):
    typ = headers.get("x-github-event")
    if typ not in ("pull_request", "push"):
        return None
    if data.get("sender", {}).get("login") == gh.slug() + "[bot]":
        return None
    repo = data["repository"]
    rule = lookup(sql, repo["full_name"])
    if (
        not rule
        or not rule.enabled
        or rule.repo_id != repo["id"]
        or rule.installation != data.get("installation", {}).get("id")
    ):
        return None
    extra = {}
    if typ == "push":
        if (
            not rule.pushes
            or data.get("deleted")
            or not data["ref"].startswith("refs/heads/")
            or not data["ref"][11:]
            or data["after"] == "0" * 40
        ):
            return None
        head = ref = data["after"]
        extra = dict(branch=data["ref"][11:], before=data["before"])
    else:
        if not rule.pulls or data["action"] not in (
            "opened",
            "reopened",
            "synchronize",
            "ready_for_review",
        ):
            return None
        pr = data["pull_request"]
        if pr.get("draft") or any(
            (pr[side].get("repo") or {}).get("id") != rule.repo_id for side in ("head", "base")
        ):
            return None
        head = pr["head"]["sha"]
        ref = str(data["number"])
    import re

    if not re.fullmatch("[a-f0-9]{40}", head):
        raise ValueError
    return dict(
        kind="hook",
        source=rule.source(ref).model_dump(),
        expected=head,
        repo_id=rule.repo_id,
        installation=rule.installation,
        mode="model" if rule.repair else "verify",
        generate=rule.generate,
        policies=[],
        comments=rule.comments and typ == "pull_request",
        **extra,
    )


def comment(monitor, change, report):
    if (
        change.source != monitor.source(change.source.ref)
        or len(change.source.ref) == 40
        or not monitor.pulls
    ):
        raise ValueError("Invalid pull request.")
    token, _ = gh.token_for(monitor, "pull_requests")
    gh.check_pr(change.source, token, change.revisions[-1])
    return publish(change, report, app_token=token)


def auto_comment(sql, job, event, change, report):
    if not event.get("comments") or report["status"] != "verified":
        return
    current = active(sql, event)
    if not current or not current.comments or not current.repair:
        return
    try:
        sql("INSERT INTO deliveries VALUES (?,?)", (job, "Pending confirmation"))
    except sqlite3.IntegrityError:
        return
    try:
        result = comment(current, change, report)
    except (ValueError, KeyError, TypeError, httpx.HTTPError):
        result = "Unable to confirm comment. Check GitHub."
    sql("UPDATE deliveries SET comment=? WHERE job=?", (result, job))


def routes(app, sql):
    gh.routes(app, sql)

    @app.get("/healthz")
    def health():
        return {"ok": True, "github_login": gh.oauth()}

    @app.post("/api/github/register")
    def register():
        if not registration_ready():
            raise HTTPException(
                409, "Configure a public URL, owner ID and seal key before registration."
            )
        from fastapi.responses import JSONResponse

        url = gh.public_url()
        state = secrets.token_urlsafe(32)
        manifest = dict(
            name="ExecutionGuard-" + secrets.token_hex(4),
            url=url,
            hook_attributes={"url": url + "/hooks/github", "active": True},
            public=False,
            redirect_url=url + "/github/registered",
            callback_urls=[url + "/github/callback"],
            setup_url=url + "/github/installed",
            setup_on_update=True,
            default_permissions={"contents": "write", "pull_requests": "write"},
            default_events=["pull_request", "push"],
        )
        response = JSONResponse(
            {
                "action": "https://github.com/settings/apps/new?" + urlencode({"state": state}),
                "manifest": manifest,
            }
        )
        response.set_cookie(
            REG_COOKIE, state, max_age=600, httponly=True, samesite="lax", secure=True
        )
        return response

    @app.get("/github/registered")
    def registered(req: Request, state: str = "", code: str = ""):
        import re

        if (
            not registration_ready()
            or not state
            or not re.fullmatch("[A-Za-z0-9_-]{1,200}", code)
            or not secrets.compare_digest(state.encode(), req.cookies.get(REG_COOKIE, "").encode())
        ):
            raise HTTPException(403, "Restart registration as the workspace administrator.")
        try:
            reply = httpx.post(
                gh.API + "/app-manifests/" + code + "/conversions",
                headers={"Accept": "application/vnd.github+json"},
                timeout=16,
            )
            record = reply.raise_for_status().json()
            info = {k: record[k] for k in FIELDS}
            if (
                not all(info.values())
                or str(record["owner"]["id"]) != os.environ["EG_GITHUB_OWNER_ID"]
            ):
                raise ValueError
            save_registration(
                sql, dict(info, owner=str(record["owner"]["id"]), origin=gh.public_url())
            )
        except (httpx.HTTPError, KeyError, ValueError, TypeError, sqlite3.IntegrityError):
            raise HTTPException(
                409, "Registration could not be verified. Check the GitHub App owner and setup."
            ) from None
        response = RedirectResponse(gh.public_url() + "/#repositories", status_code=303)
        response.delete_cookie(REG_COOKIE, secure=True, httponly=True, samesite="lax")
        return response

    @app.get("/github/installed")
    def installed():
        # Never trust an installation ID from a browser redirect.
        return RedirectResponse("/#repositories", status_code=303)

    @app.get("/api/github")
    def dashboard():
        rows = sql("SELECT rule FROM github_monitors ORDER BY repo")
        jobs = sql(
            "SELECT id,status,github_event FROM jobs WHERE github_event IS NOT NULL ORDER BY created DESC LIMIT 500"
        )
        rules = []
        for row in rows:
            m = json.loads(row["rule"])
            recent = [
                dict(id=j["id"], status=j["status"], ref=e["source"]["ref"], branch=e.get("branch"))
                for j in jobs
                if (e := json.loads(j["github_event"]))["repo_id"] == m["repo_id"]
            ]
            rules.append(
                dict(
                    settings=m,
                    total=len(recent),
                    verified=sum(j["status"] == "verified" for j in recent),
                    recent=recent[:5],
                )
            )
        return {
            "rules": rules,
            "installed": gh.configured(),
            "registration": registration_ready(),
            "model": configured(),
            "python_only": python_only(),
            "runner": ready(),
            "slug": gh.slug(),
            "url": gh.public_url(),
            "backup": bool(sql("SELECT id FROM github_registration WHERE id=1")),
            "ephemeral": bool(os.getenv("RENDER")),
        }

    @app.post("/api/github/backup")
    def backup():
        row = sql("SELECT sealed FROM github_registration WHERE id=1")
        if not row:
            raise HTTPException(409, "Register a GitHub App first.")
        data = dict(
            app=json.loads(seal().decrypt(row[0]["sealed"].encode())),
            rules=[json.loads(m["rule"]) for m in sql("SELECT rule FROM github_monitors")],
        )
        return {"backup": seal().encrypt(json.dumps(data).encode()).decode()}

    @app.get("/api/github/available")
    def available():
        try:
            return {"repos": gh.available()}
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise HTTPException(
                422, "Could not list repositories. Check GitHub App installation and permissions."
            ) from None

    @app.post("/api/github/monitors")
    def save(rule: gh.Monitor):
        if rule.enabled and (not ready() or (python_only() and rule.language != "python")):
            raise HTTPException(422, "Choose Python or configure the Docker project runner.")
        if rule.enabled and rule.repair and not configured():
            raise HTTPException(
                422, "Add a server model and API key first. Browser keys cannot run unattended."
            )
        if rule.enabled:
            try:
                gh.token_for(rule)
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                raise HTTPException(
                    422, "Grant the GitHub App access to this repository and refresh the list."
                ) from None
        sql(
            "INSERT INTO github_monitors VALUES (?,?) ON CONFLICT(repo) DO UPDATE SET rule=excluded.rule",
            (rule.repo, rule.model_dump_json()),
        )
        return {"ok": True}

    @app.post("/api/github/disconnect")
    def remove(data: Remove):
        sql("DELETE FROM github_monitors WHERE repo=?", (data.repo,))
        return {"ok": True}
