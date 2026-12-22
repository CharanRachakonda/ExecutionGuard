import hmac
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from guard import api, monitors
from guard import github_app as gh
from guard.access import fingerprint
from guard.jobs import parse, run
from guard.projects import run_test

RULE = dict(
    repo="team/sample", repo_id=42, installation=7, language="python", directory="src", pushes=True
)
PROJECT = json.loads(Path("projects/directory.json").read_text())
BASE, HEAD = "a" * 40, "b" * 40
REPO = {"full_name": "team/sample", "id": 42}
PR = {
    "state": "open",
    "draft": False,
    "head": {"repo": REPO, "sha": HEAD, "ref": "fix"},
    "base": {"repo": REPO, "ref": "main"},
}
EVENT = dict(action="opened", number=19, pull_request=PR, repository=REPO, installation={"id": 7})


class AppTests(unittest.TestCase):
    def setUp(self):
        d = Path(self.enterContext(tempfile.TemporaryDirectory()))
        users = d / "users"
        users.write_text(
            json.dumps({"reader": {"role": "reviewer", "digest": fingerprint("read")}})
        )
        self.enterContext(patch.object(api, "DB", str(d / "db")))
        self.enterContext(
            patch.dict(
                os.environ,
                EG_TOKEN="admin",
                EG_USERS=str(users),
                EG_APP_SEAL="test-seal",
                EG_GITHUB_APP_SLUG="test-app",
                EG_GITHUB_APP_ID="22",
                EG_GITHUB_OWNER_ID="12",
                EG_GITHUB_APP_PRIVATE_KEY="dummy",
                EG_GITHUB_WEBHOOK_SECRET="test-secret",
                EG_PUBLIC_URL="https://testserver",
                EG_GITHUB_CLIENT_ID="client",
                EG_GITHUB_CLIENT_SECRET="secret",
                EG_MODEL="test",
                EG_MODEL_URL="https://example.invalid",
                EG_HOSTED_PYTHON="1",
                EG_PROJECT_DOCKER="0",
                EG_PROJECT_RUNNER_URL="",
                EG_GITHUB_BACKUP="",
            )
        )
        self.c = self.enterContext(
            TestClient(api.app, base_url="https://testserver", follow_redirects=False)
        )
        self.c.headers["Authorization"] = "Bearer admin"

    def connect(self, **settings):
        with patch("guard.github_app.token_for", return_value=("test", {})):
            result = self.c.post("/api/github/monitors", json={**RULE, **settings})
            self.assertEqual(result.status_code, 200, result.text)

    def event(self, event=EVENT, typ="pull_request"):
        body = json.dumps(event).encode()
        return self.c.post(
            "/hooks/github",
            content=body,
            headers={
                "X-GitHub-Event": typ,
                "X-Hub-Signature-256": "sha256="
                + hmac.new(b"test-secret", body, "sha256").hexdigest(),
            },
        ).json()

    def wait(self, job):
        for _ in range(300):
            row = self.c.get("/api/reviews/" + job).json()
            if row["status"] != "running":
                return row
            time.sleep(0.03)
        self.fail("review timeout")

    def test_private_admin_and_oauth(self):
        self.c.headers["Authorization"] = "Bearer read"
        self.assertEqual(self.c.get("/api/github").status_code, 403)
        del self.c.headers["Authorization"]
        self.assertEqual(self.c.get("/api/github").status_code, 401)
        start = self.c.get("/github/login")
        params = parse_qs(urlparse(start.headers["location"]).query)
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertEqual(self.c.get("/github/callback?state=bogus&code=test").status_code, 403)
        with patch("guard.github_app.httpx.post") as post, patch("guard.github_app.request") as get:
            post.return_value.raise_for_status.return_value.json.return_value = {
                "access_token": "temporary"
            }
            args = {"code": "temp", "state": params["state"][0]}
            get.return_value = {"id": 13}
            self.assertEqual(self.c.get("/github/callback", params=args).status_code, 403)
            get.return_value = {"id": 12}
            self.assertEqual(self.c.get("/github/callback", params=args).status_code, 303)
        self.assertEqual(self.c.get("/api/github").status_code, 200)
        self.c.post("/api/github/logout", json={})
        self.assertEqual(self.c.get("/api/github").status_code, 401)

    def test_register_and_restore(self):
        os.environ.pop("EG_GITHUB_APP_ID")
        response = self.c.post("/api/github/register", json={}).json()
        self.assertFalse(response["manifest"]["public"])
        self.assertEqual(response["manifest"]["default_events"], ["pull_request", "push"])
        state = parse_qs(urlparse(response["action"]).query)["state"][0]
        with patch("guard.monitors.httpx.post") as convert:
            convert.return_value.raise_for_status.return_value.json.return_value = dict(
                id=22,
                slug="test-app",
                pem="private-value",
                owner={"id": 12},
                client_id="client",
                client_secret="secret",
                webhook_secret="test-secret",
            )
            self.assertEqual(self.c.get("/github/registered?state=no&code=abc").status_code, 403)
            convert.assert_not_called()
            self.assertEqual(
                self.c.get(
                    "/github/registered", params={"code": "abc", "state": state}
                ).status_code,
                303,
            )
        self.connect()
        self.assertNotIn("private-value", self.c.get("/api/github").text)
        backup = self.c.post("/api/github/backup", json={}).json()["backup"]
        self.assertNotIn("private-value", backup)
        os.environ["EG_GITHUB_BACKUP"] = backup
        api.sql("DELETE FROM github_registration")
        api.sql("DELETE FROM github_monitors")
        monitors.setup(api.sql)
        self.assertEqual(monitors.lookup(api.sql, RULE["repo"]).repo_id, 42)

    def test_push_and_dedup(self):
        self.connect()
        body = dict(
            repository=REPO, installation={"id": 7}, ref="refs/heads/topic", before=BASE, after=HEAD
        )
        for invalid in (
            dict(ref="refs/tags/test"),
            dict(installation={"id": 99}),
            dict(deleted=True),
            dict(sender={"login": "test-app[bot]"}),
        ):
            self.assertTrue(self.event(body | invalid, "push")["ignored"])
        with patch(
            "guard.github_app.snapshot",
            return_value=PROJECT | {"revisions": [BASE, HEAD], "patch": {}},
        ) as snapshot:
            job = self.event(body, "push")["id"]
            self.assertTrue(self.event(body, "push")["duplicate"])
            row = self.wait(job)
            self.assertEqual(row["status"], "unresolved", row["stage"])
            self.assertEqual(snapshot.call_args.args[1]["before"], BASE)
            self.assertFalse(row["can_apply"])
        self.c.post("/api/github/disconnect", json={"repo": RULE["repo"]})
        self.assertTrue(self.event()["ignored"])

    def test_pr_verify_comment_and_approved_fix(self):
        self.connect(repair=True, comments=True, apply=True)
        source = gh.Monitor(**RULE).source("19")
        project = {**PROJECT, "source": source.model_dump(), "revisions": [BASE, HEAD], "patch": {}}
        answers = [
            {"observation": "Review visibility", "decision": x}
            for x in ("defend", "support", "defend", "support")
        ]
        answers.append(
            {"edits": [{"path": "visibility.py", "code": PROJECT["patch"]["visibility.py"]}]}
        )
        with (
            patch("guard.github_app.snapshot", return_value=project),
            patch("guard.model.Agent.ask", side_effect=answers),
            patch("guard.monitors.comment", return_value="123") as comment,
        ):
            job = self.event()["id"]
            row = self.wait(job)
            self.assertEqual(row["status"], "verified", row["stage"])
            self.assertTrue(row["can_apply"])
            self.assertEqual(row["delivery"], "123")
            comment.assert_called_once()
        url = f"/api/reviews/{job}/apply"
        with (
            patch("guard.github_app.token_for", return_value=("temp", {"default_branch": "main"})),
            patch("guard.github_app.load_project", return_value=project),
            patch("guard.github_app.request") as req,
        ):
            approval = {"confirm": True, "head": HEAD}
            self.assertEqual(self.c.post(url, json={}).status_code, 409)
            self.assertEqual(self.c.post(url, json=approval | {"head": BASE}).status_code, 409)
            req.assert_not_called()
            req.return_value = PR | {"head": PR["head"] | {"sha": BASE}}
            with self.assertRaises(ValueError):
                gh.apply_fix(
                    monitors.lookup(api.sql, RULE["repo"]), parse(row["submission"]), row["report"]
                )
            req.side_effect = [
                PR,
                {"data": {"createCommitOnBranch": {"commit": {"oid": "d" * 40}}}},
            ]
            self.assertEqual(self.c.post(url, json=approval).status_code, 200)
            change = req.call_args.args[2]["variables"]["input"]
            self.assertEqual(change["expectedHeadOid"], HEAD)
            self.assertEqual(change["fileChanges"]["additions"][0]["path"], "src/visibility.py")
            self.assertEqual(self.c.post(url, json=approval).status_code, 409)
        self.assertEqual(self.c.get("/api/github").json()["rules"][0]["verified"], 1)

    def test_lite_runner(self):
        result = run(parse(PROJECT))
        self.assertEqual(result["status"], "verified")
        self.assertEqual(
            run_test("python", {"invalid.py": "def bad("}, "test.py", "pass")["status"],
            "build_failed",
        )
        self.assertEqual(run_test("python", {}, "test.py", "pass")["status"], "error")
        self.assertEqual(run_test("python", {}, "test.py", "open('/etc/hosts')")["status"], "error")

    def test_scoped_permissions(self):
        with (
            patch("guard.github_app.app_jwt", return_value="jwt"),
            patch("guard.github_app.request") as req,
        ):
            install = {"id": 7, "account": {"id": 12}, "app_id": 22}
            req.side_effect = [install, {"token": "temporary"}, REPO]
            gh.token_for(gh.Monitor(**RULE))
            config = req.call_args_list[1].args[2]
            self.assertEqual(config["repository_ids"], [42])
            self.assertEqual(config["permissions"], {"contents": "read", "pull_requests": "read"})
            req.side_effect = [install | {"account": {"id": 999}}]
            with self.assertRaises(ValueError):
                gh.token_for(gh.Monitor(**RULE))
