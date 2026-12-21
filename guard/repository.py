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


class Source(Record):
    provider: Literal["github", "gitlab"]
    repo: str = Field(
        pattern=r"^[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)+$",
        max_length=140,
    )
    ref: str = Field(pattern=r"^([1-9][0-9]{0,8}|[a-fA-F0-9]{40})$")
    path: str = Field(pattern=r"^[A-Za-z0-9_./-]+\.py$", max_length=175)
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


def load(source):
    gh = source.provider == "github"
    if ".." in source.path or source.path.startswith("/") or (gh and source.repo.count("/") != 1):
        raise ValueError("Invalid repository path.")
    allowed = os.getenv("EG_REPOS", "").split(",")
    headers = {}
    if source.provider + "/" + source.repo in allowed and (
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

    def read(sha):
        if not re.fullmatch("[a-f0-9]{40}", sha):
            raise ValueError("Invalid revision")
        path = (
            "/contents/" + source.path if gh else "/repository/files/" + quote(source.path, safe="")
        )
        content = get(path + "?ref=" + sha)["content"]
        return extract(base64.b64decode(content), source.target)

    return dict(
        base=read(base),
        head=read(head),
        target=source.target,
        title=title.splitlines()[0][:200],
        origin=f"{source.provider}/{source.repo} {source.path} {base} → {head}",
    )
