import os
import unittest

from guard.projects import run_test

CASES = {
    "python": (
        "calc.py",
        "def add(a,b): return a+b",
        "test_calc.py",
        "from calc import add\nimport unittest\nclass TestAdd(unittest.TestCase):\n def test_sum(self): self.assertEqual(add(2,3),5)",
    ),
    "java": (
        "Calc.java",
        "class Calc { static int add(int a,int b){return a+b;} }",
        "CalcTest.java",
        "class CalcTest { public static void main(String[] args){assert Calc.add(2,3)==5;} }",
    ),
    "javascript": (
        "calc.js",
        "exports.add=(a,b)=>a+b",
        "calc.test.js",
        "const {add}=require('./calc');require('node:test')('sum',()=>require('node:assert').equal(add(2,3),5))",
    ),
    "typescript": (
        "calc.mts",
        "export function add(a:number,b:number){return a+b}",
        "calc.test.mts",
        "import {add} from './calc.mts';import test from 'node:test';import assert from 'node:assert';test('sum',()=>assert.equal(add(2,3),5))",
    ),
    "cpp": (
        "calc.cpp",
        "int add(int a,int b){return a+b;}",
        "test.cpp",
        "int add(int,int);int main(){return add(2,3)!=5;}",
    ),
    "c": (
        "calc.c",
        "int add(int a,int b){return a+b;}",
        "test.c",
        "int add(int,int);int main(){return add(2,3)!=5;}",
    ),
}


@unittest.skipUnless(os.getenv("EG_INTEGRATION") == "1", "requires isolated Docker project image")
class LanguageTests(unittest.TestCase):
    def test_images(self):
        for lang, (src, code, name, test) in CASES.items():
            for op, status in [("+", "pass"), ("-", "failed")]:
                with self.subTest(language=lang, status=status):
                    row = run_test(lang, {src: code.replace("+", op)}, name, test)
                    self.assertEqual(row["status"], status, row)

    def test_multifile_debate_repair(self):
        from pathlib import Path
        from unittest.mock import patch

        from guard.project_review import project_review
        from guard.projects import Project

        project = Project.model_validate_json(Path("projects/directory.json").read_text())
        edit = project.patch["visibility.py"]
        project.mode = "model"
        project.patch = {}
        replies = [
            {"decision": x, "observation": "Measured on a synthetic account."}
            for x in ("defend", "disputed", "defend", "support")
        ]
        replies.extend(
            [
                {"edits": [{"path": "visibility.py", "code": "def invalid("}]},
                {"edits": [{"path": "visibility.py", "code": edit}]},
            ]
        )
        with patch("guard.model.Agent.ask", side_effect=replies) as ask:
            report = project_review(project)
        self.assertEqual(report["status"], "verified", report["reason"])
        self.assertEqual(
            report["attempts"][0]["run"]["results"]["test_visibility.py"]["status"], "build_failed"
        )
        self.assertIn("SyntaxError", str(ask.call_args.args[1]["previous"]))
        self.assertTrue(report["attempts"][-1]["run"]["replay"])

    def test_empty_suite_cannot_pass(self):
        row = run_test("python", {"a.py": "x=2"}, "test_empty.py", "import unittest")
        self.assertNotEqual(row["status"], "pass")
