"""Optional private function invocation. Use an independent execution service."""

import os

from .jobs import parse, run
from .reporting import feedback


def handler(event, context):
    if not os.getenv(
        "EG_PROJECT_RUNNER_URL" if event.get("kind") == "project" else "EG_RUNNER_URL"
    ) or not os.getenv("EG_RUNNER_KEY"):
        raise ValueError("A dedicated authenticated runner is required.")
    change = parse(event, fetch=True)
    if change.mode != "model":
        raise ValueError("Model mode required.")
    result = run(change)
    return {**feedback(result), "input_hash": result["input_hash"], "ms": result["ms"]}


def queue_handler(event, context):
    """One message per invocation. SQS owns retry and redrive."""
    import json

    import boto3

    (record,) = event["Records"]
    output = handler(json.loads(record["body"]), context)
    # Store only reviewed feedback. Never archive model credentials or input code here.
    boto3.client("s3").put_object(
        Bucket=os.environ["EG_RESULTS_BUCKET"],
        Key=f"verified/{record['messageId']}.json",
        Body=json.dumps(output).encode(),
        ContentType="application/json",
        ServerSideEncryption="AES256",
    )
