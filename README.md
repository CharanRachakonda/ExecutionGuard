# ExecutionGuard · Hosted AI and execution-verified review

ExecutionGuard compares revisions, runs a Red and Blue debate and tests proposed repairs. The verifier releases a finding only after reproducing a regression and replaying the repair. The app supports GitHub and GitLab, manual submissions, hosted model APIs and isolated test runs.

## Monitor GitHub repositories

Open **Repositories** as an admin to register a private GitHub App, select repositories and enable signed PR or push reviews. [Setup, free hosting and encrypted configuration backups](GITHUB_APP.md). Automatic comments are opt-in and every repair commit requires approval.

## Run the full app

On Linux or Windows with WSL2, install Python 3.11 or 3.12, venv, libseccomp2, Node 22, npm and Docker with Linux containers. From this checkout run

```bash
bash start.sh --projects
```

Open [the dashboard](http://127.0.0.1:3000). Select **Projects → Agent example** for multi-file review with hosted AI. Choose **Privacy example** to verify a supplied repair without using model quota. See the [project guide](PROJECTS.md) for six supported languages, test conventions, named accounts, isolated workers, webhooks and CI. Use trusted projects only.

**New review** handles one restricted Python function at a time. For that workflow alone use `bash start.sh` without Docker. On macOS, Windows or Linux you can also [use Docker Compose](ARCHITECTURE.md#run-with-docker-compose). Compose needs a separate project runner for multi-file reviews.

The first launch installs Python packages and builds missing web assets. Press Ctrl+C to stop. Set PORT to change the port. All AI roles use provider APIs. No local model or GPU is required.

### Connect an AI provider

1. Create a key with [Groq](https://console.groq.com/keys), [Google Gemini](https://aistudio.google.com/apikey) or [OpenAI](https://platform.openai.com/api-keys). Check the provider's model availability, billing and usage limits.
2. Select **Connect AI provider** in the dashboard. Pick the provider, enter your key in the password field and keep the suggested model or enter another compatible model ID. The model needs chat completions and JSON object output.
   For Groq, start with `openai/gpt-oss-120b` or try `openai/gpt-oss-20b`. Groq [retired the old Llama 3.3 default](https://console.groq.com/docs/deprecations) on Free and Developer plans. **List Groq models** uses your key to retrieve model IDs without sending code. The list may include models your project cannot use for chat. Choosing an entry updates the Model ID field.
3. Click **Test & connect**. This sends a small synthetic request without your submitted code. It may consume quota. If the provider rejects the request, check the key, model access and remaining quota.
4. Click **Start review** to run the example. Red and Blue debate the change. The test designer proposes checks and the repair role suggests fixes when a failure reproduces. Each uses its own instructions and context with the same hosted model by default. A review can make many billable requests. The selected runner and verifier check the evidence.

**Privacy** — Live reviews send the supplied code, examples, task description and relevant review evidence to your chosen provider. Only submit material you have permission to share. Remove secrets before starting. Use the app on localhost or over trusted HTTPS. The browser passes the key to the review backend in a request header. The app keeps it in memory and excludes it from review history, exports and browser storage. Disconnect in AI settings or reload to clear the tab. Already queued or running jobs retain access until they finish. The recorded example works without a key.

For unattended use, configure a trusted HTTPS endpoint, model and secret through the server environment as described below. Browser connections override these settings for their own jobs. A failed model call never triggers an automatic switch to the rules baseline.

## Python function demo

1. Open **Recorded review** to inspect the saved Qwen2.5-Coder trace from an earlier experiment. Click a claim to filter its discussion. This view loads [a saved run](research/live.json), clearly labeled as recorded.
2. Go back to **New review** and use the preloaded shipping change. Select the team settings for 2–4 debate rounds and 1–5 model repair requests. Click **Start review** to run fresh inference. On the test machine the recorded run took about 101 seconds. Model speed, number of candidates and repairs affect latency.
3. Follow **Live review**. A basket worth 50 without premium membership was charged 5 instead of 0. A separate check requires a premium basket worth 30 to ship free. Reverting the entire change would fail that requirement. The recorded run confirmed one claim, withheld another, and verified the correction on ten checks twice.
4. Inspect the evidence table, the diff, Red and Blue replies, control inputs and revision fingerprints. **Feedback JSON** contains released findings. **Audit JSON** also contains code, failed attempts and model observations. Store it privately.
5. Use **History** to resume viewing recent reviews. The server persists events and audit reports in SQLite. The latest 100 appear in History. Queued server-managed jobs resume after restart. In-progress jobs and queued jobs using a browser key need manual resubmission.

## Review one Python function

Paste two versions of one self-contained function under the same name. Supply a description and one or more JSON argument lists with expected return values. An argument that is itself a list needs an outer list, for example `[[1,2]]`. Booleans are `true` and `false`. Values are compared by JSON representation. The browser normalizes 1.0 to 1. Use a JSON file in the CLI if the difference matters.

- **Preserve** defines a required existing behavior. A claim needs the very same example to pass on the base and fail on the submitted function.
- **New behavior** defines an intentional difference. It must pass after repair. Add positive and negative examples for any defensive requirements.
- **Generate additional examples** asks the test designer for inputs, runs them on the base and uses successful old outputs as inferred expectations. Use this option only where prior behavior is authoritative. It can misclassify intentional changes. Inferred findings are marked. You can remove all manual examples in this mode.
- **Candidate patch** optionally tests your own replacement first. After rejection the repair agent receives recent code, diagnostics and mismatched examples. The verifier rejects a pure rollback and reruns candidates in fresh processes.

A submission supports up to 24 checks, 8 additional controls and 4 distinct candidate claims. The repair covers all reproduced claims for one function together. It must satisfy the entire frozen suite. Passing tests cannot guarantee correctness on other inputs.

The runner supports plain positional Python functions, conditionals, loops, comprehensions, JSON values and selected built-ins and string/list methods. See [the exact allowed syntax](guard/worker.py). Remove annotations, decorators, imports and defaults. For classes, imports and multi-file builds, switch to [Projects](PROJECTS.md). This is defensive regression review. It does not perform automated vulnerability discovery or exploit generation.

## Repository and pipeline integration

Choose **Import from repository**, a GitHub.com or GitLab.com repository, a PR or MR number or full commit SHA, and a Python file path. **Find changed functions** lists changed top-level functions common to both versions. Pick one and import. A commit uses its first parent. GitHub uses the PR's reported base and head tips. GitLab uses the reported diff base and head. Check the intended revisions, especially for diverged branches. Renames, unsupported functions, missing parents and inaccessible fork commits may prevent import.

The default integration is read-only. To allow publication, configure the exact destination and a separate write credential. The UI asks for confirmation. The CLI requires the explicit --publish option. The service reloads both revisions before sending a verified diff and evidence. Stale or locally edited code is ineligible. PR and MR comments are supported. No merges are performed. Check the provider after an ambiguous response before resubmitting.

| Environment variable | Purpose |
|---|---|
| EG_TOKEN | Admin token. Configure this or EG_USERS outside loopback. Stored in tab session storage after sign-in. |
| EG_USERS | Optional path to the [named account file](PROJECTS.md#accounts-and-execution-services) |
| EG_PROJECT_RUNNER_URL | Full private HTTPS URL ending in /project. Requires EG_RUNNER_KEY. |
| EG_AUTOREVIEW | Exact [webhook repository settings](PROJECTS.md#event-driven-reviews) |
| EG_DB | SQLite path, default reviews.sqlite |
| EG_MODEL_URL, EG_MODEL, EG_MODEL_KEY | Full chat completions URL, model ID and optional key |
| EG_RED_MODEL, EG_BLUE_MODEL, EG_TESTS_MODEL, EG_REPAIR_MODEL | Optional per-role IDs at the same endpoint. Roles use separate prompts and context. The default shares one model. |
| EG_FORMAT | Set to schema for JSON Schema support. Otherwise server requests use JSON object mode. The dashboard uses strict schemas for Groq GPT-OSS 20B and 120B. |
| EG_REPOS | Comma-separated read allowlist such as github/owner/project,gitlab/group/project |
| EG_GITHUB_TOKEN, EG_GITLAB_TOKEN | Read credentials scoped to the allowlist. Otherwise imports are anonymous. |
| EG_PUBLISH_REPOS | Separate write allowlist in the same format |
| EG_GITHUB_WRITE_TOKEN, EG_GITLAB_WRITE_TOKEN | Optional comment credentials. Keep these out of test code and JSON. |
| EG_RUNNER_URL, EG_RUNNER_KEY | Optional separate trusted execution endpoint ending in /execute and its bearer secret |

Native mode inherits environment variables from the shell. Compose reads .env. The CLI and experiments run independently from the browser. After the first launch, use a second Bash terminal in the project directory. For example, to use Groq run

```bash
source .venv/bin/activate
export EG_MODEL_URL=https://api.groq.com/openai/v1/chat/completions
export EG_MODEL=openai/gpt-oss-120b
read -rsp 'Groq API key ' EG_MODEL_KEY
echo
export EG_MODEL_KEY
python -m guard.cli examples/0-shipping.json --audit private-run.json
# Check the review exit code before clearing the key
echo "$?"
unset EG_MODEL_KEY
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

[GitHub Actions](.github/workflows/review.yml) can run an on-demand review using a trusted JSON file in contracts/, projects/ or examples/ on the default branch. Set model and repository settings in Actions variables and credentials in Actions secrets. Do not pass secrets to untrusted branches. The workflow publishes only when explicitly requested. The [test workflow](.github/workflows/test.yml) runs the build and automated tests.

## Deployment and research

- [Architecture and deployment guide](ARCHITECTURE.md) maps the implementation to the five UML diagrams and covers Docker Compose and the optional serverless entry point.
- [Publication assessment](research/RESEARCH.md) covers the research question and threats to validity.
- [HumanEval mutation pilot](research/external-summary.json) measures how requiring a repair affects recall on 152 synthetic changes with a rules baseline.
- [Recorded model comparison](research/comparison.json) contains five decisions on two synthetic changes. [Separate rules baseline](research/results.json) contains sixteen. Neither establishes real-world accuracy.
- Run `python -m research.compare --output comparison.json` with model settings to run all 16 cases. This can take a long time and use a paid provider. Use `--dataset research/smoke.json` to reproduce the two-case pilot. Run `python -m research.benchmark` for the deterministic baseline. The standalone rules baseline is reserved for experiments.
- From the activated environment run `python -m unittest discover -s tests -v`. Rebuild the interface with Node 22 using `cd web && npm ci && npm run build`. The launcher rebuilds if web/dist is absent.
