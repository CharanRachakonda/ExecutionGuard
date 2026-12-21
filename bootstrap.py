"""Download and verify an open model and runtime on first launch."""

import hashlib
import os
import platform
import shutil
import urllib.request
from pathlib import Path
from zipfile import ZipFile

cache = Path(os.getenv("EG_CACHE", Path.home() / ".cache" / "executionguard"))
model = "https://huggingface.co/bartowski/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/main/Qwen2.5-Coder-1.5B-Instruct-Q4_K_M.gguf"
runtime = (
    "https://github.com/ggml-org/llama.cpp/releases/download/b6500/llama-b6500-bin-ubuntu-x64.zip"
)


def fetch(url, name, expected):
    path = cache / name
    if not path.is_file():
        print("Downloading", url, flush=True)
        with (
            urllib.request.urlopen(url, timeout=180) as response,
            path.with_suffix(".partial").open("wb") as out,
        ):
            shutil.copyfileobj(response, out)
        path.with_suffix(".partial").replace(path)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise RuntimeError(
                f"Checksum mismatch for {path}. Replace the cached file before retrying."
            )
    return path


if __name__ == "__main__":
    if platform.machine() != "x86_64":
        raise SystemExit(
            "Set EG_MODEL and EG_MODEL_URL for a compatible chat completions endpoint on this platform."
        )
    cache.mkdir(parents=True, exist_ok=True)
    archive = fetch(
        runtime, "llama.zip", "716803084e565fe779bc2d01ea576c418be141f8fabac97509bc6d7c3cd786b2"
    )
    with ZipFile(archive) as files:
        files.extractall(cache / "llama")
    (cache / "llama/build/bin/llama-server").chmod(0o755)
    fetch(model, "coder.gguf", "f530705d447660a4336c329981af164b471b60b974b1d808d57e8ec9fe23b239")
