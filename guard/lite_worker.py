"""One trusted Python project test in a separate, syscall-filtered interpreter."""

import contextlib
import importlib.util
import io
import json
import os
import sys
import unittest

# Load the existing filter before restricting the child. No submitted source on sys.path.
sys.path.insert(0, os.path.dirname(__file__))
from worker import isolate  # noqa: E402


class Sources:
    def __init__(self, files):
        self.modules = {}
        for path, source in files.items():
            package = path.endswith("/__init__.py")
            name = path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
            self.modules[name] = (compile(source, path, "exec"), package, path)

    def find_spec(self, fullname, path=None, target=None):
        if fullname in self.modules:
            return importlib.util.spec_from_loader(
                fullname, self, is_package=self.modules[fullname][1]
            )
        if any(name.startswith(fullname + ".") for name in self.modules):
            return importlib.util.spec_from_loader(fullname, self, is_package=True)

    def create_module(self, spec):
        return None

    def exec_module(self, mod):
        if mod.__name__ in self.modules:
            code, _, mod.__file__ = self.modules[mod.__name__]
            exec(code, mod.__dict__)


def check(data):
    log = io.StringIO()
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        try:
            src = Sources(data["files"])
        except SyntaxError as e:
            return {"status": "build_failed", "detail": str(e)[:500]}
        sys.meta_path.insert(0, src)
        name = data["test"][:-3].replace("/", ".")
        if name in sys.modules:
            return {"status": "error", "detail": "Test name conflicts with a preloaded module."}
        try:
            mod = __import__(name, fromlist=["*"])
            suite = unittest.defaultTestLoader.loadTestsFromModule(mod)
            result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
        except (ImportError, PermissionError) as exc:
            return {
                "status": "error",
                "detail": f"Unsupported dependency in hosted Python. {str(exc)[:350]}",
            }
        except Exception as exc:
            return {"status": "failed", "detail": f"{type(exc).__name__} {str(exc)[:350]}"}
        if result.testsRun <= len(result.skipped):
            return {"status": "error", "detail": "No tests executed."}
        status = "pass" if result.wasSuccessful() else "failed"
        return {"status": status, "detail": log.getvalue()[-1500:]}


if __name__ == "__main__":
    data = json.load(sys.stdin)
    # Keep writes by submitted code away from the protocol stream.
    channel = os.dup(1)
    with open(os.devnull, "w") as null:
        os.dup2(null.fileno(), 1)
        os.dup2(null.fileno(), 2)
    isolate()
    os.write(channel, json.dumps(check(data)).encode())
