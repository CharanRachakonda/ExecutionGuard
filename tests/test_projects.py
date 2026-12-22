import base64
import hmac
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from guard import api
from guard.access import fingerprint
from guard.domain import digest
from guard.jobs import parse, run
from guard.projects import Repository, run_test
from guard.reporting import publish
from guard.repository import is_test, load_project

EXAMPLE = json.loads(Path("projects/directory.json").read_text())
SOURCE = {
    "provider": "github",
    "repo": "team/example",
    "ref": "1",
    "language": "python",
    "directory": "src",
}
PINS = ["a" * 40, "b" * 40]


def sample(**kwargs):
    return parse({**EXAMPLE, **kwargs})


def simulate(language, files, path, code):
    status = "failed" if files == EXAMPLE["head"] and path in EXAMPLE["tests"] else "pass"
    return {"status": status, "detail": "test log", "ms": 2}


def debate():
    return [
        {"decision": action, "observation": "test evidence"}
        for action in ["defend", "disputed", "defend", "support"]
    ]


class ProjectTests(unittest.TestCase):
    def test_contract(self):
        for change in (
            dict(base={"../x.py": "bad"}),
            dict(head={"/x.py": "bad"}),
            dict(head={"a.py": "x" * 16001}),
            dict(patch={"test_visibility.py": "x"}),
            dict(tests={}),
            dict(language="java"),
            dict(intent=EXAMPLE["tests"]),
        ):
            with self.assertRaises(ValidationError):
                sample(**change)

    @patch("guard.project_review.run_test", side_effect=simulate)
    def test_replay_and_proof(self, executor):
        report = run(sample())
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["findings"][0]["expectation"], "policy")
        self.assertEqual(len(executor.call_args_list), 10)
        self.assertIn(
            "from visibility import visible_email",
            report["dependencies"]["directory.py"]["imports"],
        )
        self.assertEqual(
            report["findings"][0]["revisions"][-1], digest(EXAMPLE["head"] | EXAMPLE["patch"])
        )
        self.assertEqual(report["usage"], [])

    def test_actor_and_repair_feedback(self):
        def executor(lang, files, name, code):
            if files.get("visibility.py") == "broken":
                return dict(status="build_failed", detail="invalid syntax")
            return simulate(lang, files, name, code)

        answers = [
            *debate(),
            {"code": "generated"},
            {"edits": [{"path": "visibility.py", "code": "broken"}]},
            {"edits": [{"path": "visibility.py", "code": EXAMPLE["patch"]["visibility.py"]}]},
        ]
        with (
            patch("guard.model.Agent.ask", side_effect=answers) as ask,
            patch("guard.project_review.run_test", side_effect=executor),
        ):
            report = run(sample(mode="model", generate=True, patch={}))
        self.assertEqual(report["status"], "verified")
        self.assertIn("test_generated.py", report["tests"])
        self.assertIn("test_generated.py", ask.call_args_list[4].args[0])
        stages = [event["kind"] for event in report["events"]]
        self.assertLess(stages.index("response"), stages.index("generated"))
        self.assertLess(stages.index("generated"), stages.index("checking"))
        self.assertEqual(len(report["attempts"]), 2)
        self.assertIn("invalid syntax", str(ask.call_args.args[1]["previous"]))
        self.assertEqual(len(ask.call_args.args[1]["discussion"]), 4)

    def test_replay_and_rollback_withhold(self):
        with patch("guard.project_review.run_test", side_effect=simulate):
            self.assertEqual(run(sample(patch=EXAMPLE["base"]))["status"], "unresolved")
        with patch(
            "guard.project_review.run_test",
            side_effect=[dict(status=s, detail="") for s in ("pass", "failed", "pass", "failed")],
        ):
            report = run(sample())
        self.assertFalse(report["findings"])
        self.assertEqual(report["status"], "inconclusive")

    def test_refutation_and_withdrawal(self):
        for decisions in [["withdraw"], ["defend", "refute", "defend", "refute"]]:
            with (
                patch("guard.project_review.run_test", side_effect=simulate),
                patch(
                    "guard.model.Agent.ask",
                    side_effect=[dict(decision=d, observation="reason") for d in decisions],
                ),
            ):
                report = run(sample(mode="model"))
                self.assertEqual(report["status"], "withheld")
                self.assertFalse(report["attempts"])

    def test_evidence_binding(self):
        with (
            patch.dict(
                os.environ,
                EG_PROJECT_RUNNER_URL="https://runner.invalid/project",
                EG_RUNNER_KEY="demo",
            ),
            patch("guard.projects.httpx.post") as post,
        ):
            post.return_value.raise_for_status.return_value.json.return_value = dict(
                status="pass", key="wrong", detail=""
            )
            self.assertEqual(
                run_test("python", {"x.py": "x=1"}, "test.py", "pass")["status"], "error"
            )

    def test_test_file_detection(self):
        for path in ("test.c", "check/test.cpp", "AuthTest.java", "api.test.mts", "test_access.py"):
            self.assertTrue(is_test(path))
        for path in ("project_test.h", "testimonials.js", "service.py"):
            self.assertFalse(is_test(path))

    def test_repository_tree_and_frozen_test(self):
        for provider in ("github", "gitlab"):
            source = Repository(**{**SOURCE, "provider": provider})

            def read(path):
                if "tree" in path:
                    head = PINS[1] in path
                    rows = [
                        {"type": "blob", "path": "src/" + name, "id": key * 40, "sha": key * 40}
                        for name, key in [
                            ("calc.py", "a" if head else "b"),
                            ("test_calc.py", "c" if head else "d"),
                        ]
                    ]
                    return {"tree": rows} if provider == "github" else rows
                return {"content": base64.b64encode(path[-1].encode()).decode()}

            with patch("guard.repository.session", return_value=(*PINS, "demo", read)):
                data = load_project(source)
                self.assertEqual(data["tests"], {"test_calc.py": "d"})
                self.assertEqual(data["head"], {"calc.py": "a"})
                self.assertEqual(data["base"], {"calc.py": "b"})

    def test_stale_project_ineligible(self):
        project = sample(mode="model", source=SOURCE, revisions=PINS)
        with (
            patch("guard.model.Agent.ask", side_effect=debate()),
            patch("guard.project_review.run_test", side_effect=simulate),
        ):
            report = run(project)
        with (
            patch.dict(
                os.environ, EG_PUBLISH_REPOS="github/team/example", EG_GITHUB_WRITE_TOKEN="test"
            ),
            patch("guard.reporting.load_project") as load,
            patch("guard.reporting.httpx.post") as post,
        ):
            load.return_value = {**project.model_dump(), "revisions": [PINS[0], "c" * 40]}
            with self.assertRaises(ValueError):
                publish(project, report)
            post.assert_not_called()
            load.return_value = project.model_dump()
            post.return_value.json.return_value = {"id": 123}
            self.assertEqual(publish(project, report), "123")
            self.assertIn("src/visibility.py", post.call_args.kwargs["json"]["body"])


class IntakeTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(api, "DB", str(folder / "db")))
        users = folder / "users.json"
        users.write_text(
            json.dumps(
                {
                    k: dict(role=v, digest=fingerprint(k + "-token"))
                    for k, v in [("a", "reviewer"), ("b", "reviewer"), ("c", "auditor")]
                }
            )
        )
        settings = {
            p + "/team/example": {"language": "python", "directory": "src", "mode": "verify"}
            for p in ("github", "gitlab")
        }
        self.enterContext(
            patch.dict(
                os.environ,
                EG_USERS=str(users),
                EG_TOKEN="admin-token",
                EG_GITHUB_WEBHOOK_SECRET="test-secret",
                EG_GITLAB_WEBHOOK_SECRET="gl-secret",
                EG_PROJECT_DOCKER="1",
                EG_AUTOREVIEW=json.dumps(settings),
            )
        )
        self.enterContext(patch("guard.project_review.run_test", side_effect=simulate))
        self.client = self.enterContext(TestClient(api.app))
        self.client.headers["Authorization"] = "Bearer admin-token"

    def job(self, job):
        for _ in range(250):
            row = self.client.get("/api/reviews/" + job).json()
            if row["status"] != "running":
                return row
            time.sleep(0.02)
        self.fail("Job did not finish")

    def test_roles(self):
        self.client.headers["Authorization"] = "Bearer a-token"
        job = self.client.post("/api/projects", json=EXAMPLE).json()["id"]
        self.assertEqual(self.job(job)["status"], "verified")
        self.client.headers["Authorization"] = "Bearer b-token"
        self.assertEqual(self.client.get("/api/reviews").json(), [])
        self.assertEqual(self.client.get("/api/reviews/" + job + "/feedback").status_code, 404)
        self.assertEqual(
            self.client.post("/api/reviews/" + job + "/publish", json={}).status_code, 403
        )
        self.client.headers["Authorization"] = "Bearer c-token"
        self.assertEqual(self.job(job)["owner"], "a")
        self.assertEqual(self.client.post("/api/projects", json=EXAMPLE).status_code, 403)

    def test_webhooks(self):
        self.client.headers.pop("Authorization")
        for provider in ("github", "gitlab"):
            repo = {"full_name": "team/example"}
            if provider == "github":
                data = {
                    "number": 1,
                    "action": "opened",
                    "repository": repo,
                    "pull_request": {
                        "base": {"repo": repo},
                        "head": {"repo": repo, "sha": PINS[1]},
                    },
                }
                body = json.dumps(data).encode()
                headers = {
                    "X-GitHub-Event": "pull_request",
                    "X-Hub-Signature-256": "sha256="
                    + hmac.new(b"test-secret", body, "sha256").hexdigest(),
                }
            else:
                data = {
                    "project": {"path_with_namespace": "team/example"},
                    "object_attributes": {
                        "action": "open",
                        "iid": 1,
                        "source_project_id": 3,
                        "target_project_id": 3,
                        "last_commit": {"id": PINS[1]},
                    },
                }
                body = json.dumps(data).encode()
                headers = {"X-Gitlab-Event": "Merge Request Hook", "X-Gitlab-Token": "gl-secret"}
            url = "/hooks/" + provider
            self.assertEqual(self.client.post(url, content=body).status_code, 401)
            with patch(
                "guard.api.load_project",
                return_value={
                    **EXAMPLE,
                    "source": {**SOURCE, "provider": provider},
                    "revisions": PINS,
                },
            ) as fetch:
                job = self.client.post(url, content=body, headers=headers).json()["id"]
                self.assertEqual(
                    self.client.post(url, content=body, headers=headers).json(),
                    dict(id=job, duplicate=True),
                )
                self.client.headers["Authorization"] = "Bearer admin-token"
                self.assertEqual(self.job(job)["status"], "verified")
                self.client.headers.pop("Authorization")
                fetch.assert_called_once()

    def test_hook_fork_and_unlisted(self):
        repo = {"full_name": "team/example"}
        data = {
            "number": 1,
            "action": "opened",
            "repository": repo,
            "pull_request": {
                "base": {"repo": repo},
                "head": {"repo": {"full_name": "fork/test"}, "sha": PINS[1]},
            },
        }
        body = json.dumps(data).encode()
        headers = {
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": "sha256=" + hmac.new(b"test-secret", body, "sha256").hexdigest(),
        }
        self.assertEqual(
            self.client.post("/hooks/github", content=body, headers=headers).json(),
            {"ignored": True},
        )
        self.assertEqual(
            self.client.post("/hooks/github", content=body + b" ", headers=headers).status_code, 401
        )
