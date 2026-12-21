# Contract: `evals/` (`harness_evals`), the AI-as-a-judge eval CLI (WP-N7)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

**Purpose (brief):** a configurable eval pipeline, run from the command line, that judges
the example workflow against a golden dataset.
- It imports `base_harness`, `harness_graphs` and `click`.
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

async def run_suite(suite: EvalSuiteSettings, *, workflow_settings: WorkflowSettings,
                    provider_settings: ProviderSettings, database_path: Path) -> SuiteResult
```
`run_suite` uses **one** harness for the whole suite:
1. `open_harness(workflow_settings.runtime, provider_settings, tool_definitions=(), provided_tool_configurations=<sqlite config, as graphs does>, prompt_directories=[evals_prompt_directory(), graphs_prompt_directory()], skills_directory=graphs_skills_directory())`.
2. It builds the agents (`harness_graphs.composition.build_agents`), the workflow and the
   judge: `ReactAgent(suite.judge, output_model=JudgeVerdict, ...)`.
3. For each case, sequentially, under a fresh
   `root_config(thread_id=new_thread_id(), run_settings=RunSettings())`:
   1. it runs the workflow;
   2. it runs `judge.run(judge_task(case, final["report"]), config)`;
   3. `passed = score >= pass_threshold`;
   4. it calls `metrics.finish_run(run_id)`.
4. `pass_rate = passed / len(cases)`, and `metrics = harness.metrics.snapshot()`.

`evals_prompt_directory()` lives here and returns `files("harness_evals") / "prompts"`.

### `report.py` (target 60 lines)
- `render_report(result: SuiteResult) -> str` returns:
  - one line per case: `"<case_id>  score <n>/5  PASS|FAIL"`;
  - then `"pass rate: <percent>%"`;
  - then `metrics.summary_lines()`.
- `write_report_json(result, path: Path) -> None` writes the cases, the pass rate and the
  total usage and cost as JSON with `sort_keys`.

### `cli.py` (target 70 lines), with Click
`main` is the group, with one command:
`run --suite PATH --provider-config PATH --database PATH --output PATH`. It:
1. loads the suite (`load_settings(path, EvalSuiteSettings)`), the workflow settings
   (`load_workflow_settings()`) and the provider document;
2. runs `asyncio.run(run_suite(...))`;
3. prints `render_report` and writes the JSON;
4. exits 0 when every case passed, otherwise 1.

A `HarnessError` prints `render()` to stderr and exits with code 2.

### Data
- `prompts/judge_system.md.j2` says: you are a strict judge; score 1–5 for how many
  expected facts the report states correctly, with no unsupported claims; and submit
  with emit_output. Plus `prompts/prompt_versions.json`, recorded. Append
  `evals/src/harness_evals/prompts` to `.githooks/pre-commit`.
- `evals/suites/sales_analysis.yaml` has 3 golden cases about the sample database, with
  facts computed from the `graphs.sample_database` formula, and a judge `AgentSettings`
  using `judge_system`.

### Tests (`evals/tests/`)
- `test_evals_judge.py` has 1 test: `judge_task` lists every fact and the report JSON.
- `test_evals_cli.py` has 1 test: `CliRunner` with `FakeClaudeServer` (a `RoutedPolicy`
  over the workflow agents and the judge marker) and a 2-case suite, where one scores 5
  and one scores 2. It checks that the exit code is 1, the report lines are printed and
  the JSON file is written.
