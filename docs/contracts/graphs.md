# Contracts: `graphs/`, the example workflow (WP9)

Package `harness_graphs` (workspace member `base-harness-graphs`). It may import
`base_harness`. It imports `base_harness.testing` only in `simulation.py` (an example
package may ship its simulation) and in tests. It never imports `harness_evals`. Every
config is a Pydantic model loaded through `base_harness.config` loaders from YAML that
**ships inside the package** (`importlib.resources`).

## The example: a three-stage sales-analysis workflow

A user asks a business question about a sample SQLite sales database. The answer comes
from three sequential stages, one per agent type, and together they demonstrate all four
required classes:

| Stage | Node | Agent | Input model → output model | Tools / skills | Effort |
|---|---|---|---|---|---|
| 1 | `plan` | `ReactAgent` `planner` | `AnalysisRequest{question}` → `AnalysisPlan{question, relevant_tables, steps: [PlannedStep{description, suggested_sql}]}` | `sqlite_list_tables`, `sqlite_describe_table`; skill `sql-analysis` | low |
| 2 | `analyse` | `GatedReactAgent` `analyst` | `AnalysisPlan` → `AnalysisFindings{findings: [Finding{statement, value, supporting_sql}], caveats}` | `sqlite_query`, `calculator`, `percentage_change` (an example project tool); gate criteria: every finding is backed by a query result in the transcript, and the numbers match the results | xhigh (verifier xhigh) |
| 3 | `report` | `SupervisorAgent` `reporter` | `ReportRequest{question, findings}` → `FinalReport{title, executive_summary, key_findings, verified_claim_count, caveats}` | delegates to `fact_checker` (a **ReAct subagent**: `sqlite_query`; `ClaimList` → `FactCheckReport`; low) and `report_writer` (a **gated ReAct subagent**: no tools; `ReportBrief` → `DraftReport`; low, verifier xhigh) | xhigh |

`SalesAnalysisState` (TypedDict, JSON only): `question: str`, `plan: dict | None`,
`findings: dict | None`, `report: dict | None` and
`prompt_version_labels: Annotated[list[str], merge_prompt_version_labels]`.

## Files (`graphs/src/harness_graphs/`)

| File | Contract |
|---|---|
| `output_models.py` | The Pydantic models above (frozen, `extra="forbid"`, every field described; lists as tuples). Validators (raising `ValueError`): non-empty sequences where they make sense, and SQL strings that start with `SELECT` or `WITH`. |
| `workflow_settings.py` | `class SalesAnalysisWorkflowSettings(HarnessSettings)`: `planner: ReactAgentSettings`, `analyst: GatedReactAgentSettings`, `reporter: SupervisorAgentSettings`, `recursion_limit: int = 200`. `load_packaged_workflow_settings(*, overrides=None, environment=None)` reads `configs/sales_analysis_workflow.yaml` through `config.load_packaged_settings`. `load_packaged_runtime_settings(*, overrides=None, environment=None)` reads `configs/runtime.yaml`, then adds the packaged `prompts/` and `skills/` directories and `tool_modules=("harness_graphs.example_tools",)` with `config.updated_settings`, and documents why: package paths are only known at runtime. |
| `workflow_state.py` | `SalesAnalysisState`, `merge_prompt_version_labels(left, right) -> list[str]` (sorted union; a new list) and `initial_state(question) -> SalesAnalysisState`. |
| `stage_adapters.py` | One pair of pure functions per stage, `build_<stage>_task(state)` and `store_<stage>_result(result)`, for `agent_workflow_node`. A store function returns `{"<stage>": result.output_json, "prompt_version_labels": list(result.prompt_version_labels)}`. A missing previous-stage output raises `AgentConfigurationError`. |
| `workflow_builder.py` | `build_sales_analysis_workflow(*, planner: DelegatableAgent, analyst: DelegatableAgent, reporter: DelegatableAgent) -> StateGraph` is pure wiring: `START → plan → analyse → report → END`, each node an `agent_workflow_node`. The agents are **injected**. `compile_sales_analysis_workflow(graph, checkpointer)`. |
| `composition.py` | `@asynccontextmanager open_sales_analysis_application(*, provider: ModelProvider, runtime_overrides=None, workflow_overrides=None, environment: Mapping[str, str] \| None = None, configure_process_logging: bool = True) -> AsyncIterator[SalesAnalysisApplication]`, the composition root. The `provider` is already opened and owned by the caller. It loads both settings files (passing `environment` to the loaders), opens `HarnessRuntime.open(..., provider=provider)`, checks each stage tree with `runtime.validate_agent_tree` and all three together with `validate_unique_agent_names` (R-F28), builds the agents with `runtime.build_agent(..., nested=True)` (they inherit the workflow's checkpointer), and compiles the workflow with the runtime's checkpointer. `SalesAnalysisApplication{workflow, runtime, settings}` has `async run(question, *, thread_id, run_settings: RunSettings \| None = None) -> SalesAnalysisOutcome` and `async resume(*, thread_id, run_settings=None) -> SalesAnalysisOutcome`. Both call `runtime.build_run_settings(run_settings)` (fills the default run budget) and `build_root_runnable_config` with a fresh run identifier: the cascade entry point. `SalesAnalysisOutcome{thread_id, run_identifier, report: FinalReport, state, usage: TokenUsage, prompt_version_labels: tuple[str, ...], metrics: MetricsSnapshot}`, with `usage = metrics.usage_for(run_identifier, ())` and `metrics = metrics.snapshot(run_identifier)`. |
| `sample_database.py` | `create_sample_database(path: Path, *, overwrite: bool = False) -> Path` executes the packaged `data/sales_seed.sql` in one transaction and refuses to overwrite an existing database unless `overwrite`. Deterministic data: 4 regions, about 12 products, about 40 customers and about 300 orders over 2025. |
| `example_tools.py` | `percentage_change` `ToolSpecification`: arguments `old_value`, `new_value`; configuration `decimal_places: int = 2`. `TOOL_SPECIFICATIONS = (percentage_change,)`. It demonstrates a project tool with its own config. |
| `simulation.py` | `class SalesAnalysisSimulation`, a `SimulatedModelPolicy` (R-F13), importable by tests, the `demo` command and the evals tests. `__init__(*, reject_first_analysis: bool = True)`. It routes on the `Agent: <name>` and `GATE-VERIFIER` markers; issues real tool calls whose SQL runs against the real sample database; builds valid outputs from the tool results it reads in the request; rejects the analyst's first candidate once at the gate, then approves the revision; and delegates to both subagents. It is stateless (every answer derives from the request; the history shows whether the gate already rejected), so it is deterministic and safe under concurrent runs. It never answers judge requests (evals tests route those separately). |
| `run_settings_options.py` | Parses the CLI's repeatable `--effort TARGET=LEVEL`, `--model TARGET=ID` and `--max-model-calls TARGET=N` into a validated `RunSettings`. `TARGET` is an override target: an agent name, or `<agent>.gate` for its verifier (for example `--effort analyst.gate=high`). Bad syntax raises `click.BadParameter` with an example. |
| `cli.py` | The Click group `main` (`harness-graphs`), commands below the table. |
| `evaluation_target.py` | `@asynccontextmanager open_evaluation_target(options: Mapping[str, object], *, provider: ModelProvider) -> AsyncIterator[Callable[[Mapping[str, object]], Awaitable[Mapping[str, object]]]]` (R-F13). Options are validated with `config.validate_settings` into `EvaluationTargetOptions(HarnessSettings){database_path: Path \| None = None, trace_verbosity: TraceVerbosity = TraceVerbosity.OFF}`. The `provider` is the one the evals process opened (it is never configured here). It opens **one** application per suite with that provider, with the checkpointer forced to `none` and `configure_process_logging=False` (the database path goes in through `environment`). The yielded target runs the whole workflow for `case_input["question"]` on a fresh thread and returns `{"report": ..., "findings": ..., "usage": <TokenUsageDict>, "prompt_version_labels": [...]}`, with usage from `metrics.usage_for(run_identifier, ())`. It **does not import `harness_evals`**; it matches the evals target protocol structurally. |
| `configs/runtime.yaml` | `HarnessRuntimeSettings`: a sqlite checkpointer at `.harness/sales_analysis_checkpoints.sqlite` (resolved against the working directory) and summary traces. It names no provider: the provider comes from `--provider` or `--provider-config`. |
| `configs/sales_analysis_workflow.yaml` | All three stages in full, with `kind` on every agent: models (neutral ids, `claude-opus-5-5`; effort per the table above), prompts, tools with configs, skills, gates and delegations. Every sqlite tool uses `database_path: ${env:HARNESS_SALES_DATABASE:-data/sales.sqlite}` (R-F12); the relative default resolves against the working directory when the tool runs (documented in the README). |
| `configs/agents/supervisor_with_react_subagent.yaml`, `configs/agents/supervisor_with_gated_react_subagent.yaml` | The two required supervisor variants as standalone agent configs, runnable with `harness-graphs agent run`. |
| `prompts/*.md.j2` + `prompt_versions.json` | `planner_system`, `analyst_system`, `reporter_system`, `fact_checker_system`, `report_writer_system`, `analysis_task` (a `task_template` example whose declared inputs are fields of `AnalysisPlan`) and `fragments/sales_database_context`. Each system prompt contains a marker line `Agent: <agent name>`, so the fake model can route by agent. |
| `skills/sql-analysis/SKILL.md`, `skills/report-writing/SKILL.md` | Concise, general guidance. |
| `data/sales_seed.sql` | The deterministic seed. |

**`cli.py` commands.**
- `sales-analysis prepare-database --path`
- `sales-analysis run --question TEXT (--provider anthropic|bedrock | --provider-config PATH) [--database PATH] [--thread-id ID] [--effort ...] [--model ...] [--max-model-calls ...] [--trace-verbosity off|summary|full] [--checkpoint-path PATH] [--output-json PATH]`
- `sales-analysis resume --thread-id ID [same options]`
- `sales-analysis demo --question TEXT --provider anthropic|bedrock [--database PATH] [--trace-verbosity ...]`:
  inside `applied_fake_credentials()`, starts an in-process
  `FakeClaudeServer(SalesAnalysisSimulation())`, loads the preset
  (`load_provider_preset(name)`) and builds its settings with `config.updated_settings`:
  `base_url=server.base_url_for(surface)` (`anthropic` for the Anthropic preset,
  `bedrock_mantle` for the Bedrock preset) and, for Bedrock, `aws_region=server.region`
  passed explicitly, so nothing depends on the environment or on the order of
  environment changes. It then opens the provider, creates the sample
  database in a temporary directory unless `--database` is given, and runs the real
  workflow against it (memory checkpointer), so a user can watch a full trace without
  any credentials.
- `sales-analysis validate`: loads the packaged workflow and checks every stage tree
  (`validate_agent_tree`) and cross-stage name uniqueness, without calling any model
  and without a provider.
- `agent run --settings PATH --task TEXT | --task-json JSON (--provider anthropic|bedrock | --provider-config PATH)`:
  runs any single agent YAML, for example the packaged supervisor variants.
- `agent validate --settings PATH`: `validate_agent_tree` for one agent YAML, with no
  provider.

**Providers.** Every command that calls a model **requires** exactly one of
`--provider anthropic|bedrock` (a packaged preset) or `--provider-config PATH` (a
`ProviderSettingsDocument` YAML), resolved with `providers.select_provider_settings`.
The CLI opens the provider with `async with build_model_provider(settings)` around the
whole command and injects it into `open_sales_analysis_application`. There is no default
provider.

`--database PATH` is resolved to an absolute path and passed to the loaders as
`environment={**os.environ, "HARNESS_SALES_DATABASE": str(path)}` (R-F12); settings are
never mutated and no tool list is restated in overrides. The CLI prints the final report
as readable text, the metrics summary (tokens, cache reads, retries, tool failures, gate
verdicts), the estimated cost from `provider.price_table.cost_of_usage_by_model(metrics.usage_by_model())`
(or "unpriced"), and the thread id. A `HarnessError` prints `render()` to stderr and
exits 2.
Ctrl-C exits 130.

## Tests (`graphs/tests/`)

- **Unit:** packaged settings load and validate; overrides deep-merge; the database path
  arriving through `environment`; stage adapters and the label reducer; run-settings
  option parsing (good, bad, and `.gate` targets); the sample database's row counts and
  determinism; the example tool; the simulation's routing.
- **Integration:** the full workflow against `FakeClaudeServer` (protocol validation on)
  on the `anthropic` surface, with `harness_graphs.simulation.SalesAnalysisSimulation`.
  Tests assert:
  - the final report, `outcome.usage` equal to the sum of the run's model calls, and the
    prompt version labels of all stages;
  - every request carries the same thread-scoped run (check the `RunContext` captured by
    a probe tool);
  - the cache markers;
  - SQLite checkpoints are written, and `resume` after a simulated crash in stage 2
    continues from stage 2 (the journal shows that stage 1 is not re-run);
  - two concurrent runs on one application keep their usage apart;
  - duplicate agent names across stages are rejected;
  - one smoke run of the workflow on `bedrock_mantle` and one on `bedrock_runtime`.
- **End-to-end:** `CliRunner` for every command, `demo` (both presets) and both
  `validate` commands included; a missing or doubled provider option fails with the
  `select_provider_settings` hint; one real subprocess run of
  `uv run --no-sync harness-graphs sales-analysis run --provider-config PATH`, where the
  provider config file points `base_url` at a fake server started by the test, the
  subprocess inherits the test safety net's environment, and a `--database` in
  `tmp_path` is used while the working directory is elsewhere.
