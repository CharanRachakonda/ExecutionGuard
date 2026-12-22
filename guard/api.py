import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime
from pathlib import Path
from threading import BoundedSemaphore
from time import perf_counter
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import github_app as gh
from . import monitors
from .access import principal
from .domain import Change, digest
from .hooks import event
from .jobs import parse, run
from .model import Agent, ModelFailure, configured, identity, schema
from .projects import Project, Repository, python_only, ready
from .providers import bind, browser_connection, groq_models, options
from .reporting import allowed, publish
from .repository import FileSource, Source, discover, load, load_project

ROOT = Path(__file__).resolve().parent.parent
DB = os.getenv("EG_DB", "reviews.sqlite")
POOL = ThreadPoolExecutor(max_workers=2)
SLOTS = BoundedSemaphore(10)


def sql(query, args=()):
    with closing(sqlite3.connect(DB, timeout=15)) as db:
        db.row_factory = sqlite3.Row
        records = [dict(r) for r in db.execute(query, args)]
        db.commit()
        return records


@asynccontextmanager
async def startup(app):
    sql(
        "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY,title TEXT,created TEXT,status TEXT,stage TEXT,report TEXT,submission TEXT)"
    )
    sql("CREATE TABLE IF NOT EXISTS events (n INTEGER PRIMARY KEY, job TEXT, body TEXT)")
    sql("CREATE INDEX IF NOT EXISTS events_by_job ON events(job,n)")
    sql("CREATE TABLE IF NOT EXISTS deliveries (job TEXT PRIMARY KEY, comment TEXT)")
    monitors.setup(sql)
    columns = {row["name"] for row in sql("PRAGMA table_info(jobs)")}
    for column, definition in (
        ("owner", "TEXT DEFAULT 'admin'"),
        ("durable", "INTEGER DEFAULT 0"),
        ("dedup", "TEXT"),
        ("github_event", "TEXT"),
    ):
        if column not in columns:
            sql("ALTER TABLE jobs ADD COLUMN " + column + " " + definition)
    sql("CREATE UNIQUE INDEX IF NOT EXISTS deliveries_once ON jobs(dedup)")
    sql(
        "UPDATE jobs SET status='error', stage='Session expired. Reconnect and submit again.' WHERE stage='Queued' AND durable=0 AND status='running'"
    )
    sql(
        "UPDATE jobs SET status='error',stage='Interrupted. Run again.' WHERE status='running' AND stage!='Queued'"
    )
    for row in sql(
        "SELECT id,submission FROM jobs WHERE status='running' AND stage='Queued' AND durable=1"
    ):
        if SLOTS.acquire(blocking=False):
            POOL.submit(work, row["id"], json.loads(row["submission"]), None)
    yield


app = FastAPI(lifespan=startup, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(req: Request, call_next):
    if req.url.path.startswith("/api/"):
        identity_pair = gh.principal(req, sql) or principal(req)
        if not identity_pair:
            return JSONResponse({"detail": "Enter the workspace access token."}, 401)
        req.state.user, req.state.role = identity_pair
        if req.state.role != "admin" and (
            req.url.path.startswith("/api/github") or req.url.path.endswith("/apply")
        ):
            return JSONResponse({"detail": "Administrator access required."}, 403)
        if req.method != "GET" and (
            req.state.role == "auditor"
            or (req.state.role != "admin" and req.url.path.endswith("/publish"))
        ):
            return JSONResponse({"detail": "This action requires a different workspace role."}, 403)
        if req.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Cross-site API request refused."}, 403)
        if req.method == "POST":
            length = req.headers.get("content-length", "")
            if not length.isdigit() or int(length) > (
                200000 if req.url.path == "/api/projects" else 95000
            ):
                return JSONResponse({"detail": "Request too large for this endpoint."}, 413)
            if req.headers.get("content-type", "").split(";")[0] != "application/json":
                return JSONResponse({"detail": "JSON required."}, 415)
    response = await call_next(req)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'"
    )
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/config")
def config(request: Request):
    return dict(
        account=dict(name=request.state.user, role=request.state.role),
        projects=ready(),
        python_only=python_only(),
        project_example=json.loads((ROOT / "projects/directory.json").read_text()),
        model=configured(),
        providers=options(),
        roles={role: identity(role) for role in ("red", "blue", "tests", "repair")},
        demo=(ROOT / "research/live.json").is_file(),
        examples=[json.loads(p.read_text()) for p in sorted((ROOT / "examples").glob("*.json"))],
    )


@app.post("/api/functions")
def functions(source: FileSource):
    try:
        return discover(source)
    except (httpx.HTTPError, ValueError, KeyError, IndexError, SyntaxError, TypeError) as e:
        raise HTTPException(422, "Cannot read both versions of this Python file.") from e


@app.post("/api/import")
def fetch(source: Source):
    try:
        return load(source)
    except (
        httpx.HTTPError,
        ValueError,
        KeyError,
        IndexError,
        SyntaxError,
        TypeError,
    ) as e:
        raise HTTPException(
            422,
            "Check repository access, revision, path and function on both versions.",
        ) from e


def credentials(request):
    try:
        return browser_connection(request.headers)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/provider/models")
def provider_models(request: Request):
    try:
        return {"models": groq_models(credentials(request))}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/provider/check")
def check_provider(request: Request):
    connection = credentials(request)
    if not connection:
        raise HTTPException(422, "Select a provider and enter a key.")
    with bind(connection):
        try:
            agent = Agent("connection", "This is a connection test.", [], lambda *args: None)
            agent.ask('Return {"status":"ready"}.', {}, schema(status=["ready"]))
        except ModelFailure as exc:
            # The submitted provider configuration failed validation. Some preview
            # gateways replace HTTP 502 bodies with an HTML error page.
            raise HTTPException(422, str(exc)) from exc
    return {"ok": True}


def work(job, payload, connection):
    start = perf_counter()
    app_event = payload if payload.get("kind") == "hook" and payload.get("installation") else None

    def progress(stage):
        sql("UPDATE jobs SET stage=? WHERE id=?", (stage + " complete", job))

    def receive(event):
        sql("INSERT INTO events (job,body) VALUES (?,?)", (job, json.dumps(event)))
        sql("UPDATE jobs SET stage=? WHERE id=?", (event["role"] + " · " + event["kind"], job))

    try:
        sql("UPDATE jobs SET stage='Analyzing' WHERE id=?", (job,))
        if payload.get("kind") == "hook":
            progress("Webhook authentication")
            if app_event:
                monitor = monitors.active(sql, app_event)
                if (
                    not monitor
                    or monitor.repair != (payload["mode"] == "model")
                    or monitor.generate != payload["generate"]
                ):
                    raise ModelFailure("Monitoring settings changed. Request another review.")
                try:
                    loaded = gh.snapshot(monitor, app_event)
                except (ValueError, KeyError, TypeError, httpx.HTTPError):
                    raise ModelFailure(
                        "Cannot verify this revision. Check the branch, GitHub App permissions and selected folder."
                    ) from None
                if not loaded["tests"] and not payload["generate"]:
                    raise ModelFailure(
                        "No preservation tests found. Include tests in the folder or enable AI test generation."
                    )
            else:
                loaded = load_project(Repository.model_validate(payload["source"]))
            if loaded["revisions"][-1] != payload["expected"]:
                raise ModelFailure("Head revision changed. Await the newer event.")
            payload = {**loaded, **{k: payload[k] for k in ("mode", "generate", "policies")}}
            sql(
                "UPDATE jobs SET title=?, submission=? WHERE id=?",
                (payload["title"], json.dumps(payload), job),
            )
        change = parse(payload)
        retrieval_ms = round(1000 * (perf_counter() - start))
        with bind(connection):
            report = run(change, progress, receive)
        report["phases_ms"]["Intake"] = retrieval_ms
        report["total_ms"] = round(1000 * (perf_counter() - start))
        if app_event:
            monitors.auto_comment(sql, job, app_event, change, report)
        sql(
            "UPDATE jobs SET status=?,stage='Complete',report=? WHERE id=?",
            (report["status"], json.dumps(report), job),
        )
    except ModelFailure as e:
        sql("UPDATE jobs SET status='error',stage=? WHERE id=?", (str(e), job))
    except Exception:
        sql(
            "UPDATE jobs SET status='error',stage='Review failed. Check model settings and input format.' WHERE id=?",
            (job,),
        )
    finally:
        SLOTS.release()


@app.post("/api/reviews", status_code=202)
def submit(change: Change, request: Request):
    if change.mode != "model":
        raise HTTPException(422, "The rules baseline is available only from the research command.")
    if change.source:
        try:
            Source.model_validate(change.source)
        except ValueError as e:
            raise HTTPException(422, "Invalid repository reference.") from e
    connection = credentials(request)
    if not connection and not configured():
        raise HTTPException(422, "Connect an AI provider to start a live review.")
    return enqueue(change.model_dump(), connection, request.state.user)


def enqueue(payload, connection, owner, dedup=None):
    if dedup and (record := sql("SELECT id FROM jobs WHERE dedup=?", (dedup,))):
        return {"id": record[0]["id"], "duplicate": True}
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Queue full. Try again shortly.")
    job = uuid4().hex
    try:
        sql(
            "INSERT INTO jobs(id,title,created,status,stage,submission,owner,durable,dedup,github_event) VALUES (?,?,?,'running','Queued',?,?,?,?,?)",
            (
                job,
                payload.get("title", "Repository change"),
                datetime.now(UTC).isoformat(),
                json.dumps(payload),
                owner,
                int(connection is None),
                dedup,
                json.dumps(payload) if owner == "webhook" and payload.get("installation") else None,
            ),
        )
        POOL.submit(work, job, payload, connection)
    except sqlite3.IntegrityError:
        SLOTS.release()
        if dedup and (row := sql("SELECT id FROM jobs WHERE dedup=?", (dedup,))):
            return {"id": row[0]["id"], "duplicate": True}
        raise
    except Exception:
        SLOTS.release()
        raise
    return {"id": job}


@app.post("/api/project-import")
def project_import(source: Repository):
    try:
        return load_project(source)
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise HTTPException(
            422, "Check repository access, revision, language and folder size."
        ) from exc


@app.post("/api/projects", status_code=202)
def submit_project(project: Project, request: Request):
    if not ready():
        raise HTTPException(422, "Configure an isolated project runner first.")
    if python_only() and project.language != "python":
        raise HTTPException(
            422, "This host runs Python projects. Configure Docker for other languages."
        )
    connection = credentials(request) if project.mode == "model" else None
    if project.mode == "model" and not connection and not configured():
        raise HTTPException(422, "Connect an AI provider first.")
    return enqueue(project.model_dump(), connection, request.state.user)


@app.post("/hooks/{provider}", status_code=202)
async def hook(provider: str, request: Request):
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > 2000000:
            raise HTTPException(413)
        chunks.extend(chunk)
    handler = (
        (lambda data, headers: monitors.app_event(data, headers, sql)) if gh.configured() else None
    )
    data = event(provider, request.headers, bytes(chunks), handler)
    if not data:
        return {"ignored": True}
    if not ready() or (data["mode"] == "model" and not configured()):
        raise HTTPException(503, "Configure project runner and server model.")
    return enqueue(
        data,
        None,
        "webhook",
        digest(
            [
                data["source"],
                data["expected"],
                data.get("branch"),
                data.get("before"),
                data.get("installation"),
            ]
        ),
    )


@app.get("/api/reviews")
def history(request: Request):
    reviewer = request.state.role == "reviewer"
    return sql(
        "SELECT id,title,created,status,stage,owner FROM jobs "
        + ("WHERE owner=? " if reviewer else "")
        + "ORDER BY created DESC LIMIT 100",
        (request.state.user,) if reviewer else (),
    )


@app.get("/api/reviews/{job}")
def get(job: str, request: Request):
    records = sql("SELECT * FROM jobs WHERE id=?", (job,))
    if not records:
        raise HTTPException(404, "Review not found.")
    record = records[0]
    if request.state.role == "reviewer" and record["owner"] != request.state.user:
        raise HTTPException(404, "Review not found.")
    for field in ("report", "submission"):
        if record[field]:
            record[field] = json.loads(record[field])
    record["events"] = [
        json.loads(r["body"]) for r in sql("SELECT body FROM events WHERE job=? ORDER BY n", (job,))
    ]
    delivery = sql("SELECT comment FROM deliveries WHERE job=?", (job,))
    record["delivery"] = delivery[0]["comment"] if delivery else None
    source = record["submission"].get("source")
    origin = record.pop("github_event", None)
    origin = json.loads(origin) if origin else None
    rule = monitors.active(sql, origin)
    app_pr = bool(
        rule
        and rule.repair
        and not origin.get("branch")
        and request.state.role == "admin"
        and record["status"] == "verified"
    )
    record["app_pr"] = app_pr
    applied = sql("SELECT result FROM github_applied WHERE job=?", (job,))
    record["applied"] = applied[0]["result"] if applied else None
    record["can_apply"] = bool(app_pr and rule.apply and not applied)
    record["publishable"] = app_pr or bool(
        not origin
        and request.state.role == "admin"
        and source
        and record["status"] == "verified"
        and record["submission"].get("mode", "model") == "model"
        and allowed(
            (
                Repository if record["submission"].get("kind") == "project" else Source
            ).model_validate(source)
        )
    )
    return record


@app.get("/api/reviews/{job}/feedback")
def feedback(job: str, request: Request):
    record = get(job, request)
    return {
        "status": record["status"],
        "findings": (record["report"] or {}).get("findings", []),
    }


@app.post("/api/reviews/{job}/publish")
def send(job: str, request: Request):
    record = get(job, request)
    if not record["publishable"]:
        raise HTTPException(409, "This review is not eligible for repository publication.")
    try:
        sql("INSERT INTO deliveries VALUES (?,?)", (job, "Pending confirmation"))
    except sqlite3.IntegrityError as e:
        raise HTTPException(409, "Publication already requested.") from e
    try:
        change = parse(record["submission"])
        if record["app_pr"]:
            rule = monitors.lookup(sql, change.source.repo)
            if not rule or not rule.enabled:
                raise ValueError
            comment = monitors.comment(rule, change, record["report"])
        else:
            comment = publish(change, record["report"])
    except (ValueError, httpx.HTTPError, KeyError) as e:
        # Do not automatically retry an ambiguous provider response.
        sql(
            "UPDATE deliveries SET comment=? WHERE job=?", ("Check repository before retrying", job)
        )
        raise HTTPException(
            409, "Unable to confirm delivery. Check current revisions and repository permissions."
        ) from e
    sql("UPDATE deliveries SET comment=? WHERE job=?", (comment, job))
    return {"comment": comment}


@app.post("/api/reviews/{job}/apply")
def apply(job: str, request: Request, approval: dict):
    record = get(job, request)
    if (
        not record["can_apply"]
        or approval.get("confirm") is not True
        or approval.get("head") != record["submission"]["revisions"][1]
    ):
        raise HTTPException(409, "Confirm the current verified PR revision before applying a fix.")
    change = parse(record["submission"])
    rule = monitors.lookup(sql, change.source.repo)
    if not rule:
        raise HTTPException(409, "Repository disconnected.")
    try:
        sql("INSERT INTO github_applied VALUES (?,?)", (job, "Pending confirmation"))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "A commit was already requested.") from None
    try:
        sha = gh.apply_fix(rule, change, record["report"])
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        sql(
            "UPDATE github_applied SET result=? WHERE job=?",
            ("Check the branch before retrying", job),
        )
        raise HTTPException(
            409,
            "Could not confirm a commit. Check permissions, PR state and current head on GitHub.",
        ) from None
    sql("UPDATE github_applied SET result=? WHERE job=?", (sha, job))
    return {"sha": sha}


monitors.routes(app, sql)


@app.get("/api/demo")
def demo():
    path = ROOT / "research/live.json"
    if not path.exists():
        raise HTTPException(404, "No recorded run.")
    return json.loads(path.read_text())


@app.get("/api/benchmark")
def benchmark():
    data = json.loads((ROOT / "research/results.json").read_text())
    data["external"] = json.loads((ROOT / "research/external-summary.json").read_text())
    data["comparison"] = json.loads((ROOT / "research/comparison.json").read_text())
    return data


app.mount("/", StaticFiles(directory=ROOT / "web/dist", html=True, check_dir=False))
