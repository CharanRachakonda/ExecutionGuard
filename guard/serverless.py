"""Optional private function invocation. Use an independent execution service."""

import os

from .domain import Change
from .reporting import feedback
from .repository import Source, load
from .review import review


def handler(event, context):
    if not os.getenv("EG_RUNNER_URL") or not os.getenv("EG_RUNNER_KEY"):
        raise ValueError("A dedicated authenticated runner is required.")
    data = dict(event)
    if data.get("source"):
        data.update(load(Source.model_validate(data["source"])))
    change = Change.model_validate(data)
    if change.mode != "model":
        raise ValueError("Model mode required.")
    result = review(change)
    return {**feedback(result), "input_hash": result["input_hash"], "ms": result["ms"]}
