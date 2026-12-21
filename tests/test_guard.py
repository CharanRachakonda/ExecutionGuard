import base64
import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from pydantic import ValidationError

from guard import api
from guard.domain import Change, digest, execute, matches
from guard.repository import Source, load
from guard.review import review
from research.benchmark import evaluate
from research.cases import cases


def example(n=0, **edits):
    return Change.model_validate({**cases[n]["change"], **edits})


class PipelineTests(unittest.TestCase):
    def test_repair_preserves_intent(self):
        r = review(example())
        self.assertEqual(r["status"], "verified")
        self.assertEqual(r["attempts"][0]["failed"], [2])
        self.assertEqual(r["attempts"][-1]["run"]["rows"], r["attempts"][-1]["replay"]["rows"])
        f = r["findings"][0]
        self.assertEqual(f["revisions"][-1], digest(f["code"]))
        self.assertEqual(f["evidence"][0]["head"], {"value": 5})
        self.assertTrue(all(x["suite"] == r["suite"] for x in r["attempts"]))

    def test_broken_patch_repaired(self):
        r = review(example(5))
        self.assertIn("error", r["attempts"][0]["run"])
        self.assertTrue(r["findings"])

    def test_abstains(self):
        for i, status in [(2, "withheld"), (6, "unresolved"), (11, "inconclusive")]:
            with self.subTest(i=i):
                r = review(example(i))
                self.assertEqual(r["status"], status)
                self.assertFalse(r["findings"])

    def test_distinct_args(self):
        check = example().checks[0]
        with self.assertRaises(ValidationError):
            example(checks=[check, check])

    def test_unsupported_input(self):
        for code in [
            "import math",
            "return open(x)",
            "return x.__class__",
            "return 2 ** x",
            "return min",
        ]:
            with self.subTest(code=code):
                self.assertIn("error", execute("def f(x):\n    " + code, "f", [[2]]))

    def test_timeout(self):
        with patch(
            "guard.domain.subprocess.run",
            side_effect=__import__("subprocess").TimeoutExpired("worker", 4),
        ):
            self.assertEqual(review(example())["status"], "inconclusive")

    def test_host_does_not_share_environment(self):
        with patch(
            "guard.domain.subprocess.run", return_value=type("Run", (), {"returncode": 1})
        ) as run:
            self.assertIn("error", execute("", "f", []))
            self.assertEqual(run.call_args.kwargs["env"], {})

    def test_ambiguous_types(self):
        self.assertFalse(matches({"value": False}, 0))
        self.assertFalse(matches({"exception": "ValueError"}, None))

    def test_missing_dependency(self):
        r = review(example(head="def shipping_fee(total,premium):\n    return missing"))
        self.assertEqual(r["status"], "inconclusive")

    def test_replay_disagreement(self):
        with (
            patch(
                "guard.review.execute",
                side_effect=[
                    {"rows": [{"value": 0}, {"value": 5}, {"value": 5}]},
                    {"rows": [{"value": 5}, {"value": 5}, {"value": 0}]},
                    {"error": "interrupted", "ms": 1},
                ],
            ),
            patch("guard.review.probes", return_value=[]),
        ):
            r = review(example())
            self.assertFalse(r["findings"])
            self.assertIn("replay", r["reason"])

    def test_model_response_cannot_override_criteria(self):
        replies = [
            {"claim": "Check cutoff", "candidate": True},
            {"challenge": "Check both tiers", "survives": True},
            {"inputs": [[65, True]]},
            {"code": example().base},
            {"code": example().head.replace("> 50", ">= 50")},
        ]

        def complete(url, headers, timeout, json):
            return httpx.Response(
                200,
                request=httpx.Request("POST", url),
                json={
                    "choices": [{"message": {"content": __import__("json").dumps(replies.pop(0))}}]
                },
            )

        with (
            patch.dict(os.environ, EG_MODEL="fixture", EG_MODEL_URL="https://model.invalid"),
            patch("guard.agents.httpx.post", side_effect=complete),
        ):
            r = review(example(mode="model"))
        self.assertEqual(r["status"], "verified")
        self.assertEqual(len(r["usage"]), 5)
        self.assertEqual(r["attempts"][0]["failed"], [2])

    def test_benchmark(self):
        actual = evaluate(cases)
        saved = json.loads(Path("research/results.json").read_text())
        self.assertEqual(actual["dataset_hash"], saved["dataset_hash"])
        self.assertEqual(actual["metrics"], saved["metrics"])
        self.assertTrue(any(r["holdout"] is False for r in actual["rows"]))

    def test_holdout_leakage(self):
        case = copy.deepcopy(cases[0])
        case["holdout"][0]["args"] = [49, False]
        with self.assertRaises(ValueError):
            evaluate([case])


class ImportTests(unittest.TestCase):
    def test_providers(self):
        base, head = "1" * 40, "2" * 40
        for provider in ["github", "gitlab"]:
            for ref in ["34", head]:
                with self.subTest(provider=provider, ref=ref):

                    def fake(request):
                        self.assertEqual(request.headers.get("Authorization"), "Bearer sample")
                        if "ref" in request.url.params:
                            sha = request.url.params["ref"]
                            code = example().head if sha == head else example().base
                            data = {"content": base64.b64encode(code.encode()).decode()}
                        else:
                            data = {
                                "base": {"sha": base},
                                "head": {"sha": head},
                                "title": "Demo",
                                "diff_refs": {"base_sha": base, "head_sha": head},
                                "sha": head,
                                "parents": [{"sha": base}],
                                "parent_ids": [base],
                                "id": head,
                                "commit": {"message": "Demo"},
                                "message": "Demo",
                            }
                        return httpx.Response(200, json=data)

                    with (
                        httpx.Client(transport=httpx.MockTransport(fake)) as client,
                        patch("guard.repository.httpx.stream", client.stream),
                        patch.dict(
                            os.environ,
                            EG_REPOS=provider + "/me/demo",
                            EG_GITHUB_TOKEN="sample",
                            EG_GITLAB_TOKEN="sample",
                        ),
                    ):
                        result = load(
                            Source(
                                provider=provider,
                                repo="me/demo",
                                ref=ref,
                                path="app.py",
                                target="shipping_fee",
                            )
                        )
                        self.assertEqual(result["base"], example().base)
                        self.assertEqual(result["head"], example().head)
                        self.assertIn(head, result["origin"])


class ApiTests(unittest.TestCase):
    def test_auth_and_history(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(api, "DB", tmp + "/test.sqlite"),
            patch.dict(os.environ, EG_TOKEN="test-only"),
            TestClient(api.app) as client,
        ):
            self.assertEqual(client.get("/api/config").status_code, 401)
            client.headers["Authorization"] = "Bearer test-only"
            self.assertEqual(client.get("/api/config").status_code, 200)
            self.assertEqual(
                client.get("/api/config", headers={"sec-fetch-site": "cross-site"}).status_code, 403
            )
            for i in [0, 2]:
                res = client.post("/api/reviews", json=example(i).model_dump())
                self.assertEqual(res.status_code, 202)
                url = "/api/reviews/" + res.json()["id"]
                for _ in range(200):
                    job = client.get(url).json()
                    if job["status"] != "running":
                        break
                    time.sleep(0.02)
                feedback = client.get(url + "/feedback").json()
                self.assertEqual(bool(feedback["findings"]), i == 0)
                self.assertNotIn("attempts", feedback)
            self.assertEqual(len(client.get("/api/reviews").json()), 2)
