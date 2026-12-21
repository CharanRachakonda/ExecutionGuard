# ExecutionGuard

Review an edit to a self-contained Python function, reproduce a regression against explicit expectations and inspect a tested repair. The local reviewer uses deterministic rules. Optional model mode adds proposer, challenger, test designer and repair calls to a configured API.

**Start with the preloaded shipping example.** Click **Run review**. A non-premium basket of exactly 50 should qualify for free shipping. The submitted comparison charges 5. The first repair restores the threshold but drops the new premium benefit. The test for new behavior rejects that attempt. The next repair preserves both rules. Expand the private audit trail to see the rejected revision.

See [the publication assessment and pilot](research/RESEARCH.md), [raw measurements](research/results.json) and [example input](examples/0-shipping.json).

## Start locally

### Linux or Windows with WSL2

Use Python 3.11 or 3.12 with venv, pip and libseccomp2. On Ubuntu, the packages are python3, python3-venv and libseccomp2. The ZIP includes a compiled React client so Node is optional. From the extracted project directory run

```bash
bash start.sh
```

Open [localhost on port 3000](http://127.0.0.1:3000). The first launch downloads Python dependencies and creates a project-local virtual environment. Later launches can run offline. Set PORT to change the port. Press Ctrl+C to stop. The default is one local user on loopback. Only review code from trusted sources in this prototype.

### Docker Desktop or Docker Compose on Linux

Use Linux containers. In the project directory create a text file named `.env` containing `EG_TOKEN=` followed by a long random password of your choice. This is a local workspace password, separate from any GitHub token. Keep it private.

```bash
docker compose up --build
```

Open the same address and enter that password. Docker builds the frontend from source and stores reviews in a named volume. Stop with `docker compose down`. The app runs without root privileges. Keep the port bound to loopback.

## Run a review

1. Select **Examples** or paste two versions. Use a plain function with the same name on both revisions. A description tells the reviewer what should change.
2. Provide at least two distinct JSON argument lists and expected JSON results. For a function called with one list, enter e.g. `[[2,3]]`. Strings require double quotes. JSON uses `true`, `false` and `null`. Numeric and Boolean types matter, including the distinction between Python integer and float results. The browser normalizes 1.0 to 1. Use the CLI if that distinction matters.
3. Use **Preserve** for existing behavior and **New behavior** for changes that must survive a repair. Include a passing control. Optional **Candidate patch** accepts a full replacement function to try first.
4. Run the review. Inspect the result matrix and diff. **Audit JSON** includes code, failed attempts, generated inputs, timings and fingerprints. **Feedback JSON** contains eligible recommendations. Verify the surrounding application manually before merging.
5. **History** shows the 100 latest runs. **Benchmark** shows the last saved experiment. It never mixes your review history into the research labels.

| Decision | Interpretation |
|---|---|
| Verified | A preserved check passed on base, failed on the change and passed on a revised function. All required examples and retained controls passed on replay. |
| Withheld | No new regression was reproduced by the specified examples. Other inputs could still fail. |
| Inconclusive | Examples conflict, the code cannot be evaluated, replay disagrees or evidence is insufficient. |
| Unresolved | The regression was observed but no acceptable repair was found. |
| Error | The job was interrupted or a service failed. No feedback was issued. |

## Scope and architecture

The React client calls FastAPI. A two-thread queue handles up to ten concurrent or pending reviews. SQLite stores review state, code and evidence. Run a single server process. On restart, interrupted jobs become errors. Edit and resubmit to try again.

- `guard/agents.py` provides local and model-assisted strategies. Local proposals flag text changes. A syntax tree comparison challenges cosmetic changes. Local repair tries restoring lines or blocks and adjusting selected operators and indices. It explores up to six distinct candidates. A whole-function rollback with the original syntax tree is ineligible.
- `guard/review.py` runs all supplied checks even when the challenger disagrees. A model cannot approve a finding. Up to eight nearby inputs can become extra controls when base and proposed revision agree on a return value. Generated disagreements are audit data only. Every repair uses the same expectations. Reproduction and acceptance each require a second independent execution.
- `guard/worker.py` compiles a restricted subset of Python in a fresh Linux subprocess with an empty environment, a system call filter, a 128 MiB address space limit, two CPU seconds and a four-second parent timeout. No project installation, network access or filesystem access is granted to submitted functions. Supported constructs include positional parameters, arithmetic, lists, dictionaries, comparisons, simple loops, list comprehensions and selected built-ins and methods. Imports, annotations, decorators, defaults, classes, arbitrary calls and external dependencies are outside the supported subset. The runner compares JSON outputs, not mutation side effects. Keep the example functions pure.
- `guard/repository.py` reads an individual function from both revisions via GitHub.com or GitLab.com. Select **Import from repository**, enter owner/project, pull or merge request number or a full commit SHA, file path and function name. The function must exist in the same file on both revisions. A commit uses its first parent. A GitHub PR uses the reported base and head tips. GitLab uses the reported diff base and head. Fork permissions, large files and ambiguous histories can prevent import. Check the imported revisions. Editing an imported function changes its content fingerprint. Origin text records provenance, not a signed attestation.
- The app produces UI and CI feedback. It never posts comments, modifies a repository or merges patches. It covers ordinary functional regressions in individual functions. It does not audit complete applications, discover vulnerabilities, run exploit tests or certify security.

This is a single-user college research application. The runner reduces risk, but it has not been independently assessed for hostile submissions. Do not deploy it as a public code execution service. The database and exported audits contain plaintext code. Access to the same workspace grants access to its full history. Do not put secrets into test inputs. The prototype does not provide multi-tenant access controls, cloud hosting or automatic retention management.

## Optional integrations

Set environment variables before launch. For Docker, pass them through Compose. Native launches inherit the shell environment. No remote service is required for the local examples.

| Variable | Purpose |
|---|---|
| EG_TOKEN | Workspace bearer password. Required for access from outside loopback, including Compose networking. |
| EG_DB | Native SQLite path. Defaults to reviews.sqlite in the launch directory. |
| EG_REPOS | Comma-separated repositories allowed to receive server-side read credentials, e.g. github/owner/project,gitlab/group/project |
| EG_GITHUB_TOKEN, EG_GITLAB_TOKEN | Optional read-only credentials for allowed private imports. Public imports use anonymous access by default. |
| EG_MODEL_URL | Full OpenAI-compatible chat completions endpoint supporting JSON object results |
| EG_MODEL | Model identifier at that endpoint |
| EG_MODEL_KEY | Optional bearer credential for the model service |

Only choose **Model-assisted** if authorized to send code, descriptions, tests and repair diagnostics to that provider. Use HTTPS for remote services. Calls can incur charges. Model responses may vary and the provider must support the requested JSON format. Model mode can use deterministic repairs after model attempts. The bundled measurements use no model. Provider and repository paths have automated tests with simulated HTTP responses.

## CLI and CI

From a native installation, run

```bash
source .venv/bin/activate
python -m guard.cli examples/0-shipping.json --audit private-run.json
python -m unittest discover -s tests -v
python -m research.benchmark
```

The first command after activation deliberately exits **1** for a verified regression and emits a JSON recommendation. Exit **0** means no reported regression and **2** means unresolved or inconclusive. Unexpected process errors also fail CI, so check the JSON status. Store audit files privately. The sample workflow builds the client and tests the project on Ubuntu. For repository import through the CLI, replace title, target, base and head with a source object in your JSON file and retain the checks.

```json
{
  "source": {"provider":"github","repo":"owner/project","ref":"42","path":"pricing.py","target":"shipping_fee"},
  "checks":[
    {"args":[50,false],"expected":0},
    {"args":[30,true],"expected":0,"kind":"intent"}
  ]
}
```

To rebuild the frontend, use Node 22 and run `cd web && npm ci && npm run build`. The production server serves web/dist. The ZIP includes font and frontend license notices in THIRD_PARTY.txt.
