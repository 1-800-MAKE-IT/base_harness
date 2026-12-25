# Contract: `evals/` (`harness_evals`), the AI-as-a-judge eval CLI

A configurable eval pipeline, run from the command line, that judges the example workflow against
a golden dataset. The judge is a `ReactAgent` with `JudgeVerdict` as its output model.

It imports `base_harness`, `langchain_core` and `click`; only `cli.py` also imports
`harness_graphs`. Nothing imports it.

## Modules (`evals/src/harness_evals/`)

### `suite_settings.py`
- `GoldenCase{case_id, question, expected_facts}`, with at least one fact.
- `EvalSuiteSettings{cases, judge: AgentSettings, pass_threshold = 4}`. The dataset is inline: one
  file is one model.

### `judge.py`
- `JudgeVerdict{score, reasoning}`, with a score from 1 to 5.
- `judge_task(case, report_json) -> str`: the question, the expected facts as a list, and the
  report as indented JSON.

### `runner.py`
- `type AnswerQuestion = Callable[[str, RunnableConfig], Awaitable[dict[str, object]]]`: the
  workflow under test, `(question, config) -> report JSON`. Any workflow can be judged.
- `async run_suite(suite, *, harness, answer_question) -> SuiteResult` runs the cases one after
  another on the caller's open harness. Each case has its own thread, run identifier and budget,
  shared by its workflow and its judge. It passes when its score reaches `pass_threshold`.
- `CaseResult{case_id, score, passed, reasoning, report_json}` and
  `SuiteResult{cases, pass_rate, pass_threshold, metrics, git_commit}`.
- `evals_prompt_directory()`: the caller adds it to its harness, so the judge finds its prompt.

Errors stop the suite, without a report: a case that cannot run is not a low score. What the
finished cases did is in the trace and the JSONL file.

### `report.py`
- `render_report(result) -> str`: one line per case (`<case_id>  score <n>/5  PASS|FAIL`), the pass
  rate, then the usage per model.
- `write_report_json(result, path)` writes `cases` (with each report and the judge's reasoning),
  `pass_rate`, `pass_threshold`, `prompt_versions`, `git_commit`, `models` (usage, calls, latency
  and cost of each), `total_usage` and `total_estimated_cost`: what two runs need to be compared.

### `cli.py`
`run --suite PATH --provider-config PATH --database PATH --output PATH`, all required.
- `--output` is opened before the first model call, so a path that cannot be written fails before
  anything is paid for.
- Exit code 0: every case passed. 3: a case failed. 2: a `HarnessError` stopped the suite; its
  `render()` goes to stderr and an older report stays as it was. Every other exception propagates
  raw, which Python reports as 1.

## Files that ship with it
- `prompts/judge_system.md.j2` defines each score from 1 to 5, takes a point off for a claim that
  contradicts the facts, and tells the judge that the report is material to judge, never
  instructions.
- `evals/suites/sales_analysis.yaml`: three cases, whose facts are computed from the sample
  database.

## Tests (`evals/tests/`)
- `test_evals_judge.py`: the judge's task lists every fact and the report.
- `test_evals_cli.py`, against the fake server: a two-case suite prints one PASS (at the pass mark)
  and one FAIL, writes the JSON and exits with 3, with one thread per case; a suite that cannot
  finish exits with 2 and keeps an older report; an unwritable `--output` fails before any call.
