import json
import os
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime
from pathlib import Path
from threading import BoundedSemaphore
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .domain import Change
from .model import Agent, ModelFailure, configured, identity, schema
from .providers import bind, browser_connection, options
from .reporting import allowed, publish
from .repository import FileSource, Source, discover, load
from .review import review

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
    sql("UPDATE jobs SET status='error',stage='Interrupted. Run again.' WHERE status='running'")
    yield


app = FastAPI(lifespan=startup, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(req: Request, call_next):
    if req.url.path.startswith("/api/"):
        key = os.getenv("EG_TOKEN")
        if key:
            if not secrets.compare_digest(
                req.headers.get("authorization", "").encode(),
                ("Bearer " + key).encode(),
            ):
                return JSONResponse({"detail": "Enter the workspace access token."}, 401)
        elif req.client.host not in {
            "127.0.0.1",
            "::1",
            "testclient",
        } or req.url.hostname not in {"localhost", "127.0.0.1", "::1", "testserver"}:
            return JSONResponse({"detail": "Set EG_TOKEN for remote access."}, 403)
        if req.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Cross-site API request refused."}, 403)
        if req.method == "POST":
            length = req.headers.get("content-length", "")
            if not length.isdigit() or int(length) > 95000:
                return JSONResponse({"detail": "Provide a request under 95 kB."}, 413)
            if req.headers.get("content-type", "").split(";")[0] != "application/json":
                return JSONResponse({"detail": "JSON required."}, 415)
    response = await call_next(req)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'"
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/config")
def config():
    return dict(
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


def work(job, change, connection):
    def progress(stage):
        sql("UPDATE jobs SET stage=? WHERE id=?", (stage + " complete", job))

    def receive(event):
        sql("INSERT INTO events (job,body) VALUES (?,?)", (job, json.dumps(event)))
        sql("UPDATE jobs SET stage=? WHERE id=?", (event["role"] + " · " + event["kind"], job))

    try:
        with bind(connection):
            report = review(change, progress, receive)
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
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Queue full. Try again shortly.")
    job = uuid4().hex
    try:
        sql(
            "INSERT INTO jobs VALUES (?,?,?,'running','Analyzing',NULL,?)",
            (
                job,
                change.title,
                datetime.now(UTC).isoformat(),
                change.model_dump_json(),
            ),
        )
        POOL.submit(work, job, change, connection)
    except Exception:
        SLOTS.release()
        raise
    return {"id": job}


@app.get("/api/reviews")
def history():
    return sql("SELECT id,title,created,status,stage FROM jobs ORDER BY created DESC LIMIT 100")


@app.get("/api/reviews/{job}")
def get(job: str):
    records = sql("SELECT * FROM jobs WHERE id=?", (job,))
    if not records:
        raise HTTPException(404, "Review not found.")
    record = records[0]
    for field in ("report", "submission"):
        if record[field]:
            record[field] = json.loads(record[field])
    record["events"] = [
        json.loads(r["body"]) for r in sql("SELECT body FROM events WHERE job=? ORDER BY n", (job,))
    ]
    delivery = sql("SELECT comment FROM deliveries WHERE job=?", (job,))
    record["delivery"] = delivery[0]["comment"] if delivery else None
    source = record["submission"].get("source")
    record["publishable"] = bool(
        source and record["status"] == "verified" and allowed(Source.model_validate(source))
    )
    return record


@app.get("/api/reviews/{job}/feedback")
def feedback(job: str):
    record = get(job)
    return {
        "status": record["status"],
        "findings": (record["report"] or {}).get("findings", []),
    }


@app.post("/api/reviews/{job}/publish")
def send(job: str):
    record = get(job)
    if not record["publishable"]:
        raise HTTPException(409, "This review is not eligible for repository publication.")
    try:
        sql("INSERT INTO deliveries VALUES (?,?)", (job, "Pending confirmation"))
    except sqlite3.IntegrityError as e:
        raise HTTPException(409, "Publication already requested.") from e
    try:
        comment = publish(Change.model_validate(record["submission"]), record["report"])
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


@app.get("/api/demo")
def demo():
    path = ROOT / "research/live.json"
    if not path.exists():
        raise HTTPException(404, "No recorded run.")
    return json.loads(path.read_text())


@app.get("/api/benchmark")
def benchmark():
    data = json.loads((ROOT / "research/results.json").read_text())
    data["comparison"] = json.loads((ROOT / "research/comparison.json").read_text())
    return data


app.mount("/", StaticFiles(directory=ROOT / "web/dist", html=True, check_dir=False))
