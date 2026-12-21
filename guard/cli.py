import argparse
import json
from pathlib import Path

from .domain import Change
from .reporting import publish
from .repository import Source, load
from .review import review


def main():
    parser = argparse.ArgumentParser(
        description="Verify functional changes and print release-eligible feedback."
    )
    parser.add_argument("file", type=Path)
    parser.add_argument("--audit", type=Path, help="Write private run details here")
    parser.add_argument(
        "--publish", action="store_true", help="Post verified results to the imported PR or MR"
    )
    args = parser.parse_args()
    payload = json.loads(args.file.read_text())
    if payload.get("source"):
        payload.update(load(Source.model_validate(payload.pop("source"))))
    change = Change.model_validate(payload)
    report = review(change)
    if args.publish and report["findings"]:
        publish(change, report)
    if args.audit:
        args.audit.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"status": report["status"], "findings": report["findings"]}, indent=2))
    return {"verified": 1, "withheld": 0}.get(report["status"], 2)


if __name__ == "__main__":
    raise SystemExit(main())
