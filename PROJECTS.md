# Review a project

Use this workflow for trusted, self-contained modules with imports and executable tests. Model requests go to your chosen provider. No local model or GPU is required. Start with a repository that you have permission to send to that provider.

## Start and check a repair

Use Linux or WSL2 with Python 3.11 or 3.12, venv, libseccomp2, Node 22, npm and a working Docker engine with Linux containers. Run from the repository root.

```bash
bash start.sh --projects
```

The script installs the service, builds the dashboard if missing, builds the [project image](Dockerfile.projects) and starts [Projects](http://127.0.0.1:3000/#projects). The first build downloads compilers. No package install runs during review. After a frontend update run `(cd web && npm ci && npm run build)` to refresh existing assets.

1. Choose **Privacy example** then **Run project**. The [example](projects/directory.json) calls a second Python module from a class. Another viewer should see “hidden” and the owner should see a lowercase address. Inspect the failed privacy check, preserved owner behavior and replayed patch. This path uses a supplied repair and makes no provider requests.
2. Choose **Agent example** for the same task with an empty Repair tab and test generation enabled. Connect a hosted provider using [AI settings](README.md#connect-an-ai-provider) and start the project. This may incur charges. The result depends on the provider and may be withheld. Open History to inspect the transcript, logs and attempts.
3. For your own project, import a change or use **New project**. Set a concise task, select a language and add the original source files to **Base**. Copy missing files to **Proposed** and edit the change. Include all required local dependencies.
4. Add **Preserve** tests that must pass on the base. Mark existing privacy or access requirements as **Policy** to identify those checks in the report. Add **New behavior** tests for intended differences. Optional generated tests infer old behavior and can encode invalid assumptions. Inspect them. Each file executes independently with the source files.
5. In **Agent debate & repair**, Red and Blue exchange 2–4 rounds over one project change. Withdrawal or consistent refutation withholds the claim. With generation enabled the test designer uses the debate to write one test. The suite is frozen before execution. A supplied repair runs first if present. The repair agent gets diagnostics and up to 1–5 requests to replace existing source files. **Run supplied tests & repair** skips model calls.
6. A preservation failure must reproduce on the same proposal after passing on the base. A failed build is identified separately in the evidence. A candidate must differ from both revisions, pass the full suite and pass fresh replay. A failing base, unstable results or unavailable runner cannot establish a verified fix. Passing a finite suite cannot prove general correctness.

The CLI uses the same review logic. After the image build, run the following from the root. Exit 1 is expected for this example because it reports a verified finding. Exit 0 means withheld. Exit 2 covers unresolved or inconclusive results. Check for valid JSON and handle process errors separately.

```bash
EG_PROJECT_DOCKER=1 .venv/bin/python -m guard.cli projects/directory.json --audit private-run.json
```

## Supported projects

| Language ID | How to write tests |
|---|---|
| python | Python 3.12 standard library and unittest.TestCase. Classes, recursion and local modules are supported. |
| javascript | Node 22 and node:test with .js, .mjs or .cjs modules |
| typescript | Node 22 and node:test with erasable types and explicit module extensions. No static type check. |
| java | JDK 17. A default-package class matching the test filename with main and assertions enabled. |
| c | C11 with gcc. Supply one test main returning zero on success. |
| cpp | C++17 with g++. Supply one test main returning zero on success. |

See [runnable language examples](tests/test_languages.py). The runner has no project package manager, network, test database or external service. Include only one language per submission. Each revision including tests allows 48 files and 65,000 UTF-8 bytes, with a 16,000 character maximum per file. The full serialized project limit is 180,000 bytes. Provide up to 12 preservation files and six new behavior files. The model can return up to six edits per request with an 8,000-character limit per replacement. Context and quota limits may be lower.

## Import a repository change

The import form accepts a GitHub.com or GitLab.com repository, PR or MR number or full commit SHA, language and optional subdirectory. Read credentials require an exact match in EG_REPOS. A commit uses its first parent. GitHub PRs use the reported base tip and head. GitLab uses the reported diff base and head. Verify both pins before submitting. A large repository tree can exceed provider limits even if the folder is small.

The importer selects matching source files under the folder and skips common dependencies and build outputs. Test files can be named `test` with a source extension. Other test basenames start with `test_` or `Test` followed by a capital, or end in `_test`, `Test`, `.test` or `.spec` before the extension. Existing tests come from the base, including when the proposal edits or deletes them. Newly added test paths become new behavior checks. Check the classification manually. Editing an imported snapshot prevents publication if it differs from the repository.

For API clients, POST the following example to `/api/project-import`. Add `"mode":"model"` to the returned snapshot and POST it to `/api/projects`. Use JSON, a workspace bearer token and server model settings. Poll `/api/reviews/{id}` for progress. The CLI also accepts an object with `kind` set to `project` and the import object under `source`.

```json
{"provider":"github","repo":"team/example","ref":"12","language":"python","directory":"src"}
```

## Accounts and execution services

Issue named credentials from a private shell after installing the service. Each invocation prints one new sign-in token. Store it privately and deliver it securely to that person. EG_USERS points to a file of token digests. Remove an entry to revoke access. Preserve unique names because they identify historical jobs.

```bash
.venv/bin/python -m guard.access users.json alice reviewer
.venv/bin/python -m guard.access users.json bob auditor
.venv/bin/python -m guard.access users.json charan admin
export EG_USERS="$PWD/users.json"
bash start.sh --projects
```

Reviewers can import with workspace read permissions, use server model quota, submit and inspect their own jobs. Auditors read all reviews. Admins can also publish verified model results to configured PRs and MRs after confirmation. EG_TOKEN grants admin access independently. Without either setting only loopback access is available. Open **Review guide** to see your role and sign out. A browser provider key lasts for that tab session until disconnect or reload. Keep audits, SQLite, access files and logs private.

For an independent runner, install requirements and Docker on a dedicated Linux worker, build the image and run the following with EG_RUNNER_KEY set to a separate random service credential.

```bash
docker build -f Dockerfile.projects -t executionguard-projects:1 .
EG_PROJECT_DOCKER=1 .venv/bin/python -m uvicorn guard.runner:app --host 127.0.0.1 --port 9050 --no-proxy-headers
```

Configure a private, authenticated HTTPS proxy to the worker. Set EG_PROJECT_RUNNER_URL to the full URL ending in `/project` and EG_RUNNER_KEY to the same value on the review service. The worker also supports `/execute` for function reviews. Remote execution takes precedence. Keep the Docker socket off web containers. Standard Compose requires a separately configured worker for Projects.

Use trusted changes only. Docker requests offline, non-root containers with temporary storage, no host mounts, dropped capabilities and CPU, process, memory and wall-clock limits. Verify cgroup support on the host. Code runs alongside its tests and could interfere with the harness. Treat model-generated code and captured output with caution. Use separate disposable hosts for higher-risk workloads. Do not expose a public execution endpoint.

## Event-driven reviews

For GitHub, use the [Repositories dashboard and private App](GITHUB_APP.md) for per-repository controls and optional verified comments. The following environment-only integration is also supported.

Enable only on trusted repositories. Webhooks use the server's read credentials and model quota. Set EG_REPOS, a project runner and the model settings in the [README](README.md). Configure only the provider you use.

- GitHub sends JSON pull request events to `/hooks/github`. Configure the same strong secret in GitHub and EG_GITHUB_WEBHOOK_SECRET. The service checks the SHA-256 HMAC over the original body.
- GitLab sends merge request events to `/hooks/gitlab`. Configure EG_GITLAB_WEBHOOK_SECRET as the secret token. Require HTTPS for both endpoints.

Set EG_AUTOREVIEW to an exact repository map. Use relative paths for policy tests. Set mode to verify for test-only operation with existing tests. Enable generation for model jobs without preservation tests.

```json
{"github/team/example":{"language":"python","directory":"src","mode":"model","generate":false,"policies":["test_visibility.py"]}}
```

The service ignores drafts, forks and unconfigured repositories, deduplicates matching events by source and head, and checks the current head before review. Admins and auditors can inspect webhook jobs in History. No comments are automatic. Review server settings and rerun manually if an event fails.

[GitHub Actions](.github/workflows/project.yml) supports same-repository PRs with the trusted review service in the base branch. Set the repository variable EG_PROJECT_LANGUAGE and optionally EG_PROJECT_PATH. The job uses existing tests and no model key. A reproduced failure without a patch returns unresolved and fails CI. [GitLab CI](.gitlab-ci.yml) is for trusted protected same-project MR pipelines with the service code, EG_PROJECT_LANGUAGE, optional EG_PROJECT_PATH, EG_REPOS, a scoped EG_GITLAB_TOKEN and private project runner settings. Restrict all credentials to trusted workflows. Both jobs retain a feedback artifact for seven days when produced. Configure these integrations separately from the standard build tests.
