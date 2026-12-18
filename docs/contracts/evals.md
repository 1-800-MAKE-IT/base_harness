# Contracts: `evals/`, the AI-as-a-judge eval CLI (WP10)

Package `harness_evals` (workspace member `base-harness-evals`). It imports
`base_harness` (and `base_harness.testing` in tests only). **Nothing imports
`harness_evals`.** Targets are loaded by import string (`module:attribute`), so the evals
package never imports `harness_graphs` statically either. Every suite and dataset is a
YAML file named explicitly and validated by strict Pydantic models through the
`base_harness.config` pipeline (`load_settings`). The packaged suite is exported with
`export-config` before it is run.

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
| `suite_settings.py` | Settings models (all `HarnessSettings`; each default is defined only here, core.md): `TargetSettings{factory: str ("module:attribute" naming an open_target factory), options: FrozenMapping[str, object] = ImmutableMapping()}` (the options are opaque here and validated by the factory); `JudgeCriterion{name, description, weight: float > 0}`; `JudgeSettings{name: AgentNameField, model: ModelSettings (a neutral model id), criteria: tuple[JudgeCriterion, ...] (min 1), system_template: PromptName (required; the package ships judge_system), request_template: PromptName (required; the package ships judge_request), structured_output: StructuredOutputSettings = StructuredOutputSettings(emit_tool_name="emit_judgement")}`; the `CheckSettings` discriminated union on `kind` (required): `field_equals{path, reference_path}`, `field_contains{path, reference_path, case_sensitive: bool = False}`, `numeric_tolerance{path, reference_path, relative_tolerance}`, `non_empty{path}`. `EvalSuiteSettings{name, description, target, dataset_path: Path (required), report_directory: Path (required), runtime: HarnessRuntimeSettings = HarnessRuntimeSettings(), judges: tuple[JudgeSettings, ...] = (), checks: tuple[CheckSettings, ...] = (), concurrency: int = 2 (1..32), case_pass_threshold: float = 0.7 (0..1)}`. At least one judge or check is required (validators raise `ValueError`). `load_suite(path) -> EvalSuiteSettings` uses `config.load_settings`, then resolves relative paths (`dataset_path`, `report_directory`, the runtime's paths) against the suite file's directory with `config.updated_settings` (top-level replacements). |
| `dataset.py` | `class EvalCase(HarnessSettings){case_identifier, input: FrozenMapping[str, object], reference: FrozenMapping[str, object] = ImmutableMapping(), tags: tuple[str, ...] = ()}`. `class EvalDataset(HarnessSettings){cases: tuple[EvalCase, ...]}`: a dataset file is a mapping document with one `cases:` list, so it goes through the same pipeline as every config and failures read `cases[3].input`. `load_dataset(path) -> tuple[EvalCase, ...]` uses `config.load_settings(path, EvalDataset)`. An empty dataset or duplicate ids raise `EvalDatasetError`. `select_cases(cases, *, case_identifiers, tags, limit)`. |
| `json_paths.py` | `read_path(data: Mapping, path: str) -> object` takes dotted paths with `[index]`, for example `report.key_findings[0]`. A missing path raises `EvalCheckError`. Pure. |
| `checks.py` | `run_check(check: CheckSettings, *, output, reference) -> CheckOutcome{name, passed, detail}`, one function per kind behind a `match` on `kind`. Deterministic and cheap; run before the judges. |
| `judge_models.py` | `CriterionScore(HarnessDataModel){criterion_name, score: float (0..1), reasoning}` and `Judgement(HarnessDataModel){criterion_scores: tuple[CriterionScore, ...], overall_reasoning}`, the judge's emit schema. `weighted_score(judgement, criteria) -> float` is computed in code, never by the model, and requires exactly one score per criterion (else `EvalCheckError`). |
| `judge.py` | `class LlmJudge(settings: JudgeSettings, structured_completion: StructuredCompletion, prompt_library: PromptLibrary)`. `async judge(case, output, *, scope: EventScope) -> JudgeOutcome{judge_name, score, judgement, usage, prompt_version_labels}`. It calls `StructuredCompletion.complete(scope=scope, ...)` with the judging scope the runner passes (below); its usage comes from the completion result. The request includes the case input, the reference, the output (sorted JSON) and the criteria. The judge system prompt contains the marker `EVAL-JUDGE`. |
| `target_loading.py` | `EvalTarget` and `EvalTargetFactory`, a callable `(options: Mapping[str, object], *, provider: ModelProvider) -> AbstractAsyncContextManager[EvalTarget]`. `load_target_factory(settings: TargetSettings) -> EvalTargetFactory` imports the factory (`EvalTargetError` when missing or not callable). `open_target(settings: TargetSettings, *, provider: ModelProvider) -> AbstractAsyncContextManager[EvalTarget]` calls it with `options` and the provider and checks that it yields a callable (`EvalTargetError`). |
| `runner.py` | `class EvalRunner(*, target: EvalTarget, judges: Sequence[LlmJudge], checks: Sequence[CheckSettings], concurrency, case_pass_threshold, events)` takes an **already opened** target. `async run(cases) -> EvalRunResult`, with an `asyncio.Semaphore`. **Judges run inside a run of their own:** `run` mints one `new_run_identifier()` per suite run and passes every judge the scope `EventScope(thread_id=None, run_identifier=<that id>, agent_path=(), invocation_path=())`, so every judge call of the suite run counts against one run budget, the judges' runtime's `suite.runtime.run_budget` (the target's runs use the target's own runtime and budget). A judge call refused by that budget fails its case with `ModelBudgetExceededError`, like any judge `HarnessError`. Per case: the target, then the checks, then the judges (concurrently). A target or judge `HarnessError` is recorded as a failed case with `error.to_record()`; the remaining cases still run. A non-`HarnessError` is recorded too (type and message) and marks the case errored. `CaseResult{case_identifier, passed, score, check_outcomes, judge_outcomes, target_usage: TokenUsage \| None, target_prompt_version_labels: tuple[str, ...], error, duration_seconds}`. A case passes when all checks pass, there is no error, and the mean judge score is at least the threshold. |
| `report.py` | `class EvalReport(HarnessDataModel){suite_name, started_at, finished_at, case_results, pass_rate, mean_score, usage_by_judge: FrozenMapping[str, TokenUsageDict], target_usage: TokenUsageDict, judge_prompt_version_labels: tuple[str, ...], target_prompt_version_labels: tuple[str, ...], git_commit: str \| None}`. `target_prompt_version_labels` is the sorted union across cases, so scores can be tracked against the prompts of the system under test; per-case target usage stays in `case_results`. `write_report(report, directory, *, clock) -> Path` writes `<suite>-<UTC timestamp>.json` with sorted keys. `render_console_summary(report) -> str` gives a per-case table plus totals. `current_git_commit(start: Path) -> str \| None` (subprocess; tolerates git being absent). |
| `cli.py` | The Click group `main` (`harness-evals`). No option has a default that mirrors a settings default:<br>- `run --suite PATH (--provider anthropic\|bedrock \| --provider-config PATH) [--case ID]... [--tag TAG]... [--limit N] [--fail-under FLOAT] [--report-directory PATH]`. The suite is always named by path. Exactly one provider option is required (`providers.select_provider_settings`). It opens the provider once (`async with build_model_provider(...)`), opens `HarnessRuntime.open(suite.runtime, provider=provider, provided_tool_configurations={}, ...)` for the judges' model client and run budget (with the package's own `prompts/` directory appended to `prompt_directories` through `updated_settings`: a run-time value, never written in the suite), opens the target once with `open_target(..., provider=provider)`, runs, and prints the summary and the report path. `--report-directory`, when given, replaces the suite's `report_directory`. Exit codes: 1 when `--fail-under` is given and the pass rate is below it, otherwise 0 (without `--fail-under` the command only reports), and 2 on `HarnessError`.<br>- `validate --suite PATH`: validates the suite (judge model settings included), the dataset, the target factory import (without opening it), and the check paths against the references, without calling any model and without a provider.<br>- `export-config (--packaged-suite sales_analysis \| --provider anthropic\|bedrock) --output PATH`: writes the packaged text unchanged (`config.read_packaged_configuration`, or `providers.provider_preset_text`). A suite export also writes its dataset beside `PATH` under its packaged file name, so the suite's relative `dataset_path` still resolves. An existing file raises `ConfigurationError`. |
| `prompts/judge_system.md.j2`, `prompts/judge_request.md.j2` + `prompt_versions.json` | General, rubric-driven judging rules with calibration guidance (score each criterion independently; cite evidence from the output). |
| `suites/sales_analysis.yaml` | Writes only the required keys and the values that deliberately differ from the model defaults. Target factory `harness_graphs.evaluation_target:open_evaluation_target` with options `{packaged_config: sales_analysis, database_path: data/sales.sqlite}` (the target resolves the database against the working directory; prepare it with `harness-graphs sales-analysis prepare-database --path data/sales.sqlite`). `dataset_path: sales_analysis_golden.yaml` (beside the suite), `report_directory: reports/evals`. One judge (`system_template: judge_system`, `request_template: judge_request`) with three criteria (accuracy against the reference figures, grounding, clarity) and deterministic checks on the reference figures. |
| `suites/sales_analysis_golden.yaml` | The dataset document (`cases:`): 12 curated cases over the deterministic sample database. References are computed from the seed SQL; the tests re-verify them by running each case's `reference.verification_sql`. |

## Tests (`evals/tests/`)

- **Unit:** suite and dataset validation, including failure cases (a required key
  missing, a sequence-root dataset rejected); JSON paths; every check kind; weighted
  score; report writing and summary; target loading errors (missing factory, not a
  context manager); `export-config` writing the suite and its dataset unchanged; the
  runner with an in-process target context manager and the real judges against the
  fake server, every judge call carrying the one judging run identifier and a
  `max_model_calls` cap in `suite.runtime.run_budget` stopping further judge calls.
- **Integration:**
  - `harness-evals run` through `CliRunner` against the packaged suite, exported with
    `export-config` into a working directory holding a prepared `data/sales.sqlite`, with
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
