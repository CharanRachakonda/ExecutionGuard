import argparse
import json
from pathlib import Path

from .jobs import parse, run
from .reporting import publish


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
    change = parse(payload, fetch=True)
    report = run(change)
    if args.publish and report["findings"]:
        publish(change, report)
    if args.audit:
        args.audit.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"status": report["status"], "findings": report["findings"]}, indent=2))
    return {"verified": 1, "withheld": 0}.get(report["status"], 2)


if __name__ == "__main__":
    raise SystemExit(main())
