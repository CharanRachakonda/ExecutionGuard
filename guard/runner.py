"""Internal Docker execution service. It has no model or repository credentials."""

import os
import secrets
from threading import BoundedSemaphore

from fastapi import FastAPI, Header, HTTPException
from pydantic import Field, JsonValue

from .domain import Record, digest, execute_here
from .projects import ProjectRun, docker_run

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
PROJECT_SLOTS = BoundedSemaphore(2)


class Run(Record):
    code: str = Field(max_length=8000)
    target: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
    inputs: list[list[JsonValue]] = Field(max_length=36)


@app.post("/execute")
def run(data: Run, authorization: str = Header("")):
    key = os.getenv("EG_RUNNER_KEY")
    if not key or not secrets.compare_digest(authorization.encode(), ("Bearer " + key).encode()):
        raise HTTPException(401)
    return execute_here(data.code, data.target, data.inputs)


@app.post("/project")
def run_project(data: ProjectRun, authorization: str = Header("")):
    key = os.getenv("EG_RUNNER_KEY")
    if not key or not secrets.compare_digest(authorization.encode(), ("Bearer " + key).encode()):
        raise HTTPException(401)
    with PROJECT_SLOTS:
        return dict(docker_run(data), key=digest(data.model_dump()))
