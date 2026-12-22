# Can a review prove enough to justify a comment?

**Verdict.** There is a credible empirical research question. The Stage I documents present a design. They establish neither priority nor an improvement over the reference systems. A workshop or student research submission could become defensible with independently labeled changes, a stronger comparison and a broader literature search.

**Suggested title**

*When Should an Automated Code Reviewer Abstain? Evaluating Regression Evidence and Repair Validation Across Three Revisions*

## What changes relative to the references

The first review lists two base papers. The second review emphasizes execution, repair, debate and conditional reporting. Sections 2.6, 3.6 and 4.4 of the report identify the important trade-off between unsupported findings and real findings suppressed by verification.

| Prior work | Implication for the paper |
|---|---|
| [Tang et al., CodeAgent, EMNLP 2024](https://aclanthology.org/2024.emnlp-main.632/) | The closest architectural reference already uses agent collaboration and supervisory checking. Compare publication decisions for the same inputs. Do not claim role separation as the contribution. |
| [Tamberg and Bahsi, preprint 2024](https://arxiv.org/abs/2405.15614) and [IEEE Access version](https://doi.org/10.1109/ACCESS.2025.3541146) | Motivates tracking recall and false alerts. Its vulnerability benchmark differs from this functional regression task. Its performance figures cannot serve as this project's baseline. |
| [SWT-Bench](https://arxiv.org/abs/2406.12952) | Already examines generated tests as filters for candidate fixes. A passing generated test alone is a weak novelty claim. |
| [Agentless](https://arxiv.org/abs/2407.01489) | Already includes repair and patch validation. An experiment needs to isolate the benefit of each proposed requirement. |

The remaining references motivate reasoning, representation and tool use. The report's reference 7 accidentally assigns CodeAgent's arXiv number to CodeBERT. Cite [Feng et al., Findings of EMNLP 2020, pp. 1536–1547](https://aclanthology.org/2020.findings-emnlp.139/). This assessment is a targeted comparison. Expand it with current work on execution-based review, differential regression testing, automated program repair, patch overfitting and selective prediction before claiming originality.

## The testable contribution

Evaluate the cost of **requiring a verified patch before releasing a reproduced finding**. A correct warning and a correct fix are different outcomes. Treating them as one can hide a real defect when repair is difficult. Compare a finding-only policy with a coupled finding-and-repair policy, under identical test and model budgets.

A preserved example must pass on the base and fail on the submitted revision. Freeze the examples and agreed control inputs before trying repairs. Require the repaired function to satisfy the failed example, earlier successes, intended changes and controls. Record the exact code and suite identifiers. Repeat the executions to detect unstable evidence. Finally evaluate approved repairs on separate examples hidden from review and repair.

For the shipping example the three observations for a basket of 50 without premium membership are 0, 5 and 0. Reverting the entire change also restores 0. A premium basket of 30 exposes that mistake because the intended new result is 0 and the old code charges 5.

## Recorded model experiment

The upgraded service ran [a real Qwen2.5-Coder review](live.json) using llama.cpp b6500 and Q4_K_M weights. Different prompts instantiate four roles on one shared model. Two claims entered a two-round exchange. One reproduced and its model-generated repair passed ten checks on two runs. The other failed to reproduce. The run took 100.837 seconds on the test CPU. The agents sometimes repeated observations or misstated a condition. This is why only measured example outcomes appear in published findings.

The separate [comparison trace](comparison.json) uses [two labeled examples](smoke.json). Run it with `python -m research.compare --dataset research/smoke.json --output comparison.json` and the model configuration in the README. The table describes decisions from that run. A flag means a change-level hypothesis for E1 through E3 and eligibility for verified feedback for E4 and E5.

| Decision | Shipping regression | Cosmetic change |
|---|---|---|
| E1 initial Red proposal | Flag | No alert |
| E2 separately run collaborative review | No alert | No alert |
| E3 multi-round debate | Flag | No alert |
| E4 execution with first distinct repair | Flag | No alert |
| E5 execution with bounded repair | Flag | No alert |

E1 and E3 use the same proposals. E2 runs an independent proposal and one cooperative assessment with the same model. E4 and E5 use the same execution trace and exclude supplied patches. Neither case required a second repair, so this pilot cannot estimate the benefit of retries. The shipping repair passed the separate holdout. The small convenience sample, shared model, different call budgets and example-based labels preclude performance or novelty claims. Measure correctness at claim level as well as change level on a substantially larger independently labeled study.

## Measured rules baseline

The separate deterministic baseline uses 16 small hand-authored Python changes, split evenly between known regressions and negatives. Every change has one binary label. The initial local rule flags all text changes. The challenge checks structural differences. These are deliberately simple diagnostic baselines. No CodeAgent run or live LLM experiment is represented here.

| Decision rule | True alerts | False alerts | Missed regressions | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| Changed text | 8 | 8 | 0 | 50.0% | 100% |
| Structural change | 8 | 7 | 0 | 53.3% | 100% |
| Preserved check fails on submitted code | 7 | 1 | 1 | 87.5% | 87.5% |
| Same check also passes on base | 7 | 0 | 1 | 100% | 87.5% |
| Accept first repair only | 1 | 0 | 7 | 100% | 12.5% |
| Accept after bounded repair | 6 | 0 | 2 | 100% | 75.0% |

Each row is an alternative decision rule. The rules baseline checks structural differences separately. The AI workflow above allows withdrawal and repeated refutation to withhold a candidate. The first-repair row uses the first distinct candidate from the same trace. Precision concerns the presence of a genuine regression on the change. It does not measure the semantic correctness of its patch.

- Checking the base prevented one false accusation about existing whitespace behavior.
- One case-sensitive regression escaped the supplied lowercase examples.
- Requiring a patch suppressed another genuine issue when the only attempted repair restored the entire base function.
- **Five of six released patches passed their held-out checks.** One deliberately overfitted threshold patch passed the visible checks but failed at 20. An approval demonstrates only the exercised behavior. The pilot's zero false alerts cannot justify a claim of zero hallucinations.

These examples were written alongside the implementation, include deliberately challenging candidates and are too small and dependent for generalization. Holdout inputs are disjoint from executed review inputs but come from the same authors. Runtime varies by host. No free-tier or operating-cost claim was tested.

## Synthetic mutation experiment on HumanEval

The [per-change observations](external-pilot.json) and [summary](external-summary.json) use [OpenAI HumanEval](https://github.com/openai/human-eval) under its [MIT license](https://github.com/openai/human-eval/blob/master/LICENSE). The source is external. We construct synthetic changes and labels ourselves. These measurements concern the deterministic Python function baseline. No LLM, CodeAgent, project runner or real pull request contributed to the results.

Of 164 source tasks, 76 met our selection criteria. We needed a runnable canonical function, at least three extractable literal equality checks, a behavior-preserving edit and an observable mutant. We stripped annotations and docstrings, inserted a harmless pass statement in both arms, and selected the first detectable operator change or altered return. We reserved one check per task outside the baseline review inputs. The selection process examines test outcomes before reserving that check. Treat it as a limited overfitting check. The selection bias favors detection and the negative edits are unusually easy.

| Decision on 152 changes | TP | FP | FN | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| Initial candidate | 76 | 76 | 0 | 50% | 100% |
| Reproduced regression | 76 | 0 | 0 | 100% | 100% |
| Released after bounded repair | 46 | 0 | 30 | 100% | 60.5% |

Requiring a repair suppressed 30 reproduced findings. Released recall fell 39.5 percentage points, with a paired percentile bootstrap interval of −50.0 to −28.9 points over 2,000 resamples clustered by source task. This measures within-sample variation under the chosen construction. It cannot quantify selection bias or predict production performance. All 46 released repairs passed the single reserved example for their task. The median review took 50 ms and the 95th percentile took 195 ms on this host, excluding corpus preparation and retrieval. The baseline uses no model tokens. Cloud service costs remain unknown.

From an activated Python environment on Linux, reproduce the study in a temporary directory. The [builder](humaneval.py) checks the compressed input against SHA-256 `b796127e635a67f93fb35c04f4cb03cf06f38c8072ee7cee8833d7bee06979ef`. Keep the source license with any derived dataset that you redistribute.

```bash
work=$(mktemp -d)
curl -fsSL https://raw.githubusercontent.com/openai/human-eval/master/data/HumanEval.jsonl.gz -o "$work/source.gz"
python -m research.humaneval "$work/source.gz" --dataset "$work/changes.json" --output "$work/run.json"
python -m research.analysis "$work/run.json"
```

### Matched references and costs

Use `python -m research.analysis research/comparison.json` for the earlier model pilot. For a fresh hosted experiment set the server model variables, then run `python -m research.compare --dataset research/smoke.json --output private-run-model.json`. This consumes provider quota. Per-change timings cover the review trace. The separate collaborative arm contributes to token totals. Holdout inputs must remain disjoint from the actual review inputs.

The analysis command accepts `--reference decisions.json` with an object mapping each input hash to a Boolean alert from a separately run system. Use row.input_hash for the rules run and row.trace.input_hash for model runs. The command rejects missing, extra and duplicate observation keys. Document the external system, version, task adaptation and independently collected decisions. A direct CodeAgent evaluation is still outstanding.

Optional `--prices prices.json` maps each model ID to numeric input and output prices in USD per million tokens, for example `{"example-model":{"input":1.0,"output":2.0}}` with illustrative rates. The tool reports null if logged calls lack usage or pricing. It estimates only recorded inference and excludes unlogged failures, runner costs, storage and traffic.

## Reproduction and next experiment

Run `python -m research.benchmark` from the project root. The dashboard reads [results.json](results.json). [cases.py](cases.py) contains the examples and hidden checks. The harness rejects overlap between review inputs and held-out inputs. Labels and held-out expectations never go to the reviewer. To try another labeled JSON array use `python -m research.benchmark --dataset my-cases.json --output my-results.json`. Each element needs a change in the example format, a Boolean label and a nonempty holdout array containing args and expected. Use the separate research.compare command for E1–E5 with an authorized model endpoint. Preserve each run separately.

1. Pre-register what counts as a newly introduced regression, an accurate comment and a correct patch. Select real, licensed, non-security changes with reproducible inputs. Split by repository and time. Include intended changes and pre-existing defects as negatives. Track unsupported and unexecutable changes in the denominator.
2. Have two independent reviewers label cases before viewing system outputs. Resolve disagreements and report agreement. Freeze developer expectations and a separate maintainer test set. Prevent leakage from reference fixes and future commits.
3. Compare a single reviewer, a matched two-role reviewer, execution on the proposed revision alone, base-versus-proposal evidence, and evidence with and without repair. Where feasible reproduce the relevant CodeAgent task on compatible data. State adaptation differences. Vary controls, replay and repair budget separately. Keep models, inputs, token limits and sampling settings matched. Repeat model runs.
4. Report both finding precision and recall, acceptance coverage, abstention reasons, genuine findings lost, hidden-test success, rejected overfits, timeouts, median and tail latency, tokens and monetary cost. Include costs for failed runs. Use paired differences and confidence intervals clustered by repository. Estimate study size from pilot disagreement rates on independent real data.
5. Publish only claims supported by that evaluation. A negative result showing that repair requirements hide useful findings can be valuable. Follow institutional rules for authorship, tool disclosure, consent and code licensing.
