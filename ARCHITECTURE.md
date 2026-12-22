# Architecture and deployment

## Mapping to the Stage I diagrams

| Diagram | Implementation | Boundary |
|---|---|---|
| Architecture, Figure 1.1 and Review 2 slides 8–10 | React → FastAPI → orchestrator → Red and Blue → test designer → sandbox → verifier → repair or feedback | Red and Blue evaluate functional behavior and stated expectations. They do not search real repositories for vulnerabilities. |
| Use case, Figure 4.1 | Paste revisions, import from GitHub or GitLab, discover changed functions in one file, view live status, download verified results and optionally publish | One Python function or a selected project subtree with a supported test harness. |
| Sequence, Figure 4.2 | The orchestrator records debates and routes surviving claims to tests. Failed revisions pass diagnostics to the repair role. The verifier freezes the suite before repair. | Function claims share a candidate. Project reviews debate a change as a group and identify failing test files. A failing required check prevents the whole patch from being released. |
| State chart, Figure 4.3 | Submitted → proposed → challenged → testable or withheld → reproduced → repair and replay → verified, unresolved or inconclusive | Delivery is tracked separately. Verified findings can remain private. A provider failure never upgrades a review. |
| Deployment, Figure 4.4 | The review backend calls hosted models over HTTPS. Native launch starts the app and uses isolated Python workers for tests. Compose separates the review service from an execution service without model credentials on an internal network. A private serverless entry point is also included. | SQLite and a bounded thread queue are for one server instance. No cloud account or provider deployment is bundled. |
| Class diagram, Figure 4.5 | Change or Project and a job record represent Review. Orchestrator manages CandidateFinding objects. Review decisions and execution attempts are serialized in guard/review.py and guard/project_review.py. guard/reporting.py handles publication. | The verifier is deterministic Python logic. The implementation uses data classes, functions and structured records instead of duplicating every diagram box as a class. |

## Stage I requirements and evidence

| Requirement | Implementation and check |
|---|---|
| 3.4 intake and coordination | guard/repository.py resolves named changes and reads pinned snapshots. guard/api.py associates imports, job IDs, events, submissions, reports and deliveries in SQLite. guard/hooks.py authenticates optional repository events. |
| 3.4.2 analysis and debate | guard/projects.py extracts Python imports and symbols and reports probable imports for the other languages. Red and Blue exchange explicit replies. Named policy tests cover supplied defensive requirements such as profile visibility. Autonomous vulnerability discovery is outside scope. |
| 3.4.3 generation and repair | guard/project_review.py passes the debate to the optional test designer. The repair role receives failed test details, including diagnostics for earlier edits. [Project tests](tests/test_projects.py) check ordering, withdrawal and replay. |
| 3.4.4 execution | guard/project_worker.py uses fixed language commands in a disposable container. [Docker integration tests](tests/test_languages.py) exercise passing and failing programs in six languages and a failed repair followed by a successful one. |
| 3.4.5 feedback | guard/reporting.py rechecks pinned source and evidence before optional comments. The dashboard and CI separate verified findings from private diagnostics. |
| 3.5 operation | [Project setup](PROJECTS.md) covers roles, private execution, trusted-code limits and automatic triggers. One API process accepts ten outstanding jobs with two active workers. On restart it reschedules queued jobs with server credentials. Interrupted jobs require resubmission. |
| 3.6 measurement | The [evaluation guide](research/RESEARCH.md) links candidate and released metrics, repair holdouts, timing, pricing inputs and paired comparisons. Hosted costs and free-tier feasibility need deployment measurements. |

## Project review sequence

```mermaid
sequenceDiagram
    participant D as Developer or hook
    participant O as Orchestrator
    participant R as Red
    participant B as Blue
    participant T as Test designer
    participant V as Verifier
    participant X as Isolated runner
    participant F as Repair agent
    D->>O: Submit change and expectations
    O->>O: Pin imports and collect structure and diff
    loop Two to four rounds in model mode
        O->>R: Change and debate history
        R->>B: Claim or response via orchestrator
        B->>O: Support, dispute or refute
    end
    break Withdrawal or consistent refutation
        O-->>D: Withhold finding
    end
    opt Generation requested
        O->>T: Change, expectations and debate
        T->>O: Preservation test
    end
    O->>V: Freeze suite
    V->>X: Compare base and proposal and replay failures
    break No stable reproduction
        V-->>D: Withhold or mark inconclusive
    end
    loop Supplied patch then bounded model attempts
        V->>F: Reproduced failure and prior diagnostics
        F->>V: Replacement files
        V->>X: Run full suite and replay passing candidate
        X->>V: Results bound to each revision
    end
    V-->>D: Verified diff or unresolved status
```

A supplied patch skips the repair call for that attempt. Verification-only jobs skip every model step. A project report identifies the failing test file and its measured outcomes. Agent prose stays in the private audit. A test can fail for a different reason from the original hypothesis. Inspect diagnostics before relying on causal interpretations.

## Hosted AI and credentials

The dashboard retrieves model suggestions from /api/config. A connection check calls /api/provider/check with a fixed sample. The optional Groq model lookup at /api/provider/models, the connection check and job submission carry browser provider headers. Listing models never starts a chat or selects an alternative automatically. guard/providers.py maps a supported ID to a fixed HTTPS URL. The application binds one connection to each job during execution and clears the binding on exit. guard/model.py authenticates each role request with the provider. Provider errors are translated into short messages without the upstream body. The SQLite report records provider ID, model IDs and usage when available.

The browser setting is temporary. For a server-managed connection, set EG_MODEL_URL to a trusted chat completions endpoint, EG_MODEL to the default model and EG_MODEL_KEY to the corresponding secret. Optional per-role model settings apply only to server-managed connections. If you deploy behind a reverse proxy, require HTTPS and disable logging of request headers and bodies. Anyone authorized to submit jobs can spend the configured server account's quota.

## How disagreement changes the outcome for function reviews

1. A claim is bound to a preservation example by ID. Red may propose up to four distinct candidates. If checked, the test designer can infer expectations from the old function before proposals.
2. Blue receives the code, focused example and earlier turns for that candidate. Red sees the challenge before responding. A withdrawal stops that claim. If Blue consistently refutes it across all rounds it is withheld. A mixed or disputed result goes to execution. This policy can suppress genuine defects. Review the transcript before relying on a negative result.
3. Each surviving claim receives model-proposed control inputs. The service deduplicates them and adds nearby values. Only inputs on which both revisions agree on a value become additional controls. Models may repeat examples. Their control suggestions do not set the correct answer.
4. Identical checks run against both revisions. A preserving check must pass on the base and fail on the proposed revision. At least one check must also pass on the proposal. Base and proposal observations are repeated for reproducibility before repair. Unrelated failures cannot establish the focused claim.
5. The repair role gets reproduced failures and prior attempt diagnostics. The same controls, preservation checks and intentional differences apply to each revision. The verifier rejects a simple rollback, a failed check, and unstable replay. It reports the tested input and output, never an unchecked model narrative.
6. The audit includes code and test fingerprints, token usage when available, calls, durations, claim states, challenges, attempts and failures. A hash identifies data and is not an authorization credential. A test result is evidence for the checked behavior only.

## Run with Docker Compose

Use Docker Desktop or Linux Docker with Compose v2. Create a file named .env next to compose.yaml. Replace both placeholders with different private random values. Keep .env out of version control. The first password signs you into the dashboard. The second authenticates the execution service.

```dotenv
EG_TOKEN=replace-with-a-workspace-password
EG_RUNNER_KEY=replace-with-an-unrelated-service-password
```

```bash
docker compose up --build
```

Open [the dashboard](http://127.0.0.1:3000), enter the value of EG_TOKEN and follow [the provider setup](README.md#connect-an-ai-provider). The runner exposes no host port and has no model or repository credentials. It authenticates requests with EG_RUNNER_KEY. If the configured runner is unreachable, the review becomes inconclusive. Run `docker compose down` to stop. The named reviews volume persists.

## Optional private serverless function

The [SAM template](template.yaml) defines two private AWS Lambda entry points with a 15-minute timeout. ReviewFunction takes a model-mode review JSON object and returns feedback synchronously. QueuedReview reads one JSON message at a time from an encrypted SQS queue with a maximum of two concurrent invocations. It writes feedback to a private encrypted S3 bucket under `verified/<message-id>.json`. Only verified results include findings. Other results contain status and metadata. S3 expires objects after 30 days. The bucket is retained on stack deletion. Failed deliveries move to a dead-letter queue after three receives. Retried calls can incur additional charges.

Stage reviewed application files with `bash stage-lambda.sh`. In the resulting directory use `sam validate --lint` and `sam build`. Review IAM permissions and costs before deployment. Supply ModelURL, Model, ModelKey, RunnerURL and RunnerKey securely. Set ProjectRunnerURL for project submissions. Both workers require a separately provisioned HTTPS runner and accept inline review JSON. No repository credentials are supplied in the template. Limit IAM access to invocation, the queues, configuration and stored feedback. Input code is present in queued messages and verified patches can include source. This optional deployment provides no dashboard or automatic publication. The template has been linted and handler behavior tested with doubles. AWS deployment and billing remain unverified.

## Security and reliability boundaries

Use a single trusted workspace with one Uvicorn process. API access is loopback-only by default and requires a named or shared bearer credential for non-loopback API calls. Use separate webhook secrets. Limit access to the browser and the database. Submissions, logs and downloaded audits contain plaintext code. Do not send secrets to the model. Keep repository read and write permissions scoped to the exact repositories. The private CI job must use a trusted default branch.

The restricted Python function runner uses a blank environment, fresh process, allowlisted Python AST, syscall filter, 128 MiB address-space limit, two CPU seconds and a four-second parent timeout. It evaluates simple, trusted example functions. It is not a security certification for adversarial code or a public multi-tenant runner. An imported change is a selected source excerpt. Missing modules, callers or configuration may alter real behavior. Check the full application and its own test suite before merging any recommendation.
