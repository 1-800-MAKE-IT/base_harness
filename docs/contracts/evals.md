# Contracts: `evals/`, the AI-as-a-judge eval CLI (WP10)

Package `harness_evals` (workspace member `base-harness-evals`). It imports
`base_harness` (and `base_harness.testing` in tests only). **Nothing imports
`harness_evals`.** Targets are loaded by import string (`module:attribute`), so the evals
package never imports `harness_graphs` statically either. Every suite and dataset is
validated by Pydantic models through `base_harness.config` loaders, and datasets are
YAML.

## Files (`evals/src/harness_evals/`)

| File | Contract |
|---|---|
| `eval_errors.py` | `class EvalErrorCode(StrEnum)`. `EvalError(HarnessError)` (base), `EvalSuiteError`, `EvalDatasetError` (duplicate case ids, an empty dataset, an unknown reference path), `EvalTargetError` (the factory cannot be imported, or does not return an async callable), `EvalCheckError` (a check config refers to a path that is absent from the output). Each has a code and a hint. |
| `suite_settings.py` | Settings models: `TargetSettings{factory: str ("module:attribute"), options: Mapping[str, object] = {}}`; `JudgeCriterion{name, description, weight: float > 0}`; `JudgeSettings{name, model: ModelSettings, criteria: tuple[JudgeCriterion, ...] (min 1), system_template = "judge_system", request_template = "judge_request", structured_output = StructuredOutputSettings(emit_tool_name="emit_judgement")}`; and the `CheckSettings` discriminated union on `kind`: `field_equals{path, reference_path}`, `field_contains{path, reference_path, case_sensitive=False}`, `numeric_tolerance{path, reference_path, relative_tolerance}`, `non_empty{path}`. `EvalSuiteSettings{name, description, target, dataset_path: Path, runtime: HarnessRuntimeSettings = HarnessRuntimeSettings(), judges: tuple[JudgeSettings, ...] = (), checks: tuple[CheckSettings, ...] = (), concurrency: int = 2 (1..32), case_pass_threshold: float = 0.7 (0..1), report_directory: Path = Path("reports/evals")}`. At least one judge or check is required. Relative paths resolve against the suite file's directory. |
| `dataset.py` | `class EvalCase(HarnessSettings){case_identifier, input: Mapping[str, object], reference: Mapping[str, object] = {}, tags: tuple[str, ...] = ()}`. `load_dataset(path) -> tuple[EvalCase, ...]` uses `config` loaders (`parse_yaml_sequence_text` + `validate_settings_sequence`). Duplicate ids raise `EvalDatasetError`. `select_cases(cases, *, case_identifiers, tags, limit)`. |
| `json_paths.py` | `read_path(data: Mapping, path: str) -> object` takes dotted paths with `[index]`, for example `report.key_findings[0]`. A missing path raises `EvalCheckError`. It is pure. |
| `checks.py` | `run_check(check: CheckSettings, *, output, reference) -> CheckOutcome{name, passed, detail}`, one function per kind behind a `match` on `kind`. Checks are deterministic, cheap and run before the judges. |
| `judge_models.py` | `CriterionScore(HarnessDataModel){criterion_name, score: float (0..1), reasoning}` and `Judgement(HarnessDataModel){criterion_scores: tuple[CriterionScore, ...], overall_reasoning}`: the judge's emit schema. `weighted_score(judgement, criteria) -> float` is computed in code, never by the model. It requires exactly one score per criterion, otherwise raising `EvalCheckError`. |
| `judge.py` | `class LlmJudge`: `__init__(settings: JudgeSettings, structured_completion: StructuredCompletion, prompt_library: PromptLibrary)`. `async judge(case, output) -> JudgeOutcome{judge_name, score, judgement, usage}`. The request includes the case input, the reference, the output (sorted JSON) and the criteria. The judge system prompt contains the marker `EVAL-JUDGE`. |
| `target_loading.py` | `EvalTarget = Callable[[Mapping[str, object]], Awaitable[Mapping[str, object]]]`. `load_target(settings: TargetSettings) -> EvalTarget` imports the factory, calls it with `options`, and checks the result is callable (`EvalTargetError`). |
| `runner.py` | `class EvalRunner`: `__init__(*, target, judges: Sequence[LlmJudge], checks: Sequence[CheckSettings], concurrency, case_pass_threshold, events)`. `async run(cases) -> EvalRunResult`. It uses an `asyncio.Semaphore`. Per case: the target, then the checks, then the judges (concurrently). A target or judge `HarnessError` is recorded as a failed case with `error.to_record()`, and the remaining cases still run. A non-`HarnessError` exception is also recorded (type and message) and marks the case errored. `CaseResult{case_identifier, passed, score, check_outcomes, judge_outcomes, error, duration_seconds}`. A case passes when all checks pass, there is no error, and the mean judge score is at least the threshold. |
| `report.py` | `class EvalReport(HarnessDataModel){suite_name, started_at, finished_at, case_results, pass_rate, mean_score, usage_by_judge, prompt_version_labels, git_commit: str \| None}`. `write_report(report, directory, *, clock) -> Path` writes `<suite>-<UTC timestamp>.json` with sorted keys. `render_console_summary(report) -> str` gives a per-case table plus totals. `current_git_commit(start: Path) -> str \| None`, run through a subprocess, which tolerates git being absent. |
| `cli.py` | The Click group `main` (`harness-evals`), with these commands:<br>- `run --suite PATH [--case ID]... [--tag TAG]... [--limit N] [--fail-under FLOAT] [--bedrock-base-url URL] [--report-directory PATH]`. It opens a `HarnessRuntime` for the judges' model client and prints the summary and the report path. Exit codes: 0 when the pass rate is at least `fail_under` (default 0, which reports only), 1 below it, and 2 on `HarnessError`.<br>- `validate --suite PATH`: validates the suite, the dataset, the target import and the check paths against the references, without calling any model. |
| `prompts/judge_system.md.j2`, `prompts/judge_request.md.j2` + `prompt_versions.json` | General, rubric-driven judging rules, with calibration guidance (score each criterion independently, and cite evidence from the output). |
| `suites/sales_analysis.yaml` | Targets `harness_graphs.evaluation_target:build_evaluation_target`. It uses one judge with three criteria (accuracy against the reference figures, grounding, clarity) and deterministic checks on the reference figures. |
| `datasets/sales_analysis_golden.yaml` | 12 carefully curated cases over the deterministic sample database. References are computed from the seed SQL, and the test suite checks them by running the reference SQL stored in each case's `reference.verification_sql`. |

## Tests (`evals/tests/`)

- **Unit:**
  - suite and dataset validation, including the failure cases;
  - JSON paths;
  - every check kind;
  - weighted score;
  - report writing and summary;
  - target loading errors;
  - the runner with an in-process async target function and the real judges against the
    fake server.
- **Integration:**
  - `harness-evals run` through `CliRunner` against the packaged suite, with the
    `FakeBedrockServer` playing every agent and the judge (reusing the graphs simulation
    policy through a test-only import of `graphs/tests/support`, which is allowed in
    tests);
  - `--fail-under` exit codes;
  - `validate`;
  - the golden references re-verified against the real sample database.
- A test proves that no module outside `evals/` imports `harness_evals`. It belongs in
  the architecture tests (WP11) but is also asserted here.
