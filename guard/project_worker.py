"""Container entrypoint. No network, host directories, tokens or model clients."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path


def main():
    payload = json.load(sys.stdin)
    files, test, language = (payload[k] for k in ("files", "test", "language"))
    for name, code in files.items():
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code, encoding="utf-8")

    def run(cmd, stage):
        # Bound output on tmpfs before reading any of it into the parent process.
        with open("/tmp/output", "w+b") as output:
            child = subprocess.run(
                cmd, stdin=subprocess.DEVNULL, stdout=output, stderr=output, timeout=16
            )
            output.seek(0, os.SEEK_END)
            output.seek(max(0, output.tell() - 4096))
            log = output.read().decode("utf-8", "replace")
        status = "pass" if child.returncode == 0 else stage
        if child.returncode < 0:
            status = "error"
        return {"status": status, "detail": log[-1500:]}

    if language == "python":
        build = ["python", "-m", "compileall", "-q", "."]
        # Run the fixed test module by file path, including in nested test folders.
        command = [
            "python",
            "-B",
            "-c",
            """import importlib.util, sys, unittest
spec = importlib.util.spec_from_file_location("eg_suite",sys.argv[1])
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)
suite = unittest.defaultTestLoader.loadTestsFromModule(mod)
result = unittest.TextTestRunner(verbosity=2).run(suite)
if result.testsRun <= len(result.skipped): sys.exit(3)
sys.exit(0 if result.wasSuccessful() else 1)
""",
            test,
        ]
    elif language in ("typescript", "javascript"):
        build = None
        command = ["node", "--test", "--test-reporter=tap", test]
    elif language == "java":
        build = ["javac", "-J-Xmx192m", "-proc:none", "-d", ".", *sorted(files)]
        command = ["java", "-Xmx128m", "-ea", "-cp", ".", Path(test).stem]
    else:
        cpp = language == "cpp"
        build = [
            "g++" if cpp else "gcc",
            "-std=c++17" if cpp else "-std=c11",
            *sorted(p for p in files if p.endswith((".cpp", ".cc", ".c"))),
            "-o",
            "/work/check",
        ]
        command = ["/work/check"]
    if build:
        result = run(build, "build_failed")
        if result["status"] != "pass":
            return result
    result = run(command, "failed")
    if result["status"] == "pass":
        marker = {
            "python": r"Ran [1-9]\d* tests? in ",
            "javascript": r"# pass [1-9]",
            "typescript": r"# pass [1-9]",
        }.get(language)
        if marker and not re.search(marker, result["detail"]):
            return {"status": "error", "detail": "No passing tests recorded."}
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except (subprocess.TimeoutExpired, OSError, ValueError):
        print(json.dumps({"status": "error", "detail": "Timeout or workspace error."}))
