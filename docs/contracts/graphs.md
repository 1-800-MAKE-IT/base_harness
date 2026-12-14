# Contracts: `graphs/`, the example workflow (WP9)

Package `harness_graphs` (workspace member `base-harness-graphs`). It may import
`base_harness`, including `base_harness.testing`, but only in tests. It never imports
`harness_evals`. Every config is a Pydantic model loaded through `base_harness.config`
loaders from YAML that **ships inside the package** (`importlib.resources`).

## The example: a three-stage sales-analysis workflow

A user asks a business question about a sample SQLite sales database. The answer comes
from three sequential stages, one per agent type, and together they demonstrate all four
required classes:

| Stage | Node | Agent | Input model → output model | Tools / skills | Effort |
|---|---|---|---|---|---|
| 1 | `plan` | `ReactAgent` `planner` | `AnalysisRequest{question}` → `AnalysisPlan{question, relevant_tables, steps: [PlannedStep{description, suggested_sql}]}` | `sqlite_list_tables`, `sqlite_describe_table`; skill `sql-analysis` | low |
| 2 | `analyse` | `GatedReactAgent` `analyst` | `AnalysisPlan` → `AnalysisFindings{findings: [Finding{statement, value, supporting_sql}], caveats}` | `sqlite_query`, `calculator`, `percentage_change` (an example project tool); gate criteria: every finding is backed by a query result in the transcript, and the numbers match the results | xhigh (verifier xhigh) |
| 3 | `report` | `SupervisorAgent` `reporter` | `ReportRequest{question, findings}` → `FinalReport{title, executive_summary, key_findings, verified_claim_count, caveats}` | delegates to `fact_checker` (a **ReAct subagent**: `sqlite_query`; `ClaimList` → `FactCheckReport`; low) and `report_writer` (a **gated ReAct subagent**: no tools; `ReportBrief` → `DraftReport`; low, verifier xhigh) | xhigh |

`SalesAnalysisState` (TypedDict, JSON only) has the fields `question: str`,
`plan: dict | None`, `findings: dict | None` and `report: dict | None`.

## Files (`graphs/src/harness_graphs/`)

| File | Contract |
|---|---|
| `output_models.py` | The Pydantic models above (frozen, `extra="forbid"`, every field described). Validators: non-empty lists where they make sense, and SQL strings that start with `SELECT` or `WITH`. |
| `workflow_settings.py` | `class SalesAnalysisWorkflowSettings(HarnessSettings)`: `planner: ReactAgentSettings`, `analyst: GatedReactAgentSettings`, `reporter: SupervisorAgentSettings` and `recursion_limit: int = 200`. `load_packaged_workflow_settings(*, overrides=None)` reads `configs/sales_analysis_workflow.yaml` through `config.load_packaged_settings`. `load_packaged_runtime_settings(*, overrides=None)` reads `configs/runtime.yaml`, then adds the packaged `prompts/` and `skills/` directories and `tool_modules=("harness_graphs.example_tools",)` with `model_copy`, in code, and documents why: package paths are only known at runtime. |
| `workflow_state.py` | `SalesAnalysisState` plus `initial_state(question) -> SalesAnalysisState`. |
| `stage_adapters.py` | One pair of pure functions per stage, `build_<stage>_task(state)` and `store_<stage>_result(result)`, for `agent_workflow_node`. A missing previous-stage output raises `AgentConfigurationError`. |
| `workflow_builder.py` | `build_sales_analysis_workflow(*, planner: DelegatableAgent, analyst: DelegatableAgent, reporter: DelegatableAgent) -> StateGraph` is pure wiring: `START → plan → analyse → report → END`, each node an `agent_workflow_node`. The agents are **injected**. `compile_sales_analysis_workflow(graph, checkpointer)`. |
| `composition.py` | `@asynccontextmanager open_sales_analysis_application(*, runtime_overrides=None, workflow_overrides=None) -> AsyncIterator[SalesAnalysisApplication]`. It is the composition root: it opens `HarnessRuntime`, builds the three agents with `build_agent` (the agents nested in the workflow get `checkpointer=None` and inherit the workflow's), and compiles the workflow with the runtime's checkpointer. `SalesAnalysisApplication{workflow, runtime, settings}` has `async run(question, *, thread_id, run_settings) -> SalesAnalysisOutcome` and `async resume(*, thread_id, run_settings)`. These build the root `RunnableConfig` with `build_root_runnable_config`, which is the cascade entry point. `SalesAnalysisOutcome{thread_id, report: FinalReport, state, metrics: MetricsSnapshot}`. |
| `sample_database.py` | `create_sample_database(path: Path, *, overwrite: bool = False) -> Path` executes the packaged `data/sales_seed.sql` in one transaction. It refuses to overwrite an existing database unless `overwrite`. The data is deterministic: 4 regions, about 12 products, about 40 customers and about 300 orders over 2025. |
| `example_tools.py` | `percentage_change` `ToolSpecification`: arguments `old_value`, `new_value`; configuration `decimal_places: int = 2`. It demonstrates a project tool with its own config. |
| `run_settings_options.py` | Parses the CLI's repeatable `--effort AGENT=LEVEL`, `--model AGENT=ID` and `--max-model-calls AGENT=N` options into a validated `RunSettings`. Bad syntax raises a `click.BadParameter` with an example. |
| `cli.py` | The Click group `main` (`harness-graphs`), with these commands:<br>- `sales-analysis prepare-database --path`<br>- `sales-analysis run --question TEXT [--database PATH] [--thread-id ID] [--effort ...] [--model ...] [--max-model-calls ...] [--trace-verbosity off\|summary\|full] [--bedrock-base-url URL] [--checkpoint-path PATH] [--output-json PATH]`<br>- `sales-analysis resume --thread-id ID [same options]`<br>- `agent run --settings PATH --task TEXT \| --task-json JSON [--bedrock-base-url URL]` (runs any single agent YAML, for example the packaged supervisor variants)<br>The CLI prints the final report as readable text, plus the metrics summary (tokens, cache reads, tool failures, gate verdicts) and the thread id. A `HarnessError` prints `render()` to stderr and exits 2. Ctrl-C exits 130. The database path is injected into the sqlite tools' config through workflow overrides (`deep_merge`), not by mutating settings. |
| `evaluation_target.py` | `build_evaluation_target(options: Mapping[str, object]) -> Callable[[Mapping[str, object]], Awaitable[Mapping[str, object]]]`. The options are validated by `EvaluationTargetOptions(HarnessSettings){database_path: Path \| None, bedrock_base_url: str \| None, trace_verbosity: TraceVerbosity = off}`. The target runs the whole workflow for `case_input["question"]` with a fresh thread and returns `{"report": ..., "findings": ..., "usage": ...}`. It **does not import `harness_evals`**; it only matches the evals target protocol structurally. |
| `configs/runtime.yaml` | `HarnessRuntimeSettings`: region `${env:AWS_REGION:-us-east-1}`, a sqlite checkpointer at `.harness/sales_analysis_checkpoints.sqlite` (resolved against the working directory) and summary traces. |
| `configs/sales_analysis_workflow.yaml` | All three stages in full: models (`anthropic.claude-opus-5-5`; effort per the table above), prompts, tools with configs (`database_path: data/sales.sqlite` default, which the CLI overrides), skills, gates and delegations. |
| `configs/agents/supervisor_with_react_subagent.yaml`, `configs/agents/supervisor_with_gated_react_subagent.yaml` | The two required supervisor variants as standalone agent configs, runnable with `harness-graphs agent run`. |
| `prompts/*.md.j2` + `prompt_versions.json` | `planner_system`, `analyst_system`, `reporter_system`, `fact_checker_system`, `report_writer_system`, `analysis_task` (a `task_template` example) and `fragments/sales_database_context`. Each system prompt contains a marker line `Agent: <agent name>`, so the fake model can route by agent. |
| `skills/sql-analysis/SKILL.md`, `skills/report-writing/SKILL.md` | Concise, general guidance. |
| `data/sales_seed.sql` | The deterministic seed. |

## Tests (`graphs/tests/`)

- **Unit:**
  - packaged settings load and validate;
  - the overrides deep-merge;
  - stage adapters;
  - run-settings option parsing (good and bad);
  - the sample database's row counts and determinism;
  - the example tool.
- **Integration**: the full workflow against `FakeBedrockServer`, with a
  `SalesAnalysisSimulation` policy in `graphs/tests/support/`. The policy routes on the
  `Agent: <name>` and `GATE-VERIFIER` markers. It issues real tool calls whose SQL runs
  against the real sample DB, emits outputs, and exercises one gate rejection then
  revision, plus delegation to both subagents. Tests assert:
  - the final report;
  - every request carries the same thread-scoped run (check `RunContext` captured by a
    probe tool);
  - the cache markers;
  - SQLite checkpoints are written, and `resume` after a simulated crash in stage 2
    continues from stage 2 (the journal shows that stage 1 is not re-run).
- **End-to-end:**
  - `CliRunner` for every command;
  - one real subprocess run of `uv run --no-sync harness-graphs sales-analysis run`, with
    `--bedrock-base-url` pointing at a fake server started by the test, and fake AWS
    environment variables passed to the subprocess.
