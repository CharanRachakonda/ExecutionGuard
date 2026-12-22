"""Shared entry point for the CLI, invocation handler and dashboard."""

from .domain import Change
from .project_review import project_review
from .projects import Project, Repository
from .repository import Source, load, load_project
from .review import review


def parse(data, fetch=False):
    payload = dict(data)
    project = payload.get("kind") == "project"
    if fetch and payload.get("source"):
        if project:
            loaded = load_project(Repository.model_validate(payload["source"]))
            payload = {**payload, **loaded, "generate": payload.get("generate", loaded["generate"])}
        else:
            payload.update(load(Source.model_validate(payload["source"])))
    return Project.model_validate(payload) if project else Change.model_validate(payload)


def run(change, *args):
    return (project_review if isinstance(change, Project) else review)(change, *args)
