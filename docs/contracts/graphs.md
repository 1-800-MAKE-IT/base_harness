# Contracts: `graphs/`, the example workflow (WP9)

Package `harness_graphs` (workspace member `base-harness-graphs`). It may import
`base_harness`. It imports `base_harness.testing` only in `simulation.py` (an example
package may ship its simulation) and in tests. It never imports `harness_evals`.

Every config is a strict Pydantic model loaded through the `base_harness.config`
pipeline, and every command names its configuration explicitly: a file
(`--config PATH`) or a config that **ships inside the package**, selected by name
(`--packaged-config NAME`, read through `importlib.resources`). `export-config` writes a
packaged config to a file for editing. Values that exist only at run time (the database
path, the package's own prompt and skill directories) are passed by the composition root
as typed values, never through the config files or the environment.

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
| `workflow_settings.py` | Settings models (all `HarnessSettings`; each default defined only here): `SalesAnalysisWorkflowSettings{planner: ReactAgentSettings, analyst: GatedReactAgentSettings, reporter: SupervisorAgentSettings, recursion_limit: int = 200}`; `SalesAnalysisConfiguration{runtime: HarnessRuntimeSettings = HarnessRuntimeSettings(), workflow: SalesAnalysisWorkflowSettings}`, the one document behind the `sales-analysis` commands; `AgentRunConfiguration{runtime: HarnessRuntimeSettings = HarnessRuntimeSettings(), agent: AgentSettings}`, the one document behind the `agent` commands. |
| `packaged_configurations.py` | `SalesAnalysisConfigurationName = Literal["sales_analysis"]` and `AgentConfigurationName = Literal["supervisor_with_react_subagent", "supervisor_with_gated_react_subagent"]`. `packaged_configuration_text(name) -> str`: `configs/<name>.yaml`, read unchanged with `config.read_packaged_configuration` (what `export-config` writes). `select_configuration[SettingsT: HarnessSettings](settings_type, *, packaged_name: str \| None, config_path: Path \| None) -> SettingsT`: the named packaged document (`config.parse_yaml_mapping` then `config.validate_settings`, with `describe_packaged_resource` as the source) or the file at `config_path` (`config.load_settings`); `None` means "not chosen". Exactly one must be given; otherwise it raises `ConfigurationError` whose hint names `--packaged-config` and `--config`. |
| `sales_database_tools.py` | `sales_database_tool_configurations(database_path: Path) -> ProvidedToolConfigurations` (R-F12 superseded). It resolves the path to an absolute one and raises `ConfigurationFileNotFoundError` when no file exists there (hint: run `harness-graphs sales-analysis prepare-database --path PATH`). It builds one `database = SqliteDatabaseConfiguration(database_path=...)` and returns `{"sqlite_list_tables": database, "sqlite_describe_table": database, "sqlite_query": SqliteQueryConfiguration(database=database)}` (composition, tools.md); every other field keeps its model default. The packaged YAML binds these three tools with `configuration: null`, so the database is never written in a config file. |
| `workflow_state.py` | `SalesAnalysisState`, `merge_prompt_version_labels(left, right) -> list[str]` (sorted union; a new list) and `initial_state(question) -> SalesAnalysisState`. |
| `stage_adapters.py` | One pair of pure functions per stage, `build_<stage>_task(state)` and `store_<stage>_result(result)`, for `agent_workflow_node`. A store function returns `{"<stage>": result.output_json, "prompt_version_labels": list(result.prompt_version_labels)}`. A missing previous-stage output raises `AgentConfigurationError`. |
| `workflow_builder.py` | `build_sales_analysis_workflow(*, planner: DelegatableAgent, analyst: DelegatableAgent, reporter: DelegatableAgent) -> StateGraph` is pure wiring: `START → plan → analyse → report → END`, each node an `agent_workflow_node`. The agents are **injected**. `compile_sales_analysis_workflow(graph, checkpointer)`. |
| `application_runtime.py` | `packaged_runtime_settings(runtime: HarnessRuntimeSettings) -> HarnessRuntimeSettings`: `config.updated_settings(runtime, {"prompt_directories": (*runtime.prompt_directories, <package prompts/>), "skill_directories": (*runtime.skill_directories, <package skills/>)})`. The configured directories come first, so an application can override a packaged template; the package directories are run-time values (only `importlib.resources` knows them), so no config file writes them. Shared by both composition roots. |
| `composition.py` | `@asynccontextmanager open_sales_analysis_application(configuration: SalesAnalysisConfiguration, *, provider: ModelProvider, database_path: Path, base_directory: Path, configure_process_logging: bool = True) -> AsyncIterator[SalesAnalysisApplication]`, the composition root. The `provider` is already opened and owned by the caller. It opens `HarnessRuntime.open(packaged_runtime_settings(configuration.runtime), provider=provider, base_directory=base_directory, provided_tool_configurations=sales_database_tool_configurations(database_path), ...)`, checks each stage tree with `runtime.validate_agent_tree` and all three together with `validate_unique_agent_names` (R-F28), builds the agents with `runtime.build_agent(..., nested=True)` (they inherit the workflow's checkpointer), and compiles the workflow with the runtime's checkpointer. `SalesAnalysisApplication{workflow, runtime, configuration}` has `async run(question, *, thread_id, run_settings: RunSettings) -> SalesAnalysisOutcome` and `async resume(*, thread_id, run_settings: RunSettings) -> SalesAnalysisOutcome`. Both call `build_root_runnable_config(thread_id=..., run_settings=..., recursion_limit=configuration.workflow.recursion_limit)` with a fresh run identifier: the cascade entry point. The run budget is `configuration.runtime.run_budget`, enforced by the runtime's ledger. `SalesAnalysisOutcome{thread_id, run_identifier, report: FinalReport, state, usage: TokenUsage, prompt_version_labels: tuple[str, ...], metrics: MetricsSnapshot}`, with `usage = metrics.usage_for(run_identifier, ())` and `metrics = metrics.snapshot(run_identifier)`. `@asynccontextmanager open_agent_application(configuration: AgentRunConfiguration, *, provider, database_path: Path \| None, base_directory: Path, configure_process_logging: bool = True) -> AsyncIterator[AgentApplication]` does the same for one agent (a top-level agent with the runtime's checkpointer): `database_path=None` means no provided tool configurations, so a `configuration: null` binding fails `validate_agent_tree` with a hint naming `--database`. `AgentApplication{agent, runtime, configuration}` has `async run(task, *, thread_id, run_settings: RunSettings) -> AgentResult[BaseModel]`. |
| `sample_database.py` | `create_sample_database(path: Path, *, overwrite: bool = False) -> Path` executes the packaged `data/sales_seed.sql` in one transaction and refuses to overwrite an existing database unless `overwrite`. Deterministic data: 4 regions, about 12 products, about 40 customers and about 300 orders over 2025. |
| `example_tools.py` | `percentage_change` `ToolSpecification`: arguments `old_value`, `new_value`; configuration `decimal_places: int = 2`. `TOOL_SPECIFICATIONS = (percentage_change,)`. It demonstrates a project tool with its own config. |
| `simulation.py` | `class SalesAnalysisSimulation`, a `SimulatedModelPolicy` (R-F13), importable by tests, the `demo` command and the evals tests. `__init__(*, reject_first_analysis: bool = True)`. It routes on the `Agent: <name>` and `GATE-VERIFIER` markers; issues real tool calls whose SQL runs against the real sample database; builds valid outputs from the tool results it reads in the request; rejects the analyst's first candidate once at the gate, then approves the revision; and delegates to both subagents. It is stateless (every answer derives from the request; the history shows whether the gate already rejected), so it is deterministic and safe under concurrent runs. It never answers judge requests (evals tests route those separately). |
| `run_settings_options.py` | Parses the CLI's repeatable `--effort TARGET=LEVEL`, `--model TARGET=ID` and `--max-model-calls TARGET=N` into a validated `RunSettings`. `TARGET` is an override target: an agent name, or `<agent>.gate` for its verifier (for example `--effort analyst.gate=high`). Bad syntax raises `click.BadParameter` with an example. |
| `cli.py` | The Click group `main` (`harness-graphs`), commands below the table. |
| `evaluation_target.py` | `@asynccontextmanager open_evaluation_target(options: Mapping[str, object], *, provider: ModelProvider) -> AsyncIterator[Callable[[Mapping[str, object]], Awaitable[Mapping[str, object]]]]` (R-F13). Options are validated with `config.validate_settings` into `EvaluationTargetOptions(HarnessSettings){packaged_config: SalesAnalysisConfigurationName \| None = None, config_path: Path \| None = None, database_path: Path, trace_verbosity: TraceVerbosity = TraceVerbosity.SILENT}`: exactly one of `packaged_config` and `config_path` is set (`None` means "not this selector"; the validator raises `ValueError` otherwise), and `database_path` is required. Relative paths resolve against the working directory. The `provider` is the one the evals process opened (it is never configured here). It selects the configuration with `select_configuration`, replaces `runtime.checkpointer` with `CheckpointerSettings(kind=CheckpointerKind.none)` and `runtime.observability` with one carrying `trace_verbosity` (each nested model rebuilt with `updated_settings`, then replaced whole), and opens **one** application per suite with that provider, `database_path`, the working directory as `base_directory` and `configure_process_logging=False`. The yielded target runs the whole workflow for `case_input["question"]` on a fresh thread with `RunSettings()` and returns `{"report": ..., "findings": ..., "usage": <TokenUsageDict>, "prompt_version_labels": [...]}`, with usage from `metrics.usage_for(run_identifier, ())`. It **does not import `harness_evals`**; it matches the evals target protocol structurally. |
| `configs/sales_analysis.yaml` | A `SalesAnalysisConfiguration` that writes only the required keys and the values that deliberately differ from the model defaults. `runtime:` a sqlite checkpointer at `.harness/sales_analysis_checkpoints.sqlite` and `tool_modules: [harness_graphs.example_tools]`. `workflow:` all three stages with `kind` on every agent, models (neutral ids, `claude-opus-5-5`; effort per the table above), prompt templates, tools, skills, gates and delegations. Every sqlite binding writes `configuration: null` (provided from `--database`). It names no provider: the provider comes from `--provider` or `--provider-config`. |
| `configs/supervisor_with_react_subagent.yaml`, `configs/supervisor_with_gated_react_subagent.yaml` | The two required supervisor variants as `AgentRunConfiguration` documents (same writing rule), runnable with `harness-graphs agent run`. A sqlite binding writes `configuration: null`. |
| `prompts/*.md.j2` + `prompt_versions.json` | `planner_system`, `analyst_system`, `reporter_system`, `fact_checker_system`, `report_writer_system`, `analysis_task` (a `task_template` example whose declared inputs are fields of `AnalysisPlan`) and `fragments/sales_database_context`. Each system prompt contains a marker line `Agent: <agent name>`, so the fake model can route by agent. |
| `skills/sql-analysis/SKILL.md`, `skills/report-writing/SKILL.md` | Concise, general guidance. |
| `data/sales_seed.sql` | The deterministic seed. |

The shape of `configs/sales_analysis.yaml` (abridged: one stage shown; the other stages
follow the same rule):

```yaml
runtime:
  checkpointer:
    kind: sqlite
    sqlite_path: .harness/sales_analysis_checkpoints.sqlite
  tool_modules: [harness_graphs.example_tools]
workflow:
  planner:
    kind: react
    name: planner
    role_description: Plans the SQL analysis needed to answer a business question.
    output_model: harness_graphs.output_models:AnalysisPlan
    input_model: harness_graphs.output_models:AnalysisRequest
    model:
      model_identifier: claude-opus-5-5
      effort: low
    prompts:
      system_template: planner_system
    tools:
      - name: sqlite_list_tables
        configuration: null
      - name: sqlite_describe_table
        configuration: null
    skills: [sql-analysis]
  analyst: ...
  reporter: ...
```

**`cli.py` commands.** Configuration selection is always explicit: exactly one of
`--config PATH` or `--packaged-config NAME` (`sales_analysis` for the `sales-analysis`
commands; a supervisor variant name for the `agent` commands), resolved with
`select_configuration`. No CLI option has a default that mirrors a settings default:
an optional override that is absent leaves the configured value unchanged.
- `export-config (--packaged-config NAME | --provider anthropic|bedrock) --output PATH`:
  writes the packaged config (`packaged_configuration_text`) or the provider preset
  (`providers.provider_preset_text`) unchanged; an existing file at `--output` raises
  `ConfigurationError`.
- `sales-analysis prepare-database --path PATH`
- `sales-analysis run --question TEXT (--config PATH | --packaged-config sales_analysis) (--provider anthropic|bedrock | --provider-config PATH) --database PATH [--thread-id ID] [--effort ...] [--model ...] [--max-model-calls ...] [--trace-verbosity silent|summary|full] [--checkpoint-path PATH] [--output-json PATH]`.
  An absent `--thread-id` means a new thread. `--trace-verbosity` and
  `--checkpoint-path`, when given, replace `runtime.observability` and
  `runtime.checkpointer` (a sqlite checkpointer at that path) through `updated_settings`.
- `sales-analysis resume --thread-id ID` with the same options as `run` except
  `--question`.
- `sales-analysis demo --question TEXT --provider anthropic|bedrock (--config PATH | --packaged-config sales_analysis) [--trace-verbosity ...]`:
  inside `applied_fake_credentials()`, starts an in-process
  `FakeClaudeServer(SalesAnalysisSimulation())`, loads the preset
  (`load_provider_preset(name)`) and builds its settings with `config.updated_settings`:
  `base_url=server.base_url_for(surface)` (`anthropic` for the Anthropic preset,
  `bedrock_mantle` for the Bedrock preset) and, for Bedrock, `aws_region=server.region`
  passed explicitly, so nothing depends on the environment or on the order of
  environment changes. It then opens the provider, always creates a fresh sample
  database in a temporary directory (the demo has no `--database`), replaces the
  checkpointer with a memory checkpointer, and runs the real workflow, so a user can
  watch a full trace without any credentials.
- `sales-analysis validate (--config PATH | --packaged-config sales_analysis) --database PATH`:
  checks every stage tree (`validate_agent_tree` with the provided sqlite
  configurations, and the tool registry and skill catalogue built from the runtime
  settings as `HarnessRuntime.open` builds them) and cross-stage name uniqueness,
  without calling any model and without a provider.
- `agent run (--config PATH | --packaged-config NAME) (--task TEXT | --task-json JSON) (--provider anthropic|bedrock | --provider-config PATH) [--database PATH]`:
  runs one agent document, for example a packaged supervisor variant. An absent
  `--database` means no provided tool configurations.
- `agent validate (--config PATH | --packaged-config NAME) [--database PATH]`:
  `validate_agent_tree` for one agent document, with no provider.

**Providers.** Every command that calls a model **requires** exactly one of
`--provider anthropic|bedrock` (a packaged preset) or `--provider-config PATH` (a
`ProviderSettingsDocument` YAML), resolved with `providers.select_provider_settings`.
The CLI opens the provider with `async with build_model_provider(settings)` around the
whole command and injects it into the composition root. There is no default provider.

**The database.** `--database PATH` is required wherever the sales workflow is built
(`run`, `resume`, `validate`). The CLI passes it to the composition root as a typed
`Path`, and `sales_database_tool_configurations` turns it into the sqlite tools' typed
configurations (absolute path; a missing file fails at once with a hint to run
`prepare-database`). Nothing goes through the environment or interpolation, and no
config file is rewritten. The CLI passes the working directory as `base_directory`, so
relative paths in a config (such as the checkpoint path) resolve against it.

The CLI prints the final report as readable text, the metrics summary (tokens, cache
reads, retries, tool failures, gate verdicts), the estimated cost from
`provider.price_table.cost_of_usage_by_model(metrics.usage_by_model())` (or
"unpriced"), and the thread id. A `HarnessError` prints `render()` to stderr and exits 2.
Ctrl-C exits 130.

## Tests (`graphs/tests/`)

- **Unit:** the three packaged configs load and validate; `select_configuration`
  (a name, a path, neither and both); `export-config` writes the packaged text unchanged
  and refuses to overwrite; `sales_database_tool_configurations` (absolute path,
  missing file); `packaged_runtime_settings` keeps the configured directories first;
  stage adapters and the label reducer; run-settings option parsing (good, bad, and
  `.gate` targets); the sample database's row counts and determinism; the example tool;
  the simulation's routing.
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
- **End-to-end:** `CliRunner` for every command (`export-config`, `demo` with both
  presets and both `validate` commands included); a missing or doubled provider option
  fails with the `select_provider_settings` hint; a missing or doubled config option
  fails with the `select_configuration` hint; a missing `--database` fails; one real
  subprocess run of
  `uv run --no-sync harness-graphs sales-analysis run --packaged-config sales_analysis --provider-config PATH --database PATH`,
  where the provider config file points `base_url` at a fake server started by the
  test, the subprocess inherits the test safety net's environment, and the database is
  in `tmp_path` while the working directory is elsewhere.
