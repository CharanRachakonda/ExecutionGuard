import hashlib
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Check(Record):
    args: list[JsonValue] = Field(max_length=10)
    expected: JsonValue
    kind: Literal["preserve", "intent"] = "preserve"


class Change(Record):
    title: str = Field(min_length=1, max_length=200)
    target: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
    base: str = Field(min_length=1, max_length=8000)
    head: str = Field(min_length=1, max_length=8000)
    checks: list[Check] = Field(default_factory=list, max_length=24)
    patch: str = Field(default="", max_length=8000)
    mode: Literal["local", "model"] = "model"
    rounds: int = Field(default=2, ge=2, le=4)
    repair_limit: int = Field(default=3, ge=1, le=5)
    infer: bool = False
    source: dict[str, str] | None = None
    origin: str = Field(default="Editor", max_length=460)

    @model_validator(mode="after")
    def contract(self):
        if self.mode == "local" and len(self.checks) < 2:
            raise ValueError("The baseline needs at least two examples.")
        if (self.mode == "local" or not self.infer) and not any(
            c.kind == "preserve" for c in self.checks
        ):
            raise ValueError("Add a preserved behavior to test for regressions.")
        if len({digest(c.args) for c in self.checks}) != len(self.checks):
            raise ValueError("Each test needs a distinct input.")
        if len(self.model_dump_json()) > 36000:
            raise ValueError("Review exceeds size limit.")
        return self


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def execute_here(code, target, inputs):
    start = perf_counter()
    payload = json.dumps(dict(code=code, target=target, inputs=inputs))
    try:
        p = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-S",
                str(Path(__file__).with_name("worker.py").resolve()),
            ],
            input=payload,
            text=True,
            capture_output=True,
            timeout=4,
            env={},
            cwd="/",
        )
        result = (
            json.loads(p.stdout)
            if p.returncode == 0
            else {
                "error": "Runner unavailable or resource limit reached. Check Linux and libseccomp."
            }
        )
    except subprocess.TimeoutExpired:
        result = {"error": "Sandbox timeout"}
    return dict(result, revision=digest(code), ms=round(1000 * (perf_counter() - start)))


def matches(row, expected):
    return "value" in row and digest(row["value"]) == digest(expected)


def execute(code, target, inputs):
    import os

    import httpx

    if not (url := os.getenv("EG_RUNNER_URL")):
        return execute_here(code, target, inputs)
    try:
        response = httpx.post(
            url,
            json=dict(code=code, target=target, inputs=inputs),
            headers={"Authorization": "Bearer " + os.environ["EG_RUNNER_KEY"]},
            timeout=10,
            trust_env=False,
        )
        response.raise_for_status()
        data = response.json()
        if (
            data["revision"] == digest(code)
            and isinstance(data["ms"], int)
            and ("error" in data or len(data["rows"]) == len(inputs))
        ):
            return data
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        pass
    return {
        "error": "Isolated runner unavailable or invalid evidence.",
        "ms": 0,
        "revision": digest(code),
    }
