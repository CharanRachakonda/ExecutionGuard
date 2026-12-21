# Architecture and deployment

## Mapping to the Stage I diagrams

| Diagram | Implementation | Boundary |
|---|---|---|
| Architecture, Figure 1.1 and Review 2 slides 8–10 | React → FastAPI → orchestrator → Red and Blue → test designer → sandbox → verifier → repair or feedback | Red and Blue evaluate functional behavior and stated expectations. They do not search real repositories for vulnerabilities. |
| Use case, Figure 4.1 | Paste revisions, import from GitHub or GitLab, discover changed functions in one file, view live status, download verified results and optionally publish | One self-contained Python function per job. The application does not execute a whole repository. |
| Sequence, Figure 4.2 | The orchestrator records debates and routes surviving claims to tests. Failed revisions pass diagnostics to the repair role. The verifier freezes the suite before repair. | Independent claims share one candidate function and suite. A failing required check prevents the whole patch from being released. |
| State chart, Figure 4.3 | Submitted → proposed → challenged → testable or withheld → reproduced → repair and replay → verified, unresolved or inconclusive | Delivery is tracked separately. Verified findings can remain private. A provider failure never upgrades a review. |
| Deployment, Figure 4.4 | Native launch starts the model and app as separate processes. Compose separates the review service from a credential-free execution service on an internal network. A private serverless entry point is also included. | SQLite and a bounded thread queue are for one server instance. No cloud account or provider deployment is bundled. |
| Class diagram, Figure 4.5 | Change and job record represent Review. Orchestrator manages CandidateFinding objects. Review decisions and execution attempts are serialized in guard/review.py. guard/reporting.py handles publication. | The verifier is deterministic Python logic. The implementation uses data classes, functions and structured records instead of duplicating every diagram box as a class. |

## How disagreement changes the outcome

1. A claim is bound to a preservation example by ID. Red may propose up to four distinct candidates. If checked, the test designer can infer expectations from the old function before proposals.
2. Blue receives the code, focused example and earlier turns for that candidate. Red sees the challenge before responding. A withdrawal stops that claim. If Blue consistently refutes it across all rounds it is withheld. A mixed or disputed result goes to execution. This policy can suppress genuine defects. Review the transcript before relying on a negative result.
3. Each surviving claim receives model-proposed control inputs. The service deduplicates them and adds nearby values. Only inputs on which both revisions agree on a value become additional controls. The included model sometimes repeats examples. Its control suggestions do not set the correct answer.
4. Identical checks run against both revisions. A preserving check must pass on the base and fail on the proposed revision. At least one check must also pass on the proposal. Base and proposal observations are repeated for reproducibility before repair. Unrelated failures cannot establish the focused claim.
5. The repair role gets reproduced failures and prior attempt diagnostics. The same controls, preservation checks and intentional differences apply to each revision. The verifier rejects a simple rollback, a failed check, and unstable replay. It reports the tested input and output, never an unchecked model narrative.
6. The audit includes code and test fingerprints, token usage when available, calls, durations, claim states, challenges, attempts and failures. A hash identifies data and is not an authorization credential. A test result is evidence for the checked behavior only.

## Run with Docker Compose

Use Docker Desktop or Linux Docker with Compose v2 and an accessible OpenAI-compatible endpoint. The Docker stack requires a model server configured independently. For a native Ollama service on Docker Desktop, pull a compatible model first, for example `ollama pull qwen2.5-coder:7b`, and set the following in .env. Replace both password placeholders with different private random values. Do not commit .env.

```dotenv
EG_TOKEN=replace-with-a-workspace-password
EG_RUNNER_KEY=replace-with-an-unrelated-service-password
EG_MODEL=qwen2.5-coder:7b
EG_MODEL_URL=http://host.docker.internal:11434/v1/chat/completions
```

On Linux use an address reachable from the review container or a hosted HTTPS model URL. The native launcher is the simplest route on x86-64 Linux. Set EG_MODEL_KEY for a hosted API if required.

```bash
docker compose up --build
```

Open [the dashboard](http://127.0.0.1:3000), enter EG_TOKEN and start a review. The runner exposes no host port and has no model or repository credentials. It authenticates requests with EG_RUNNER_KEY. If the configured runner is unreachable, the review becomes inconclusive. Run `docker compose down` to stop. The named reviews volume persists.

## Optional private serverless function

The [SAM template](template.yaml) defines a private, directly invoked AWS Lambda function for a single completed review. It uses the same model workflow and a separately provisioned authenticated HTTPS execution service. This entry point returns verified feedback to the caller. It does not provide the persistent dashboard, send comments or start a public API. Keep the function under restricted IAM access. A provider timeout or the 15-minute function limit can terminate a large review. Hosting, model calls, storage and data transfer may cost money.

Stage only reviewed application files using `bash stage-lambda.sh`. From the resulting directory build with the AWS SAM CLI. Supply the model and runner settings from your deployment secret store. Provisioning and testing in an AWS account are separate deployment steps. No external resources were created for this package.

## Security and reliability boundaries

Use a single trusted workspace with one Uvicorn process. API access is loopback-only by default and requires a shared bearer credential for non-loopback calls. Limit access to the browser and the database. Submissions, logs and downloaded audits contain plaintext code. Do not send secrets to the model. Keep repository read and write permissions scoped to the exact repositories. The private CI job must use a trusted default branch.

The Linux runner uses a blank environment, fresh process, allowlisted Python AST, syscall filter, 128 MiB address-space limit, two CPU seconds and a four-second parent timeout. It evaluates simple, trusted example functions. It is not a security certification for adversarial code or a public multi-tenant runner. An imported change is a selected source excerpt. Missing modules, callers or configuration may alter real behavior. Check the full application and its own test suite before merging any recommendation.
