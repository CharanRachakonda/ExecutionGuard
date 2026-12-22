"""Optional named workspace tokens. Store only token digests in the user file."""

import argparse
import hashlib
import json
import os
import re
import secrets
from pathlib import Path


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


def principal(request):
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not request.headers.get("authorization", "").startswith("Bearer "):
        token = ""
    key = os.getenv("EG_TOKEN")
    users = os.getenv("EG_USERS")
    if key and secrets.compare_digest(key.encode(), token.encode()):
        return "admin", "admin"
    if users and token:
        try:
            records = json.loads(Path(users).read_text())
            for name, user in records.items():
                if user["role"] in ("admin", "reviewer", "auditor") and secrets.compare_digest(
                    user["digest"], fingerprint(token)
                ):
                    return name, user["role"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None
    if key or users:
        return None
    if request.client.host in {"127.0.0.1", "::1", "testclient"} and request.url.hostname in {
        "localhost",
        "127.0.0.1",
        "::1",
        "testserver",
    }:
        return "admin", "admin"
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Issue a new, named workspace credential.")
    parser.add_argument("file", type=Path)
    parser.add_argument("name")
    parser.add_argument("role", choices=["admin", "reviewer", "auditor"])
    args = parser.parse_args()
    if not re.fullmatch("[A-Za-z0-9_-]{1,48}", args.name) or args.name in ("admin", "webhook"):
        parser.error("Use a unique account name.")
    users = json.loads(args.file.read_text()) if args.file.exists() else {}
    if args.name in users:
        parser.error("This user already exists.")
    token = secrets.token_urlsafe(32)
    users[args.name] = dict(role=args.role, digest=fingerprint(token))
    os.umask(0o077)
    args.file.write_text(json.dumps(users, indent=2))
    print(token)
