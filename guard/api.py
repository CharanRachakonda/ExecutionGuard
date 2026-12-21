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

from .agents import configured
from .domain import Change
from .repository import Source, load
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
        examples=[json.loads(p.read_text()) for p in sorted((ROOT / "examples").glob("*.json"))],
    )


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


def work(job, change):
    def progress(stage):
        sql("UPDATE jobs SET stage=? WHERE id=?", (stage + " complete", job))

    try:
        report = review(change, progress)
        sql(
            "UPDATE jobs SET status=?,stage='Complete',report=? WHERE id=?",
            (report["status"], json.dumps(report), job),
        )
    except Exception:
        sql(
            "UPDATE jobs SET status='error',stage='Review failed. Check model settings and input format.' WHERE id=?",
            (job,),
        )
    finally:
        SLOTS.release()


@app.post("/api/reviews", status_code=202)
def submit(change: Change):
    if change.mode == "model" and not configured():
        raise HTTPException(422, "No model configured.")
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
        POOL.submit(work, job, change)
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
    return record


@app.get("/api/reviews/{job}/feedback")
def feedback(job: str):
    record = get(job)
    return {
        "status": record["status"],
        "findings": (record["report"] or {}).get("findings", []),
    }


@app.get("/api/benchmark")
def benchmark():
    return json.loads((ROOT / "research/results.json").read_text())


app.mount("/", StaticFiles(directory=ROOT / "web/dist", html=True, check_dir=False))
