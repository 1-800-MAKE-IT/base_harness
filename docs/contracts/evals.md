# Contract: `evals/` (`harness_evals`), the AI-as-a-judge eval CLI (WP-N7)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

**Purpose (brief):** a configurable eval pipeline, run from the command line, that judges
the example workflow against a golden dataset.
- It imports `base_harness`, `langchain_core` and `click`; `cli.py` also imports `harness_graphs`.
- **Nothing imports it.**
- The judge is a `ReactAgent[JudgeVerdict]` (L10).

Package files (`evals/src/harness_evals/`): the 5 modules below, plus `prompts/` and
`__init__.py`. Repo file: `evals/suites/sales_analysis.yaml`.

### `suite_settings.py` (target 50 lines)
```python
class GoldenCase(HarnessSettings):
    case_id: str = Field(pattern=r"^[a-z0-9_]{1,64}$", description="Stable case id.")
    question: str = Field(min_length=1, description="The question given to the workflow.")
    expected_facts: tuple[str, ...] = Field(min_length=1, description="Facts a correct report must state.")

class EvalSuiteSettings(HarnessSettings):
    cases: tuple[GoldenCase, ...] = Field(min_length=1, description="The golden dataset, inline.")
    judge: AgentSettings = Field(description="The judge agent.")
    pass_threshold: int = Field(default=4, ge=1, le=5, description="Lowest passing score.")
```
One file is one model: the dataset is inline.

### `judge.py` (target 60 lines)
- `class JudgeVerdict(HarnessDataModel)`, with fields:
  - `score: int = Field(ge=1, le=5)`;
  - `reasoning: str = Field(min_length=1)`.
- `judge_task(case: GoldenCase, report_json: Mapping[str, object]) -> str` returns:
  ```
  Question: <question>

  Expected facts:
  - <fact>   (one line per expected fact)

  Report (JSON):
  <json.dumps(report_json, indent=2, sort_keys=True)>
  ```

### `runner.py` (target 120 lines)
```python
@dataclass(frozen=True, slots=True)
class CaseResult:
    case_id: str
    score: int
    passed: bool
    reasoning: str
    report_json: dict[str, object]

@dataclass(frozen=True, slots=True)
class SuiteResult:
    cases: tuple[CaseResult, ...]
    pass_rate: float
    metrics: MetricsSnapshot          # process totals, workflow and judge together
    git_commit: str | None

type AnswerQuestion = Callable[[str, RunnableConfig], Awaitable[dict[str, object]]]

async def run_suite(suite: EvalSuiteSettings, *, harness: Harness,
                    answer_question: AnswerQuestion) -> SuiteResult
```
The workflow under test is one async function, `(question, config) -> report JSON`, so any
workflow can be judged. `runner.py` never imports `harness_graphs`. On the caller's open
harness, `run_suite`:
1. builds the judge: `ReactAgent(suite.judge, output_model=JudgeVerdict, ...)`;
2. for each case, sequentially, under a fresh
   `config = harness.root_config(thread_id=new_thread_id(), run_settings=RunSettings())`:
   1. `report_json = await answer_question(case.question, config)`;
   2. `verdict = (await judge.run(judge_task(case, report_json), config)).output`;
   3. `passed = verdict.score >= suite.pass_threshold`;
   4. `harness.metrics.finish_run(read_run_context(config).run_identifier)` drops the
      run's aggregate (the process totals keep it);
3. returns the cases, `pass_rate = sum(result.passed for result in cases) / len(cases)`,
   `harness.metrics.snapshot()` and `harness.agent_dependencies.git_commit`.

`evals_prompt_directory()` lives here and returns
`Path(str(importlib.resources.files("harness_evals") / "prompts"))`.

### `report.py` (target 60 lines)
- `render_report(result: SuiteResult) -> str` returns:
  - one line per case: `"<case_id>  score <n>/5  PASS|FAIL"`;
  - then `f"pass rate: {result.pass_rate * 100:.0f}%"`;
  - then `metrics.summary_lines()`;
  all joined with `"\n"`.
- `write_report_json(result, path: Path) -> None` writes
  `json.dumps(document, indent=2, sort_keys=True) + "\n"` (UTF-8), where `document` is
  `{"cases": [{"case_id", "score", "passed", "reasoning", "report": report_json}, ...], "pass_rate": ..., "prompt_versions": list(metrics.prompt_version_labels), "git_commit": result.git_commit, "total_usage": metrics.total_usage.to_dict(), "total_estimated_cost": metrics.total_estimated_cost}`.

### `cli.py` (target 110 lines), with Click
The only module that imports `harness_graphs`.
`async judge_sales_analysis(suite, workflow_settings, provider_settings, database_path) -> SuiteResult`
opens the workflow once, with
`open_sales_analysis(..., extra_prompt_directories=[evals_prompt_directory()])` (graphs.md), and
calls `run_suite` with an `answer_question` that returns
`(await workflow.ainvoke(initial_state(question), config))["report"]`.

`main` is the group, with one command:
`run --suite PATH --provider-config PATH --database PATH --output PATH`. All four are
required: the first three are `click.Path(exists=True, dir_okay=False, path_type=Path)`,
`--output` is `click.Path(dir_okay=False, path_type=Path)`. It:
1. loads the suite (`load_settings(suite, EvalSuiteSettings)`), the workflow settings
   (`load_workflow_settings()`) and the provider settings
   (`load_settings(provider_config, ProviderSettingsDocument).provider`), then opens and
   closes `--output` for appending, so a bad path fails before any paid call;
2. runs `asyncio.run(judge_sales_analysis(...))`;
3. prints `render_report` and writes the JSON;
4. exits 0 when every case passed, otherwise 3 (Python itself uses 1 for a raw exception).

A `HarnessError` prints `error.render()` to stderr (`click.echo(..., err=True)`) and
exits with code 2 (`raise SystemExit(2) from error`). Every other exception propagates.

### Data
- `prompts/judge_system.md.j2`, exactly:
  ```
  You are {{ agent_name }}. {{ description }}

  You are a strict judge. Score the report from 1 to 5 by how many of the expected facts
  it states correctly: 5 means every fact is stated correctly, 1 means none is. Lower the
  score for any claim the facts do not support. Give one short paragraph of reasoning.
  When you are done, call the emit_output tool exactly once, alone, with your verdict.
  ```
  Plus `prompts/prompt_versions.json`, written by
  `uv run base-harness-prompts record evals/src/harness_evals/prompts`. Append
  `evals/src/harness_evals/prompts` to the hook's `check` line.
- `evals/suites/sales_analysis.yaml`, exactly (plus a header comment pointing to
  `suite_settings.py`). The facts are computed from the sample database (graphs.md):
  ```yaml
  cases:
    - case_id: region_most_units
      question: Which region sold the most units in total?
      expected_facts:
        - The south region sold the most units, 188 in total.
        - The north region sold 160 units and the east region sold 156.
    - case_id: revenue_change
      question: How did total revenue change from January to February 2026?
      expected_facts:
        - January 2026 revenue was 28884.50.
        - February 2026 revenue was 34934.50.
        - Revenue rose by 6050.00 from January to February.
    - case_id: top_category
      question: Which product category earned the most revenue?
      expected_facts:
        - Furniture earned the most revenue, 41418.00.
        - Electronics was second, with 16492.00.
  judge:
    name: judge
    description: Scores a sales report against the expected facts.
    model: {model_identifier: claude-sonnet-5-6}
    system_prompt: judge_system
  ```

### Tests (`evals/tests/`)
- `test_evals_judge.py` has 1 test: `judge_task` lists every fact and the report JSON.
- `test_evals_cli.py` has 1 test, with the root fixture `restored_logging`: `CliRunner` with `FakeClaudeServer` (a `RoutedPolicy`
  over the workflow agents and the judge marker) and a 2-case suite, where one scores 4, the pass mark,
  and one scores 2. It checks that the exit code is 3, the report lines are printed and
  the JSON file is written, with the prompt versions and the git commit, and that each case's workflow
  and judge share one thread.
