import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from guard import api
from guard.providers import PROVIDERS


def headers(name):
    return {
        "X-EG-Provider": name,
        "X-EG-Model": PROVIDERS[name][2],
        "X-EG-Key": "fake-for-test-" + name,
    }


def answer(url, data):
    return httpx.Response(
        200,
        request=httpx.Request("POST", url),
        json={"choices": [{"message": {"content": json.dumps(data)}}]},
    )


class ProviderTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.db = Path(directory) / "test.sqlite"
        self.enterContext(patch.object(api, "DB", str(self.db)))
        self.enterContext(patch.dict(os.environ, EG_TOKEN="", EG_MODEL="", EG_MODEL_URL=""))
        self.client = self.enterContext(TestClient(api.app))
        self.data = json.loads(Path("examples/0-shipping.json").read_text())

    def test_providers(self):
        self.assertFalse(self.client.get("/api/config").json()["model"])
        for name, (_, url, model, _) in PROVIDERS.items():
            with patch(
                "guard.model.httpx.post", return_value=answer(url, {"status": "ready"})
            ) as post:
                response = self.client.post("/api/provider/check", json={}, headers=headers(name))
                self.assertEqual(response.json(), {"ok": True})
                self.assertEqual(post.call_args.args, (url,))
                self.assertEqual(
                    post.call_args.kwargs["headers"],
                    {"Authorization": "Bearer fake-for-test-" + name},
                )
                self.assertEqual(post.call_args.kwargs["json"]["model"], model)
                self.assertNotIn("shipping_fee", str(post.call_args.kwargs["json"]))
                self.assertNotIn("fake-for-test", response.text)

    def test_groq_chat_options(self):
        groq = self.client.get("/api/config").json()["providers"][0]
        self.assertEqual(groq["model"], "openai/gpt-oss-120b")
        for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "custom-id"):
            with patch(
                "guard.model.httpx.post",
                return_value=answer(PROVIDERS["groq"][1], {"status": "ready"}),
            ) as post:
                res = self.client.post(
                    "/api/provider/check", json={}, headers=headers("groq") | {"X-EG-Model": model}
                )
            self.assertEqual(res.json(), {"ok": True})
            request = post.call_args.kwargs["json"]
            self.assertEqual(request["model"], model)
            if model == "custom-id":
                self.assertNotIn("reasoning_effort", request)
                self.assertEqual(request["response_format"]["type"], "json_object")
            else:
                self.assertEqual(request["reasoning_effort"], "low")
                self.assertTrue(request["response_format"]["json_schema"]["strict"])
                self.assertNotIn("max_tokens", request)
                self.assertGreater(request["max_completion_tokens"], 420)

    def test_groq_model_list(self):
        url = "https://api.groq.com/openai/v1/models"
        rows = [
            {"id": "other/chat"},
            {"id": "old", "active": False},
            {"id": "openai/gpt-oss-20b", "active": True},
            {"id": "openai/gpt-oss-120b"},
            {"id": "whisper-large-v3"},
            {"id": "other/chat"},
            {"id": "<html>"},
            {"id": "fake-for-test-groq"},
            None,
        ]
        result = httpx.Response(200, request=httpx.Request("GET", url), json={"data": rows})
        with (
            patch("guard.providers.httpx.get", return_value=result) as get,
            patch("guard.model.httpx.post") as chat,
        ):
            for h in ({}, headers("gemini"), headers("openai")):
                self.assertEqual(
                    self.client.post("/api/provider/models", json={}, headers=h).status_code, 422
                )
            get.assert_not_called()
            r = self.client.post("/api/provider/models", json={}, headers=headers("groq"))
            get.assert_called_once_with(
                url,
                headers={"Authorization": "Bearer fake-for-test-groq"},
                timeout=12,
                follow_redirects=False,
            )
            chat.assert_not_called()
        self.assertEqual(
            r.json()["models"], ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "other/chat"]
        )
        self.assertNotIn(b"fake-for-test", self.db.read_bytes())

    def test_groq_model_list_errors_are_private(self):
        for status in (200, 302, 401, 403, 429, 500):
            result = httpx.Response(
                status,
                request=httpx.Request("GET", "https://api.groq.com/openai/v1/models"),
                text="private page fake-for-test-groq",
            )
            with patch("guard.providers.httpx.get", return_value=result):
                r = self.client.post("/api/provider/models", json={}, headers=headers("groq"))
            self.assertEqual(r.status_code, 422)
            self.assertNotIn("private page", r.text)
            self.assertNotIn("fake-for-test", r.text)

    def test_retired_model_suggests_replacement_without_switching(self):
        for status, code in ((404, "model_not_found"), (400, "model_decommissioned")):
            result = httpx.Response(
                status,
                request=httpx.Request("POST", PROVIDERS["groq"][1]),
                json={"error": {"code": code, "message": "private page"}},
            )
            with patch("guard.model.httpx.post", return_value=result) as post:
                r = self.client.post(
                    "/api/provider/check",
                    json={},
                    headers=headers("groq") | {"X-EG-Model": "llama-3.3-70b-versatile"},
                )
            post.assert_called_once()
            self.assertEqual(r.status_code, 422)
            self.assertIn("openai/gpt-oss-120b", r.text)
            self.assertNotIn("private page", r.text)

    def test_fail_closed(self):
        with patch("guard.model.httpx.post") as post:
            self.assertEqual(self.client.post("/api/reviews", json=self.data).status_code, 422)
            for invalid in [{"X-EG-Provider": "unknown"}, {"X-EG-Key": ""}, {"X-EG-Model": ""}]:
                r = self.client.post(
                    "/api/provider/check", json={}, headers=headers("groq") | invalid
                )
                self.assertEqual(r.status_code, 422)
                self.assertNotIn("fake-for-test", r.text)
            post.assert_not_called()

    def test_provider_error_redacted(self):
        for status in (401, 429):
            res = httpx.Response(
                status,
                request=httpx.Request("POST", PROVIDERS["openai"][1]),
                text="fake-for-test-openai",
            )
            with patch("guard.model.httpx.post", return_value=res):
                r = self.client.post("/api/provider/check", json={}, headers=headers("openai"))
                self.assertEqual(r.status_code, 422)
                self.assertIn(str(status), r.text)
                self.assertNotIn("fake-for-test", r.text)

    def test_provider_html_is_redacted_without_retry(self):
        url = PROVIDERS["groq"][1]
        for status in (200, 502):
            response = httpx.Response(
                status,
                request=httpx.Request("POST", url),
                text="<!DOCTYPE html><body>private gateway page</body>",
                headers={"Content-Type": "text/html"},
            )
            with patch("guard.model.httpx.post", return_value=response) as post:
                result = self.client.post("/api/provider/check", json={}, headers=headers("groq"))
            post.assert_called_once()
            self.assertEqual(result.status_code, 422)
            self.assertTrue(result.json()["detail"])
            self.assertNotIn("private gateway page", result.text)
            self.assertNotIn("fake-for-test", result.text)

    def test_hosted_debate_and_execution(self):
        _, url, model, _ = PROVIDERS["openai"]
        replies = [
            {"claims": [{"test": "T1", "claim": "Threshold skipped."}]},
            {"observation": "Does premium status cover it?", "decision": "disputed"},
            {"observation": "T1 is non-premium.", "decision": "defend"},
            {"observation": "The threshold is excluded.", "decision": "support"},
            {"cases": "[[51,false],[49,false]]"},
            {"code": self.data["head"].replace("> 50", ">= 50")},
        ]
        with patch("guard.model.httpx.post", side_effect=[answer(url, r) for r in replies]) as post:
            resp = self.client.post("/api/reviews", json=self.data, headers=headers("openai"))
            self.assertEqual(resp.status_code, 202)
            for _ in range(250):
                result = self.client.get("/api/reviews/" + resp.json()["id"]).json()
                if result["status"] != "running":
                    break
                time.sleep(0.04)
        self.assertEqual(result["status"], "verified", result["stage"])
        report = result["report"]
        self.assertEqual(report["provider"], "openai")
        self.assertEqual(
            [u["role"] for u in report["usage"]], ["red", "blue", "red", "blue", "tests", "repair"]
        )
        self.assertEqual(post.call_count, len(replies))
        for call in post.call_args_list:
            self.assertEqual(call.args, (url,))
            self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer fake-for-test-openai")
            self.assertEqual(call.kwargs["json"]["model"], model)
            self.assertNotIn("fake-for-test", str(call.kwargs["json"]))
        self.assertIn("Does premium status cover it?", str(post.call_args_list[2].kwargs["json"]))
        self.assertNotIn("fake-for-test", json.dumps(result))
        self.assertNotIn(b"fake-for-test", self.db.read_bytes())

    def test_concurrent_reviews_keep_keys_separate(self):
        barrier = Barrier(2)

        def mock(url, headers, timeout, json):
            name = headers["Authorization"].split("-")[-1]
            self.assertEqual(url, PROVIDERS[name][1])
            self.assertEqual(json["model"], PROVIDERS[name][2])
            barrier.wait(timeout=5)
            return answer(url, {"claims": []})

        with patch("guard.model.httpx.post", side_effect=mock):
            ids = {
                p: self.client.post("/api/reviews", json=self.data, headers=headers(p)).json()["id"]
                for p in ("groq", "gemini")
            }
            for p, job in ids.items():
                for _ in range(100):
                    result = self.client.get("/api/reviews/" + job).json()
                    if result["status"] != "running":
                        break
                    time.sleep(0.02)
                self.assertEqual(result["status"], "withheld")
                self.assertEqual(result["report"]["provider"], p)
                self.assertNotIn("fake-for-test", json.dumps(result))
        self.assertNotIn(b"fake-for-test", self.db.read_bytes())
        self.assertFalse(self.client.get("/api/config").json()["model"])
