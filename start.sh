#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ "$(uname -s)" != Linux ]; then
    echo "This runner needs Linux. Use Docker Compose or WSL2 as described in README.md."
    exit 1
fi
python3 -c 'import sys, ctypes; assert sys.version_info >= (3,11), "Python 3.11+ required"; ctypes.CDLL("libseccomp.so.2")'
if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
    .venv/bin/python -m pip install -r requirements.txt
    cp requirements.txt .venv/installed.txt
fi
if [ ! -f web/dist/index.html ]; then
    (cd web && npm ci && npm run build)
fi
if [ "${1:-}" = "--projects" ] && [ -z "${EG_PROJECT_RUNNER_URL:-}" ]; then
    docker build -f Dockerfile.projects -t executionguard-projects:1 .
    export EG_PROJECT_DOCKER=1
fi
exec .venv/bin/python -m uvicorn guard.api:app --host 127.0.0.1 --port "${PORT:-3000}" --no-proxy-headers
