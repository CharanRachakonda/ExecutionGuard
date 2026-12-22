"""Single-workspace GitHub App integration. All credentials stay server-side."""

import base64
import hashlib
import os
import re
import secrets
import time
from urllib.parse import quote, urlencode

import httpx
import jwt
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import Field, model_validator

from .domain import Record
from .projects import Language, Repository
from .reporting import validate_evidence
from .repository import load_project

API = "https://api.github.com"
COOKIE = "__Host-eg-signin"
SESSION = "__Host-eg-session"
NAME = r"^[A-Za-z0-9_-][A-Za-z0-9._-]*/[A-Za-z0-9_-][A-Za-z0-9._-]*$"


class Monitor(Record):
    repo: str = Field(pattern=NAME, max_length=140)
    repo_id: int = Field(gt=0)
    installation: int = Field(gt=0)
    language: Language = "python"
    directory: str = ""
    pulls: bool = True
    pushes: bool = False
    generate: bool = False
    repair: bool = False
    comments: bool = False
    apply: bool = False
    enabled: bool = True

    @model_validator(mode="after")
    def validate_options(self):
        self.source("1")
        if (self.generate or self.comments or self.apply) and not self.repair:
            raise ValueError("Enable AI reviews before test generation, comments or fixes.")
        if (self.comments or self.apply) and not self.pulls:
            raise ValueError("Comments and fixes require pull request reviews.")
        if not (self.pulls or self.pushes):
            raise ValueError("Select at least one event.")
        return self

    def source(self, ref):
        return Repository(
            provider="github",
            repo=self.repo,
            ref=ref,
            language=self.language,
            directory=self.directory,
        )


def slug():
    val = os.getenv("EG_GITHUB_APP_SLUG", "")
    return val if re.fullmatch(r"[a-zA-Z0-9-]+", val) else ""


def configured():
    return bool(
        slug()
        and os.getenv("EG_GITHUB_APP_ID", "").isdigit()
        and os.getenv("EG_GITHUB_APP_PRIVATE_KEY")
        and os.getenv("EG_GITHUB_WEBHOOK_SECRET")
        and os.getenv("EG_GITHUB_OWNER_ID", "").isdigit()
    )


def app_jwt():
    if not configured():
        raise ValueError("GitHub App setup incomplete.")
    now = int(time.time())
    try:
        return jwt.encode(
            {"iat": now - 60, "exp": now + 480, "iss": os.environ["EG_GITHUB_APP_ID"]},
            os.environ["EG_GITHUB_APP_PRIVATE_KEY"].replace("\\n", "\n"),
            algorithm="RS256",
        )
    except (jwt.PyJWTError, TypeError, ValueError):
        raise ValueError("Check the GitHub App signing key.") from None


def request(path, token, data=None):
    response = httpx.request(
        "POST" if data is not None else "GET",
        API + path,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json=data,
        timeout=16,
        follow_redirects=False,
    )
    response.raise_for_status()
    return response.json()


def owned(installation):
    return (
        str(installation["account"]["id"]) == os.environ["EG_GITHUB_OWNER_ID"]
        and not installation.get("suspended_at")
        and str(installation["app_id"]) == os.environ["EG_GITHUB_APP_ID"]
    )


def mint(installation, *, repo_id=None, write=None):
    perms = {"contents": "read", "pull_requests": "read"}
    if write:
        perms[write] = "write"
    body = {"permissions": perms}
    if repo_id:
        body["repository_ids"] = [repo_id]
    return request(f"/app/installations/{int(installation)}/access_tokens", app_jwt(), body)[
        "token"
    ]


def token_for(monitor, write=None):
    installation = request("/repos/" + monitor.repo + "/installation", app_jwt())
    if not owned(installation) or installation["id"] != monitor.installation:
        raise ValueError("Installation changed.")
    token = mint(monitor.installation, repo_id=monitor.repo_id, write=write)
    repo = request("/repos/" + monitor.repo, token)
    if repo["id"] != monitor.repo_id or repo["full_name"] != monitor.repo or repo.get("archived"):
        raise ValueError("Repository changed.")
    return token, repo


def available():
    repos = []
    for ins in request("/app/installations?per_page=100", app_jwt()):
        if not owned(ins):
            continue
        token = mint(ins["id"])
        for page in range(1, 11):
            rows = request(f"/installation/repositories?per_page=100&page={page}", token)[
                "repositories"
            ]
            repos.extend(
                dict(
                    repo=r["full_name"],
                    repo_id=r["id"],
                    installation=ins["id"],
                    private=r["private"],
                    language=r.get("language"),
                    default_branch=r.get("default_branch"),
                )
                for r in rows
                if not r.get("archived")
            )
            if len(rows) < 100:
                break
    return sorted(repos, key=lambda r: r["repo"].lower())


def snapshot(monitor, event):
    token, _ = token_for(monitor)
    source = Repository.model_validate(event["source"])
    if source != monitor.source(source.ref):
        raise ValueError("Review settings changed.")
    if event.get("branch"):
        tip = request(
            "/repos/" + monitor.repo + "/git/ref/heads/" + quote(event["branch"], safe="/"), token
        )
        if tip["object"]["sha"] != event["expected"]:
            raise ValueError("Branch moved.")
    else:
        check_pr(source, token, event["expected"])
    return load_project(source, token=token, before=event.get("before"))


def check_pr(source, token, head):
    pr = request(f"/repos/{source.repo}/pulls/{source.ref}", token)
    if (
        pr["state"] != "open"
        or pr.get("draft")
        or pr["head"]["sha"] != head
        or pr["head"]["repo"]["full_name"] != source.repo
        or pr["base"]["repo"]["full_name"] != source.repo
    ):
        raise ValueError("PR changed, closed, draft or fork.")
    return pr


def apply_fix(monitor, change, report):
    source = change.source
    if (
        not monitor.apply
        or not monitor.enabled
        or not monitor.pulls
        or not source
        or len(source.ref) == 40
        or source != monitor.source(source.ref)
    ):
        raise ValueError("Not an eligible pull request.")
    token, repo = token_for(monitor, "contents")
    current = load_project(source, token=token)
    validate_evidence(change, report, current)
    pr = check_pr(source, token, change.revisions[1])
    branch = pr["head"]["ref"]
    if branch in (repo["default_branch"], pr["base"]["ref"]):
        raise ValueError("Cannot modify the base or default branch.")
    additions = []
    for path, code in report["attempts"][-1]["edits"].items():
        if path not in change.head or not isinstance(code, str):
            raise ValueError("Invalid patch.")
        full = source.directory + "/" + path if source.directory else path
        if full.startswith(".github/"):
            raise ValueError("Cannot edit workflow files.")
        additions.append({"path": full, "contents": base64.b64encode(code.encode()).decode()})
    if not additions:
        raise ValueError("Empty patch.")
    # GitHub atomically rejects the mutation if the branch moved since verification.
    result = request(
        "/graphql",
        token,
        {
            "query": """mutation Apply($input:CreateCommitOnBranchInput!){
        createCommitOnBranch(input:$input){commit{oid}}}""",
            "variables": {
                "input": {
                    "branch": {"repositoryNameWithOwner": source.repo, "branchName": branch},
                    "expectedHeadOid": change.revisions[1],
                    "message": {"headline": "Apply verified ExecutionGuard repair"},
                    "fileChanges": {"additions": additions},
                }
            },
        },
    )
    if result.get("errors"):
        raise ValueError("GitHub rejected the commit.")
    sha = result["data"]["createCommitOnBranch"]["commit"]["oid"]
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Unconfirmed commit.")
    return sha


def public_url():
    origin = (os.getenv("EG_PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")
    return origin if re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?", origin) else ""


def oauth():
    return bool(
        configured()
        and public_url()
        and os.getenv("EG_GITHUB_CLIENT_ID")
        and os.getenv("EG_GITHUB_CLIENT_SECRET")
    )


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def principal(req, sql):
    session = req.cookies.get(SESSION)
    if not oauth() or not session:
        return None
    rows = sql(
        "SELECT owner FROM github_sessions WHERE id=? AND expires>?",
        (fingerprint(session), int(time.time())),
    )
    if rows and rows[0]["owner"] == os.environ["EG_GITHUB_OWNER_ID"]:
        return "github-" + rows[0]["owner"], "admin"


def routes(app, sql):
    @app.get("/github/login")
    def login():
        if not oauth():
            raise HTTPException(404, "GitHub sign-in is not configured.")
        state = secrets.token_urlsafe(36)
        verifier = secrets.token_urlsafe(48)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        query = urlencode(
            dict(
                client_id=os.environ["EG_GITHUB_CLIENT_ID"],
                state=state,
                redirect_uri=public_url() + "/github/callback",
                code_challenge_method="S256",
                code_challenge=challenge,
            )
        )
        response = RedirectResponse("https://github.com/login/oauth/authorize?" + query)
        response.set_cookie(
            COOKIE, state + "." + verifier, secure=True, httponly=True, samesite="lax", max_age=600
        )
        return response

    @app.get("/github/callback")
    def callback(req: Request, state: str = "", code: str = ""):
        expected, _, verifier = req.cookies.get(COOKIE, "").partition(".")
        if (
            not oauth()
            or not code
            or not verifier
            or not secrets.compare_digest(expected.encode(), state.encode())
        ):
            raise HTTPException(403, "Sign-in expired. Restart from ExecutionGuard.")
        params = dict(
            client_id=os.environ["EG_GITHUB_CLIENT_ID"],
            client_secret=os.environ["EG_GITHUB_CLIENT_SECRET"],
            code=code,
            code_verifier=verifier,
            redirect_uri=public_url() + "/github/callback",
        )
        try:
            auth = httpx.post(
                "https://github.com/login/oauth/access_token",
                data=params,
                headers={"Accept": "application/json"},
                timeout=15,
            )
            user = request("/user", auth.raise_for_status().json()["access_token"])
            if str(user["id"]) != os.environ["EG_GITHUB_OWNER_ID"]:
                raise ValueError
        except (ValueError, KeyError, TypeError, httpx.HTTPError):
            raise HTTPException(
                403, "GitHub sign-in failed or this account is not the workspace owner."
            ) from None
        session = secrets.token_urlsafe(36)
        now = int(time.time())
        sql("DELETE FROM github_sessions WHERE expires <= ?", (now,))
        sql(
            "INSERT INTO github_sessions(id,owner,expires) VALUES (?,?,?)",
            (fingerprint(session), str(user["id"]), now + 28800),
        )
        response = RedirectResponse(public_url() + "/#repositories", status_code=303)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax")
        response.set_cookie(
            SESSION, session, secure=True, httponly=True, samesite="lax", max_age=28800
        )
        return response

    @app.post("/api/github/logout")
    def logout(req: Request):
        sql("DELETE FROM github_sessions WHERE id=?", (fingerprint(req.cookies.get(SESSION, "")),))
        from fastapi.responses import JSONResponse

        response = JSONResponse({"ok": True})
        response.delete_cookie(SESSION, secure=True, httponly=True, samesite="lax")
        return response
