# ExecutionGuard 2

A model-driven review service for functional regressions in Python. Red and Blue exchange claims and challenges over several rounds. Each candidate has its own test, conversation and decision. A separate verifier releases only reproduced failures with a repair that survives replay.

## Run the full app

On **Linux x86-64 or Windows with WSL2**, use an up-to-date Ubuntu or Debian installation with Python 3.11 or 3.12, venv, libseccomp2 and libcurl.so.4. The ZIP includes the built web interface. Allow about 2 GB of free disk space and several GB of RAM. Open a terminal in the extracted folder and run

```bash
bash start.sh
```

Open [ExecutionGuard](http://127.0.0.1:3000). The first launch installs Python dependencies and downloads about 1 GB for a real language model and its runtime. It checks both SHA-256 digests. The files are cached under ~/.cache/executionguard. There is no paid API requirement. Set EG_CACHE to change the cache directory. Press Ctrl+C to stop. PORT defaults to 3000, EG_MODEL_PORT to 8797 and EG_THREADS to 2.

The default engine is [Qwen2.5-Coder 1.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct), using [Q4_K_M weights](https://huggingface.co/bartowski/Qwen2.5-Coder-1.5B-Instruct-GGUF) and [llama.cpp b6500](https://github.com/ggml-org/llama.cpp/releases/tag/b6500). The weights and executable are fetched from their distributors. The small model can repeat an objection or misread a condition. Its statements are hypotheses. The verifier runs the actual Python code.

For a stronger model or different hardware, set EG_MODEL and EG_MODEL_URL before launching. Both are required for an external endpoint. The startup script skips the bundled inference setup in this case. The server must support OpenAI-compatible chat completions and JSON output. Set EG_MODEL_KEY if required. Only send code to an approved provider. Any inference charges are provider-dependent. No automatic switch to rules occurs if a model fails.

## Two-minute demo

1. Open **Recorded review** to inspect the included real trace immediately. Click a claim to filter its discussion. This view loads [a saved run](research/live.json), clearly labeled as recorded.
2. Go back to **New review** and use the preloaded shipping change. Select the team settings for 2–4 debate rounds and 1–5 model repair requests. Click **Start review** to run fresh inference. On the test machine the recorded run took about 101 seconds. Model speed, number of candidates and repairs affect latency.
3. Follow **Live review**. A basket worth 50 without premium membership was charged 5 instead of 0. A separate check requires a premium basket worth 30 to ship free. Reverting the entire change would fail that requirement. The recorded run confirmed one claim, withheld another, and verified the correction on ten checks twice.
4. Inspect the evidence table, the diff, Red and Blue replies, control inputs and revision fingerprints. **Feedback JSON** contains released findings. **Audit JSON** also contains code, failed attempts and model observations. Store it privately.
5. Use **History** to resume viewing recent reviews. The server persists events and audit reports in SQLite. The latest 100 appear in History. A restarted service marks interrupted jobs as errors. Resubmit them from the editor.

## Review your code

Paste two versions of one self-contained function under the same name. Supply a description and one or more JSON argument lists with expected return values. An argument that is itself a list needs an outer list, for example `[[1,2]]`. Booleans are `true` and `false`. Values are compared by JSON representation. The browser normalizes 1.0 to 1. Use a JSON file in the CLI if the difference matters.

- **Preserve** defines a required existing behavior. A claim needs the very same example to pass on the base and fail on the submitted function.
- **New behavior** defines an intentional difference. It must pass after repair. Add positive and negative examples for any defensive requirements.
- **Generate additional examples** asks the test designer for inputs, runs them on the base and uses successful old outputs as inferred expectations. Use this option only where prior behavior is authoritative. It can misclassify intentional changes. Inferred findings are marked. You can remove all manual examples in this mode.
- **Candidate patch** optionally tests your own replacement first. After rejection the repair agent receives recent code, diagnostics and mismatched examples. The verifier rejects a pure rollback and reruns candidates in fresh processes.

A submission supports up to 24 checks, 8 additional controls and 4 distinct candidate claims. The repair covers all reproduced claims for one function together. It must satisfy the entire frozen suite. Passing tests cannot guarantee correctness on other inputs.

The runner supports plain positional Python functions, conditionals, loops, comprehensions, JSON values and selected built-ins and string/list methods. See [the exact allowed syntax](guard/worker.py). Remove annotations, decorators, imports and defaults. Classes, arbitrary packages, side-effect assertions and whole-project builds are outside this version. This is defensive regression review. It does not perform automated vulnerability discovery or exploit generation.

## Repository and pipeline integration

Choose **Import from repository**, a GitHub.com or GitLab.com repository, a PR or MR number or full commit SHA, and a Python file path. **Find changed functions** lists changed top-level functions common to both versions. Pick one and import. A commit uses its first parent. GitHub uses the PR's reported base and head tips. GitLab uses the reported diff base and head. Check the intended revisions, especially for diverged branches. Renames, unsupported functions, missing parents and inaccessible fork commits may prevent import.

The default integration is read-only. To allow publication, configure the exact destination and a separate write credential. The UI asks for confirmation. The CLI requires the explicit --publish option. The service reloads both revisions before sending a verified diff and evidence. Stale or locally edited code is ineligible. PR and MR comments are supported. No merges are performed. Check the provider after an ambiguous response before resubmitting.

| Environment variable | Purpose |
|---|---|
| EG_TOKEN | Workspace password. Required outside loopback. Stored in the browser tab's session storage after sign-in. |
| EG_DB | SQLite path, default reviews.sqlite |
| EG_MODEL_URL, EG_MODEL, EG_MODEL_KEY | Full chat completions URL, model ID and optional key |
| EG_RED_MODEL, EG_BLUE_MODEL, EG_TESTS_MODEL, EG_REPAIR_MODEL | Optional per-role IDs at the same endpoint. Roles use separate prompts and context. The default shares one model. |
| EG_FORMAT | Set to schema for JSON Schema support. Otherwise uses JSON object mode. |
| EG_REPOS | Comma-separated read allowlist such as github/owner/project,gitlab/group/project |
| EG_GITHUB_TOKEN, EG_GITLAB_TOKEN | Read credentials scoped to the allowlist. Otherwise imports are anonymous. |
| EG_PUBLISH_REPOS | Separate write allowlist in the same format |
| EG_GITHUB_WRITE_TOKEN, EG_GITLAB_WRITE_TOKEN | Optional comment credentials. Keep these out of test code and JSON. |
| EG_RUNNER_URL, EG_RUNNER_KEY | Optional separate trusted execution endpoint ending in /execute and its bearer secret |

Native mode inherits environment variables from the shell. Compose reads .env. With the default native server running, open a second terminal in the project directory to run the CLI or the experiments.

```bash
source .venv/bin/activate
export EG_MODEL_URL=http://127.0.0.1:8797/v1/chat/completions
export EG_MODEL=qwen2.5-coder EG_FORMAT=schema
python -m guard.cli examples/0-shipping.json --audit private-run.json
```

Exit 1 indicates a verified finding, 0 a withheld finding, and 2 an unresolved or inconclusive review. Treat unexpected process failures separately from valid JSON. Example repository input follows.

```json
{
  "source": {"provider":"github","repo":"owner/project","ref":"42","path":"pricing.py","target":"shipping_fee"},
  "checks":[
    {"args":[50,false],"expected":0},
    {"args":[30,false],"expected":5},
    {"args":[30,true],"expected":0,"kind":"intent"}
  ]
}
```

[GitHub Actions](.github/workflows/review.yml) can run an on-demand review using a trusted JSON file in contracts/ or examples/ on the default branch. Set model and repository settings in Actions variables and credentials in Actions secrets. Do not pass secrets to untrusted branches. The workflow publishes only when explicitly requested. The [test workflow](.github/workflows/test.yml) runs the build and automated tests.

## Deployment and research

- [Architecture and deployment guide](ARCHITECTURE.md) maps the implementation to the five UML diagrams and covers Docker Compose and the optional serverless entry point.
- [Publication assessment](research/RESEARCH.md) covers the research question and threats to validity.
- [Recorded model comparison](research/comparison.json) contains five decisions on two synthetic changes. [Separate rules baseline](research/results.json) contains sixteen. Neither establishes real-world accuracy.
- Run `python -m research.compare --output comparison.json` with model settings to run all 16 cases. This can take a long time and use a paid provider. Use `--dataset research/smoke.json` to reproduce the two-case pilot. Run `python -m research.benchmark` for the deterministic baseline. The standalone rules baseline is reserved for experiments.
- From the activated environment run `python -m unittest discover -s tests -v`. Rebuild the interface with Node 22 using `cd web && npm ci && npm run build`. The launcher rebuilds if web/dist is absent.
