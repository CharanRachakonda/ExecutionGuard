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
if [ -z "${EG_MODEL_URL:-}" ] && [ -z "${EG_MODEL:-}" ]; then
    export EG_CACHE="${EG_CACHE:-$HOME/.cache/executionguard}"
    .venv/bin/python bootstrap.py
    model_port="${EG_MODEL_PORT:-8797}"
    export EG_MODEL_URL="http://127.0.0.1:$model_port/v1/chat/completions" EG_MODEL=qwen2.5-coder EG_FORMAT=schema
    "$EG_CACHE/llama/build/bin/llama-server" -m "$EG_CACHE/coder.gguf" -t "${EG_THREADS:-2}" -np 1 -c 8192 -a "$EG_MODEL" --port "$model_port" --host 127.0.0.1 >"$EG_CACHE/model.log" 2>&1 &
    pid=$!
    trap 'kill "$pid" 2>/dev/null || true' EXIT
    .venv/bin/python - "$model_port" "$pid" <<'PYTHON'
import httpx,sys,time,os
for _ in range(120):
    time.sleep(1)
    os.kill(int(sys.argv[2]),0)
    try:
        if httpx.get(f"http://127.0.0.1:{sys.argv[1]}/health",trust_env=False).is_success: break
    except httpx.HTTPError: pass
else: raise SystemExit("Model startup failed. Check model.log.")
PYTHON
elif [ -z "${EG_MODEL:-}" ] || [ -z "${EG_MODEL_URL:-}" ]; then
    echo "Configure both EG_MODEL and EG_MODEL_URL."
    exit 1
fi
.venv/bin/python -m uvicorn guard.api:app --host 127.0.0.1 --port "${PORT:-3000}" --no-proxy-headers
