"""Read selected files at immutable commit IDs from public hosted APIs."""

import ast
import base64
import os
import re
from typing import Literal
from urllib.parse import quote

import httpx
from pydantic import Field

from .domain import Record
from .projects import EXTENSIONS, Repository, safe_path, validate_files


class FileSource(Record):
    provider: Literal["github", "gitlab"]
    repo: str = Field(
        pattern=r"^[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)+$",
        max_length=140,
    )
    ref: str = Field(pattern=r"^([1-9][0-9]{0,8}|[a-fA-F0-9]{40})$")
    path: str = Field(pattern=r"^[A-Za-z0-9_./-]+\.py$", max_length=175)


class Source(FileSource):
    target: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


def extract(file, target):
    if len(file) > 120000:
        raise ValueError("Select a smaller file.")
    code = file.decode("utf-8")
    fns = [
        node
        for node in ast.parse(code).body
        if isinstance(node, ast.FunctionDef) and node.name == target
    ]
    if len(fns) != 1 or fns[0].decorator_list:
        raise ValueError("Expected one undecorated top-level function on each revision.")
    return ast.get_source_segment(code, fns[0]) + "\n"


def session(source, token=None):
    gh = source.provider == "github"
    if gh and source.repo.count("/") != 1:
        raise ValueError("Invalid repository path.")
    allowed = os.getenv("EG_REPOS", "").split(",")
    headers = {}
    if token:
        if not gh:
            raise ValueError("Expected GitHub.")
        headers["Authorization"] = "Bearer " + token
    elif source.provider + "/" + source.repo in allowed and (
        token := os.getenv("EG_" + source.provider.upper() + "_TOKEN")
    ):
        headers["Authorization"] = "Bearer " + token
    root = (
        "https://api.github.com/repos/" + source.repo
        if gh
        else "https://gitlab.com/api/v4/projects/" + quote(source.repo, safe="")
    )

    def get(path):
        with httpx.stream("GET", root + path, headers=headers, timeout=12) as r:
            r.raise_for_status()
            import json

            data = bytearray()
            for block in r.iter_bytes():
                data.extend(block)
                if len(data) > 2500000:
                    raise ValueError("Repository response too large.")
            return json.loads(data)

    if len(source.ref) == 40:
        info = get(("/commits/" if gh else "/repository/commits/") + source.ref)
        base = info["parents"][0]["sha"] if gh else info["parent_ids"][0]
        head = info["sha"] if gh else info["id"]
        title = (info["commit"] if gh else info)["message"]
    else:
        info = get(("/pulls/" if gh else "/merge_requests/") + source.ref)
        base = info["base"]["sha"] if gh else info["diff_refs"]["base_sha"]
        head = info["head"]["sha"] if gh else info["diff_refs"]["head_sha"]
        title = info["title"]

    if not all(re.fullmatch("[0-9a-f]{40}", rev) for rev in (base, head)):
        raise ValueError("Expected pinned commits.")
    return base, head, title.splitlines()[0][:200], get


def revisions(source):
    if ".." in source.path or source.path.startswith("/"):
        raise ValueError("Invalid path.")
    gh = source.provider == "github"
    base, head, title, get = session(source)

    def read(sha):
        if not re.fullmatch("[a-f0-9]{40}", sha):
            raise ValueError("Invalid revision")
        path = (
            "/contents/" + source.path if gh else "/repository/files/" + quote(source.path, safe="")
        )
        content = get(path + "?ref=" + sha)["content"]
        file = base64.b64decode(content)
        if len(file) > 120000:
            raise ValueError("Select a smaller file.")
        return file

    return (
        read(base),
        read(head),
        title.splitlines()[0][:200],
        f"{source.provider}/{source.repo} {source.path} {base} → {head}",
    )


def discover(source: FileSource):
    before, after, title, origin = revisions(source)

    def functions(file):
        text = file.decode("utf-8")
        return {
            n.name: ast.get_source_segment(text, n)
            for n in ast.parse(text).body
            if isinstance(n, ast.FunctionDef) and not n.decorator_list
        }

    left, right = functions(before), functions(after)
    return {
        "title": title,
        "origin": origin,
        "targets": sorted(
            k
            for k in left.keys() & right.keys()
            if left[k] != right[k] and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,63}", k)
        ),
    }


def load(source: Source):
    left, right, title, origin = revisions(source)

    return dict(
        source=source.model_dump(),
        base=extract(left, source.target),
        head=extract(right, source.target),
        target=source.target,
        title=title,
        origin=origin,
    )


def is_test(path):
    name = path.split("/")[-1]
    return bool(
        re.search(r"^(test_|Test[A-Z]|test\.[^.]+$)|(_test|Test|\.test|\.spec)\.[^.]+$", name)
    ) and not name.endswith((".h", ".hpp"))


def load_project(source: Repository, *, token=None, before=None):
    """Fetch the complete selected source subtree at two pinned commits."""
    base, head, title, get = session(source, token) if token else session(source)
    if before and before != "0" * 40:
        if not re.fullmatch("[a-f0-9]{40}", before):
            raise ValueError("Invalid base.")
        base = before
    gh = source.provider == "github"
    prefix = source.directory + "/" if source.directory else ""
    cached = {}

    def snapshot(rev):
        if gh:
            tree = get("/git/trees/" + rev + "?recursive=1")
            if tree.get("truncated"):
                raise ValueError("Incomplete repository tree.")
            items = tree["tree"]
        else:
            items = []
            for page in range(1, 12):
                rows = get(f"/repository/tree?ref={rev}&recursive=true&per_page=100&page={page}")
                items.extend(rows)
                if len(rows) < 100:
                    break
            else:
                raise ValueError("Repository tree too large.")
        files = {}
        for item in items:
            path = item["path"]
            if (
                item["type"] != "blob"
                or not path.startswith(prefix)
                or not path.endswith(EXTENSIONS[source.language])
            ):
                continue
            relative = path[len(prefix) :]
            if any(
                s in {".venv", "node_modules", "dist", "vendor", "build", "__pycache__"}
                for s in relative.split("/")[:-1]
            ):
                continue
            if not safe_path(relative) or item.get("mode") == "120000":
                raise ValueError("Unsupported file or symlink.")
            if len(files) >= 48 or item.get("size", 0) > 65000:
                raise ValueError("Select a smaller folder.")
            sha = item["sha" if gh else "id"]
            if not re.fullmatch("[a-f0-9]{40}", sha):
                raise ValueError("Invalid file revision.")
            if sha not in cached:
                obj = get(("/git/blobs/" if gh else "/repository/blobs/") + sha)
                cached[sha] = base64.b64decode(obj["content"]).decode("utf8")
            files[relative] = cached[sha]
            validate_files(files, source.language)
        if not files:
            raise ValueError("No source files for this language and directory.")
        return files

    left, right = snapshot(base), snapshot(head)
    tests = {k: v for k, v in left.items() if is_test(k)}
    intent = {k: v for k, v in right.items() if is_test(k) and k not in tests}
    return dict(
        kind="project",
        source=source.model_dump(),
        language=source.language,
        title=title,
        revisions=[base, head],
        base={k: v for k, v in left.items() if not is_test(k)},
        head={k: v for k, v in right.items() if not is_test(k)},
        tests=tests,
        intent=intent,
        generate=not tests,
    )
