# Contracts: `evals/`, the AI-as-a-judge eval CLI (WP10)

Package `harness_evals` (workspace member `base-harness-evals`). It imports
`base_harness` (and `base_harness.testing` in tests only). **Nothing imports
`harness_evals`.** Targets are loaded by import string (`module:attribute`), so the evals
package never imports `harness_graphs` statically either. Every suite and dataset is
validated by Pydantic models through `base_harness.config` loaders, and datasets are
YAML.

**One provider per process.** The evals CLI resolves one provider from `--provider` or
`--provider-config`, opens it once, uses it for the judges and injects the same provider
into the target. Suites name models by neutral ids only and hold no provider settings.

**Target protocol** (R-F13). A target factory is
`open_target(options: Mapping[str, object], *, provider: ModelProvider) -> AbstractAsyncContextManager[EvalTarget]`,
where `EvalTarget = Callable[[Mapping[str, object]], Awaitable[Mapping[str, object]]]`
maps a case input to an output mapping. The factory is opened **once per suite run**, so
a target keeps one runtime for all cases. An output may carry `usage` (a
`TokenUsageDict`) and `prompt_version_labels` (a list of strings); the runner reports
both.

## Files (`evals/src/harness_evals/`)

| File | Contract |
|---|---|
| `eval_errors.py` | `class EvalErrorCode(StrEnum)`, values `eval.<condition>` (`eval.error` for the base). `EvalError(HarnessError)` (base), `EvalSuiteError`, `EvalDatasetError` (duplicate case ids, an empty dataset, an unknown reference path), `EvalTargetError` (the factory cannot be imported, is not callable, or does not return an async context manager yielding a callable), `EvalCheckError` (a check refers to a path absent from the output). Each has a code and a hint; all keep `recoverable_by_model = False`. |
| `suite_settings.py` | Settings models: `TargetSettings{factory: str ("module:attribute" naming an open_target factory), options: FrozenMapping[str, object] = ImmutableMapping()}`; `JudgeCriterion{name, description, weight: float > 0}`; `JudgeSettings{name: AgentNameField, model: ModelSettings (a neutral model id), criteria: tuple[JudgeCriterion, ...] (min 1), system_template = "judge_system", request_template = "judge_request", structured_output = StructuredOutputSettings(emit_tool_name="emit_judgement")}`; the `CheckSettings` discriminated union on `kind` (required): `field_equals{path, reference_path}`, `field_contains{path, reference_path, case_sensitive=False}`, `numeric_tolerance{path, reference_path, relative_tolerance}`, `non_empty{path}`. `EvalSuiteSettings{name, description, target, dataset_path: Path, runtime: HarnessRuntimeSettings = HarnessRuntimeSettings(), judges: tuple[JudgeSettings, ...] = (), checks: tuple[CheckSettings, ...] = (), concurrency: int = 2 (1..32), case_pass_threshold: float = 0.7 (0..1), report_directory: Path = Path("reports/evals")}`. At least one judge or check is required (validators raise `ValueError`). Relative paths resolve against the suite file's directory (with `config.updated_settings`). |
| `dataset.py` | `class EvalCase(HarnessSettings){case_identifier, input: FrozenMapping[str, object], reference: FrozenMapping[str, object] = ImmutableMapping(), tags: tuple[str, ...] = ()}`. `load_dataset(path) -> tuple[EvalCase, ...]` uses `config` loaders (`parse_yaml_sequence_text` + `validate_settings_sequence`). Duplicate ids raise `EvalDatasetError`. `select_cases(cases, *, case_identifiers, tags, limit)`. |
| `json_paths.py` | `read_path(data: Mapping, path: str) -> object` takes dotted paths with `[index]`, for example `report.key_findings[0]`. A missing path raises `EvalCheckError`. Pure. |
| `checks.py` | `run_check(check: CheckSettings, *, output, reference) -> CheckOutcome{name, passed, detail}`, one function per kind behind a `match` on `kind`. Deterministic and cheap; run before the judges. |
| `judge_models.py` | `CriterionScore(HarnessDataModel){criterion_name, score: float (0..1), reasoning}` and `Judgement(HarnessDataModel){criterion_scores: tuple[CriterionScore, ...], overall_reasoning}`, the judge's emit schema. `weighted_score(judgement, criteria) -> float` is computed in code, never by the model, and requires exactly one score per criterion (else `EvalCheckError`). |
| `judge.py` | `class LlmJudge(settings: JudgeSettings, structured_completion: StructuredCompletion, prompt_library: PromptLibrary)`. `async judge(case, output) -> JudgeOutcome{judge_name, score, judgement, usage, prompt_version_labels}`. It calls `StructuredCompletion.complete(scope=EventScope.unscoped(), budget=None, ...)` (judges run outside any run; their usage comes from the completion result). The request includes the case input, the reference, the output (sorted JSON) and the criteria. The judge system prompt contains the marker `EVAL-JUDGE`. |
| `target_loading.py` | `EvalTarget` and `EvalTargetFactory`, a callable `(options: Mapping[str, object], *, provider: ModelProvider) -> AbstractAsyncContextManager[EvalTarget]`. `load_target_factory(settings: TargetSettings) -> EvalTargetFactory` imports the factory (`EvalTargetError` when missing or not callable). `open_target(settings: TargetSettings, *, provider: ModelProvider) -> AbstractAsyncContextManager[EvalTarget]` calls it with `options` and the provider and checks that it yields a callable (`EvalTargetError`). |
| `runner.py` | `class EvalRunner(*, target: EvalTarget, judges: Sequence[LlmJudge], checks: Sequence[CheckSettings], concurrency, case_pass_threshold, events)` takes an **already opened** target. `async run(cases) -> EvalRunResult`, with an `asyncio.Semaphore`. Per case: the target, then the checks, then the judges (concurrently). A target or judge `HarnessError` is recorded as a failed case with `error.to_record()`; the remaining cases still run. A non-`HarnessError` is recorded too (type and message) and marks the case errored. `CaseResult{case_identifier, passed, score, check_outcomes, judge_outcomes, target_usage: TokenUsage \| None, target_prompt_version_labels: tuple[str, ...], error, duration_seconds}`. A case passes when all checks pass, there is no error, and the mean judge score is at least the threshold. |
| `report.py` | `class EvalReport(HarnessDataModel){suite_name, started_at, finished_at, case_results, pass_rate, mean_score, usage_by_judge: FrozenMapping[str, TokenUsageDict], target_usage: TokenUsageDict, judge_prompt_version_labels: tuple[str, ...], target_prompt_version_labels: tuple[str, ...], git_commit: str \| None}`. `target_prompt_version_labels` is the sorted union across cases, so scores can be tracked against the prompts of the system under test; per-case target usage stays in `case_results`. `write_report(report, directory, *, clock) -> Path` writes `<suite>-<UTC timestamp>.json` with sorted keys. `render_console_summary(report) -> str` gives a per-case table plus totals. `current_git_commit(start: Path) -> str \| None` (subprocess; tolerates git being absent). |
| `cli.py` | The Click group `main` (`harness-evals`):<br>- `run --suite PATH (--provider anthropic\|bedrock \| --provider-config PATH) [--case ID]... [--tag TAG]... [--limit N] [--fail-under FLOAT] [--report-directory PATH]`. Exactly one provider option is required (`providers.select_provider_settings`). It opens the provider once (`async with build_model_provider(...)`), opens `HarnessRuntime.open(suite.runtime, provider=provider, ...)` for the judges' model client, opens the target once with `open_target(..., provider=provider)`, runs, and prints the summary and the report path. Exit codes: 0 when the pass rate is at least `fail_under` (default 0, which only reports), 1 below it, and 2 on `HarnessError`.<br>- `validate --suite PATH`: validates the suite (judge model settings included), the dataset, the target factory import (without opening it), and the check paths against the references, without calling any model and without a provider. |
| `prompts/judge_system.md.j2`, `prompts/judge_request.md.j2` + `prompt_versions.json` | General, rubric-driven judging rules with calibration guidance (score each criterion independently; cite evidence from the output). |
| `suites/sales_analysis.yaml` | Target factory `harness_graphs.evaluation_target:open_evaluation_target`. One judge with three criteria (accuracy against the reference figures, grounding, clarity) and deterministic checks on the reference figures. |
| `datasets/sales_analysis_golden.yaml` | 12 curated cases over the deterministic sample database. References are computed from the seed SQL; the tests re-verify them by running each case's `reference.verification_sql`. |

## Tests (`evals/tests/`)

- **Unit:** suite and dataset validation, including failure cases; JSON paths; every
  check kind; weighted score; report writing and summary; target loading errors (missing
  factory, not a context manager); the runner with an in-process target context manager
  and the real judges against the fake server.
- **Integration:**
  - `harness-evals run` through `CliRunner` against the packaged suite, with
    `FakeClaudeServer` (protocol validation on, `anthropic` surface, a
    `--provider-config` pointing at it) playing every agent and the judge: a
    `RoutedPolicy` sends `EVAL-JUDGE` requests to a judge policy and everything else to
    `harness_graphs.simulation.SalesAnalysisSimulation` (an installed module; nothing
    from `graphs/tests` is imported);
  - the report carrying the target's prompt version labels and per-case usage; the
    target opened exactly once per suite;
  - one smoke run on `bedrock_mantle` and one on `bedrock_runtime`; the judges and the
    target share the one provider (the journal shows one surface);
  - a missing or doubled provider option fails with the `select_provider_settings` hint;
  - `--fail-under` exit codes; `validate` with no provider;
  - the golden references re-verified against the real sample database.
- A test proves that no module outside `evals/` imports `harness_evals` (also an
  architecture test in WP11).
