# Contract: `graphs/` (`harness_graphs`), the example workflow

A three-stage sequential LangGraph workflow with the agent types in a row. It shows how the
classes are built in code, configured with packaged YAML, given their dependencies, and how one
run setting cascades through `RunnableConfig`.

| Stage | Agent | Output model |
|---|---|---|
| plan | `ReactAgent` | `AnalysisPlan` |
| analyse | `SupervisorAgent`, with a `ReactAgent` subagent `sql_analyst` that has the `sqlite_query` tool and the `sql-style` skill | `Analysis` |
| report | `GatedReactAgent` | `Report` |

It imports `base_harness`, `click`, `langgraph` and the standard library, and never
`base_harness.testing` (its tests may).

## Modules (`graphs/src/harness_graphs/`)

### `output_models.py`
Every model is a `HarnessDataModel`: `AnalysisPlan{questions}` (1 to 5 questions),
`SqlFindings{answer, queries}`, `Finding{question, answer}`, `Analysis{findings}` (at least one)
and `Report{title, summary, key_points}` (at least one key point).

### `workflow_settings.py`
- `WorkflowSettings(HarnessSettings)`: `runtime: RuntimeSettings`; `planner`, `analyst`,
  `sql_analyst` and `reporter`, each an `AgentSettings`; `reporter_gate: GateSettings`.
- `load_workflow_settings()` loads the packaged `configs/sales_analysis.yaml`.
- `graphs_prompt_directory()` and `graphs_skills_directory()` return the packaged folders.

### `workflow_state.py`
`SalesAnalysisState(TypedDict)`: `question`, and `plan`, `analysis` and `report`, each a JSON
object or `None`. `initial_state(question)` starts the three results as `None`.

### `workflow_builder.py`
- `planner_task`, `analyst_task` and `reporter_task` give each stage's task text from the state:
  the question, plus the plan for the analyst and the findings for the reporter, as indented JSON.
- `build_sales_analysis_workflow(*, planner, analyst, reporter, checkpointer)` wires
  `START → plan → analyse → report → END`. Each node is an `agent_workflow_node` that stores its
  agent's `output_json` under its key.

### `composition.py`, the composition root
- `build_agents(settings, dependencies)` constructs the planner, the analyst over its
  `sql_analyst` subagent, and the gated reporter.
- `open_sales_analysis(settings, provider_settings, *, database_path, extra_prompt_directories)`
  is an async context manager that yields `(harness, workflow)`. It is the one place that
  assembles the workflow; the evals use it too. The database path is a run-time value, so it
  reaches the `sqlite_query` tool from here and not from the YAML.
- `run_sales_analysis(*, question, settings, provider_settings, database_path, run_settings) ->
  WorkflowRunResult{report, metrics}` runs one question on a new thread.

### `sample_database.py`
`create_sample_database(path)` creates a new SQLite file; an existing one raises
`FileExistsError`. It holds 8 products and 48 sales (every product × 3 regions × 2 months), with
quantities from a formula: no randomness, because the eval suite's expected facts are computed from
these rows. The module docstring has the tables.

### `cli.py`
- `create-sample-database PATH` creates the database and prints its path.
- `run QUESTION --provider-config PATH --database PATH [--run-label TEXT] [--model MODEL_ID]`
  prints the report's title, summary and key points, a blank line, then the usage per model, as
  UTF-8 bytes. `--model` reaches every agent and subagent through the cascade; the verifier keeps
  its own model.
- A `HarnessError` prints `error.render()` to stderr and exits with code 1. Every other exception
  propagates raw. No option has a default value.

## Files that ship with it
- `configs/sales_analysis.yaml`: the workflow's settings.
- `prompts/`: `sql_analyst_system.md.j2` is the library's `react_agent_system.md.j2` text plus the
  fragment `sales_schema_hint.md.j2`, which names the two tables and their columns.
  `prompt_versions.json` is written by `base-harness-prompts record`.
- `skills/sql-style/SKILL.md`: the SQL style the analyst can load.
- `graphs/configs/providers/anthropic.yaml` and `bedrock.yaml`: one provider config each. They are
  repository files, not packaged.

## Tests (`graphs/tests/`)
- `test_graphs_sample_database.py`: the products are the 8 written-out rows; the sales count, one
  quantity and the units per region are right.
- `test_graphs_cli.py`, against the fake server, one script per agent:
  1. `run` prints the report and the usage; the analyst gets the question and the plan and
     delegates; the subagent's SQL returns real rows; the reporter gets the question and findings;
  2. `--model` reaches every agent and subagent but not the verifier;
  3. a `HarnessError` is readable on stderr and exits with code 1.
