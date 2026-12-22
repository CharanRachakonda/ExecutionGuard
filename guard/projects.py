"""Bounded multi-file review contracts and disposable, offline execution."""

import ast
import difflib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import Field, model_validator

from .domain import Record, digest

EXTENSIONS = {
    "python": (".py",),
    "javascript": (".js", ".mjs", ".cjs"),
    "typescript": (".ts", ".mts", ".cts"),
    "java": (".java",),
    "cpp": (".cpp", ".cc", ".hpp", ".h"),
    "c": (".c", ".h"),
}
Language = Literal["python", "javascript", "typescript", "java", "cpp", "c"]
TEST_NAMES = {
    "python": "test_generated.py",
    "javascript": "generated.test.mjs",
    "typescript": "generated.test.mts",
    "java": "GeneratedTest.java",
    "cpp": "generated_test.cpp",
    "c": "generated_test.c",
}


def safe_path(path):
    return len(path) <= 180 and all(
        re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part)
        and part not in {"node_modules", "__pycache__"}
        for part in path.split("/")
    )


class Repository(Record):
    provider: Literal["github", "gitlab"]
    repo: str = Field(
        pattern=r"^[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)+$", max_length=140
    )
    ref: str = Field(pattern=r"^([1-9][0-9]{0,8}|[a-f0-9]{40})$")
    language: Language
    directory: str = Field(default="", max_length=150)

    @model_validator(mode="after")
    def valid(self):
        if (
            self.provider == "github"
            and self.repo.count("/") != 1
            or self.directory
            and not safe_path(self.directory)
        ):
            raise ValueError("Check the repository or source folder.")
        return self


def validate_files(files, language):
    if len(files) > 48 or sum(len(code.encode()) for code in files.values()) > 65000:
        raise ValueError("Choose a smaller source folder (48 files and 65 kB per revision).")
    for path, code in files.items():
        if (
            not safe_path(path)
            or not path.endswith(EXTENSIONS[language])
            or "\x00" in code
            or len(code) > 16000
        ):
            raise ValueError("Use relative source paths and files up to 16,000 characters.")
        if any(p.startswith(path + "/") for p in files):
            raise ValueError("A file and directory have the same name.")


class Project(Record):
    kind: Literal["project"] = "project"
    language: Language
    title: str = Field(min_length=1, max_length=300)
    base: dict[str, str] = Field(min_length=1)
    head: dict[str, str] = Field(min_length=1)
    tests: dict[str, str] = Field(default_factory=dict, max_length=12)
    intent: dict[str, str] = Field(default_factory=dict, max_length=6)
    policies: list[str] = Field(default_factory=list, max_length=12)
    patch: dict[str, str] = Field(default_factory=dict)
    source: Repository | None = None
    revisions: list[str] = Field(default_factory=list, max_length=2)
    rounds: int = Field(default=2, ge=2, le=4)
    repair_limit: int = Field(default=2, ge=1, le=5)
    generate: bool = False
    mode: Literal["model", "verify"] = "model"

    @model_validator(mode="after")
    def valid(self):
        if self.source and (
            self.source.language != self.language
            or len(self.revisions) != 2
            or not all(re.fullmatch("[0-9a-f]{40}", x) for x in self.revisions)
        ):
            raise ValueError("A repository review needs both pinned revisions.")
        if not self.tests and not (self.generate and self.mode == "model"):
            raise ValueError("Include a preservation test or request test generation.")
        if set(self.tests) & set(self.intent) or set(self.policies) - self.tests.keys():
            raise ValueError(
                "Use distinct tests and mark only existing preservation tests as policies."
            )
        suite = self.tests | self.intent
        if (
            set(suite) & (self.base.keys() | self.head.keys())
            or self.patch.keys() - self.head.keys()
        ):
            raise ValueError("Patches can only replace source files. Tests are frozen.")
        if any(not s.strip() or path.endswith((".hpp", ".h")) for path, s in suite.items()):
            raise ValueError("Each check needs a runnable test file.")
        for files in [self.base, self.head, self.head | self.patch]:
            validate_files(files | suite, self.language)
        if len(self.model_dump_json().encode()) > 180000:
            raise ValueError("Project exceeds 180 kB.")
        return self


class ProjectRun(Record):
    language: Language
    files: dict[str, str]
    test: str

    @model_validator(mode="after")
    def valid(self):
        validate_files(self.files, self.language)
        if self.test not in self.files:
            raise ValueError("Missing test module.")
        return self


def ready():
    return (
        bool(os.getenv("EG_PROJECT_RUNNER_URL") and os.getenv("EG_RUNNER_KEY"))
        or os.getenv("EG_PROJECT_DOCKER") == "1"
        or os.getenv("EG_HOSTED_PYTHON") == "1"
    )


def python_only():
    return (
        os.getenv("EG_HOSTED_PYTHON") == "1"
        and os.getenv("EG_PROJECT_DOCKER") != "1"
        and not os.getenv("EG_PROJECT_RUNNER_URL")
    )


def hosted_run(data):
    if data.language != "python":
        return {"status": "error", "detail": "Configure a Docker runner for this language."}
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-S",
                str(Path(__file__).with_name("lite_worker.py").resolve()),
            ],
            input=data.model_dump_json(),
            capture_output=True,
            text=True,
            timeout=5,
            env={},
            cwd="/",
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return {"status": "error", "detail": "Hosted Python stopped or isolation is unavailable."}


def docker_run(data):
    if os.getenv("EG_PROJECT_DOCKER") != "1":
        return {"status": "error", "detail": "Enable the project runner first."}
    name = "eg-" + uuid4().hex
    cmd = [
        "docker",
        "run",
        "--name",
        name,
        "--rm",
        "-i",
        "--pull=never",
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--read-only",
        "--memory=512m",
        "--pids-limit=80",
        "--ulimit",
        "cpu=20:22",
        "--ulimit",
        "fsize=16777216:16777216",
        "--tmpfs",
        "/work:rw,exec,nosuid,nodev,size=64m,mode=1777",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777",
        "--user=10001:10001",
        "--workdir=/work",
        "--log-driver=none",
        os.getenv("EG_PROJECT_IMAGE", "executionguard-projects:1"),
        "python",
        "-I",
        "-B",
        "-c",
        Path(__file__).with_name("project_worker.py").read_text(),
    ]
    try:
        p = subprocess.run(
            cmd, input=data.model_dump_json(), capture_output=True, text=True, timeout=40
        )
        if p.returncode == 0:
            return json.loads(p.stdout)
    except subprocess.TimeoutExpired:
        try:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            pass
    except (ValueError, OSError):
        pass
    return {
        "status": "error",
        "detail": "Project container unavailable or timed out. Check Docker and the runner image.",
    }


def run_test(language, files, path, code):
    start = perf_counter()
    data = ProjectRun(language=language, files=files | {path: code}, test=path)
    key = digest(data.model_dump())
    result = {"status": "error", "detail": "Runner unavailable or invalid evidence."}
    try:
        if url := os.getenv("EG_PROJECT_RUNNER_URL"):
            raw = (
                httpx.post(
                    url,
                    json=data.model_dump(),
                    headers={"Authorization": "Bearer " + os.environ["EG_RUNNER_KEY"]},
                    timeout=50,
                    trust_env=False,
                )
                .raise_for_status()
                .json()
            )
            if raw["key"] != key:
                raise ValueError
        else:
            raw = hosted_run(data) if python_only() else docker_run(data)
        if raw["status"] in ("pass", "failed", "build_failed", "error") and isinstance(
            raw["detail"], str
        ):
            result = dict(status=raw["status"], detail=raw["detail"][-1500:])
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        pass
    return dict(**result, ms=round(1000 * (perf_counter() - start)), key=key)


def diff_files(before, after, prefix=""):
    def line_with_marker(line):
        return line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"

    return "".join(
        "".join(
            line_with_marker(line)
            for line in difflib.unified_diff(
                before.get(k, "").splitlines(True),
                after.get(k, "").splitlines(True),
                "a/" + prefix + k if k in before else "/dev/null",
                "b/" + prefix + k if k in after else "/dev/null",
            )
        )
        for k in sorted(before.keys() | after.keys())
        if before.get(k) != after.get(k)
    )


def context_map(project):
    out = {}
    for path, text in project.head.items():
        if project.language == "python":
            try:
                nodes = list(ast.walk(ast.parse(text)))
                out[path] = {
                    "imports": [
                        ast.unparse(n) for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom))
                    ][:30],
                    "symbols": [
                        n.name
                        for n in nodes
                        if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
                    ][:50],
                }
            except (SyntaxError, ValueError, RecursionError):
                out[path] = {"parse_error": True}
        else:
            out[path] = {
                "imports": [
                    line.strip()[:150]
                    for line in text.splitlines()
                    if re.search(r"^\s*(import |#include|.*\brequire\()", line)
                ][:30]
            }
    return out
