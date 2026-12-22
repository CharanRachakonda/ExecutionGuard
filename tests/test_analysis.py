import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from guard.serverless import queue_handler
from research.analysis import summary
from research.humaneval import literal_checks


class EvidenceTests(unittest.TestCase):
    def test_external_results(self):
        result = json.loads(Path("research/external-pilot.json").read_text())
        self.assertEqual(
            summary(result), json.loads(Path("research/external-summary.json").read_text())
        )
        self.assertEqual(len(result["rows"]), 2 * result["eligible_tasks"])
        self.assertEqual(result["source_tasks"], 164)
        self.assertEqual(summary(result)["suppressed"], 30)

    def test_matched_comparison(self):
        pilot = json.loads(Path("research/comparison.json").read_text())
        with self.assertRaises(ValueError):
            summary(pilot, {"missing": True})
        matched = {r["trace"]["input_hash"]: False for r in pilot["rows"]}
        analysis = summary(pilot, matched)
        self.assertEqual(analysis["metrics"]["reference"]["fn"], 1)
        self.assertIsNone(analysis["estimated_inference_usd"])
        self.assertEqual(len(analysis["comparisons"]), 2)

    def test_literal_only(self):
        self.assertEqual(
            literal_checks("assert candidate(2) == 4\nassert candidate(unknown()) == 7"),
            [{"args": [2], "expected": 4}],
        )

    def test_queue_archives_verified_envelope(self):
        sdk = Mock()
        event = {"Records": [{"messageId": "request", "body": json.dumps({"data": 1})}]}
        output = {"findings": [], "status": "withheld"}
        with (
            patch.dict(sys.modules, boto3=sdk),
            patch.dict(os.environ, EG_RESULTS_BUCKET="test"),
            patch("guard.serverless.handler", return_value=output),
        ):
            queue_handler(event, None)
        params = sdk.client.return_value.put_object.call_args.kwargs
        self.assertEqual(params["Key"], "verified/request.json")
        self.assertEqual(json.loads(params["Body"]), output)
        self.assertEqual(params["ServerSideEncryption"], "AES256")
