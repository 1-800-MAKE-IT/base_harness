# Contract: `graphs/` (`harness_graphs`), the example workflow (WP-N6)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

**Purpose (brief):** a three-stage sequential LangGraph workflow with the three agent
types in a row. It shows how the classes are instantiated, configured with packaged
YAML, given their dependencies, and how config cascades through `RunnableConfig`.

| Stage | Agent | Output model |
|---|---|---|
| plan | `ReactAgent` | `AnalysisPlan` |
| analyse | `SupervisorAgent`, with a `ReactAgent` subagent `sql_analyst` that has the `sqlite_query` tool and the `sql-style` skill | `Analysis` |
| report | `GatedReactAgent` | `Report` |

Package files (`graphs/src/harness_graphs/`): the 7 modules below, plus `configs/`,
`prompts/`, `skills/` and `__init__.py`. Nothing else, and **no simulation mode** (L6).
It imports `base_harness`, `click` and the standard library. It never imports
`base_harness.testing` (tests may).

### `output_models.py` (target 50 lines)
Every model here is a `HarnessDataModel`:
- `AnalysisPlan{questions: tuple[str, ...] = Field(min_length=1, max_length=5, description="Data questions that answer the user's question.")}`.
- `SqlFindings{answer: str, queries: tuple[str, ...]}`.
- `Finding{question: str, answer: str}`.
- `Analysis{findings: tuple[Finding, ...] = Field(min_length=1)}`.
- `Report{title: str, summary: str, key_points: tuple[str, ...] = Field(min_length=1)}`.

### `workflow_settings.py` (target 50 lines)
```python
class WorkflowSettings(HarnessSettings):
    runtime: RuntimeSettings = Field(description="Observability, logging, checkpointer and run budget.")
    planner: AgentSettings = Field(description="Stage 1: the planning ReactAgent.")
    analyst: AgentSettings = Field(description="Stage 2: the supervisor.")
    sql_analyst: AgentSettings = Field(description="The supervisor's ReactAgent subagent.")
    reporter: AgentSettings = Field(description="Stage 3: the gated reporter.")
    reporter_gate: GateSettings = Field(description="The reporter's single verifier call.")

def load_workflow_settings() -> WorkflowSettings
    # load_packaged_settings("harness_graphs.configs", "sales_analysis.yaml", WorkflowSettings)
def graphs_prompt_directory() -> Path   # Path(str(importlib.resources.files("harness_graphs") / "prompts"))
def graphs_skills_directory() -> Path   # Path(str(importlib.resources.files("harness_graphs") / "skills"))
```

### `workflow_state.py` (target 40 lines)
```python
class SalesAnalysisState(TypedDict):
    question: str
    plan: dict[str, object] | None
    analysis: dict[str, object] | None
    report: dict[str, object] | None

def initial_state(question: str) -> SalesAnalysisState   # the three results start as None
```

### `workflow_builder.py` (target 80 lines)
- `planner_task(state) -> str`: `f"Question from the user: {state['question']}"`.
- `analyst_task(state) -> str`:
  `f"Question: {state['question']}\n\nAnalysis plan (JSON):\n{json.dumps(state['plan'], indent=2, sort_keys=True)}"`.
- `reporter_task(state) -> str`:
  `f"Question: {state['question']}\n\nFindings (JSON):\n{json.dumps(state['analysis'], indent=2, sort_keys=True)}"`.
- `build_sales_analysis_workflow(*, planner: Agent, analyst: Agent, reporter: Agent, checkpointer: BaseCheckpointSaver[str] | None) -> CompiledStateGraph`
  wires `START → plan → analyse → report → END`.
  - Each node is `agent_workflow_node(agent, task_from_state=<task function>, update_from_result=lambda result: {"<key>": result.output_json})`,
    with the keys `plan`, `analysis` and `report`.
  - It compiles with `checkpointer`.

### `composition.py` (target 100 lines), the composition root
```python
def build_agents(settings: WorkflowSettings, dependencies: AgentDependencies) -> tuple[Agent, Agent, Agent]
    # planner = ReactAgent(settings.planner, output_model=AnalysisPlan, dependencies=...)
    # sql_analyst = ReactAgent(settings.sql_analyst, output_model=SqlFindings, dependencies=...)
    # analyst = SupervisorAgent(settings.analyst, subagents=[sql_analyst], output_model=Analysis, dependencies=...)
    # reporter = GatedReactAgent(settings.reporter, settings.reporter_gate, output_model=Report, dependencies=...)

@asynccontextmanager
async def open_sales_analysis(settings: WorkflowSettings, provider_settings: ProviderSettings, *,
                              database_path: Path, extra_prompt_directories: Sequence[Path],
                              ) -> AsyncIterator[tuple[Harness, CompiledStateGraph]]

@dataclass(frozen=True, slots=True)
class WorkflowRunResult:
    report: Report
    metrics: MetricsSnapshot

async def run_sales_analysis(*, question: str, settings: WorkflowSettings, provider_settings: ProviderSettings,
                             database_path: Path, run_settings: RunSettings) -> WorkflowRunResult
```
`open_sales_analysis` is the one place that assembles the workflow; the evals use it too.
1. `async with open_harness(...) as harness`, with:
   - `tool_definitions=()`;
   - `provided_tool_configurations={ToolName("sqlite_query"): SqliteQueryConfiguration(database_path=database_path)}`
     (a run-time value, so it comes from the CLI and not from the YAML);
   - `prompt_directories=[*extra_prompt_directories, graphs_prompt_directory()]`;
   - `skills_directory=graphs_skills_directory()`;
   - `git_commit=git_commit_of(Path(__file__).parent)`.
2. It yields `harness` and
   `build_sales_analysis_workflow(..., checkpointer=harness.checkpointer)` over `build_agents`.

`run_sales_analysis` does these steps in order, inside `open_sales_analysis(..., extra_prompt_directories=())`:
1. `config = harness.root_config(thread_id=new_thread_id(), run_settings=run_settings)`, then
   `final = await workflow.ainvoke(initial_state(question), config)`.
2. It returns `WorkflowRunResult(Report.model_validate_json(json.dumps(final["report"]), strict=True), harness.metrics.finish_run(read_run_context(config).run_identifier))`.

### `sample_database.py` (target 90 lines)
`create_sample_database(path: Path) -> None` creates a new SQLite file.
- An existing file raises `FileExistsError` (raw).
- It has two tables:
  - `products(id INTEGER PRIMARY KEY, name TEXT, category TEXT, unit_price REAL)`, with
    exactly these 8 rows (the eval suite's golden facts are computed from them):
    `(1, Desk Lamp, lighting, 24.0)`, `(2, Floor Lamp, lighting, 59.0)`,
    `(3, Office Chair, furniture, 149.0)`, `(4, Standing Desk, furniture, 399.0)`,
    `(5, Notebook, stationery, 3.5)`, `(6, Gel Pen, stationery, 1.5)`,
    `(7, Monitor, electronics, 189.0)`, `(8, Keyboard, electronics, 49.0)`;
  - `sales(id INTEGER PRIMARY KEY, product_id INTEGER REFERENCES products(id), region TEXT, sale_date TEXT, quantity INTEGER)`,
    with 48 deterministic rows: every product × the regions `north, south, east` × the
    months `2026-01-15` and `2026-02-15`, with quantity `(product_id * 7 + region_index * 3 + month_index * 5) % 20 + 1`
    (`region_index` 0–2 in that order, `month_index` 0–1). The ids are assigned in the
    order product, then region, then month.

No randomness.

### `cli.py` (target 110 lines), with Click
- `main` is the `click.group()`.
- `create-sample-database PATH` calls `create_sample_database` and prints the path.
- `run QUESTION --provider-config PATH --database PATH [--run-label TEXT] [--model MODEL_ID]`.
  `--provider-config` and `--database` are required
  `click.Path(exists=True, dir_okay=False, path_type=Path)` options; the other two are
  optional strings whose absence is `None`. It does these steps in order:
  1. `settings = load_workflow_settings()`, and
     `provider_settings = load_settings(provider_config, ProviderSettingsDocument).provider`.
  2. `run_settings = RunSettings(run_label=run_label, default_overrides=AgentRuntimeOverrides(model_identifier=validate_model_identifier(model) if model else None))`.
     This is the cascade demo: one flag reaches every agent and subagent through
     `RunnableConfig`.
  3. `asyncio.run(run_sales_analysis(...))`.
  4. It prints the report title, the summary and the key points as `- ` lines, then a
     blank line, then `metrics.summary_lines()`, in one `click.echo` of UTF-8 bytes (a
     redirected Windows stdout uses the system code page, which cannot encode every
     character of a paid report).
  - A `HarnessError` prints `error.render()` to stderr (`click.echo(..., err=True)`) and
    exits with code 1 (`raise SystemExit(1) from error`). Every other exception
    propagates.
- No option has a default value except the documented `None` meanings above.

### Packaged data
- `configs/__init__.py` (empty) and `configs/sales_analysis.yaml`, exactly (plus a
  header comment pointing to `workflow_settings.py`):
  ```yaml
  runtime:
    checkpointer: {kind: memory}
    run_budget: {max_model_calls: 60, max_output_tokens: 200000}
  planner:
    name: planner
    description: Turns the user's question into a short list of data questions.
    model: {model_identifier: claude-sonnet-5-6}
    system_prompt: react_agent_system
  analyst:
    name: analyst
    description: Answers each data question by delegating SQL work to the sql_analyst subagent.
    model: {model_identifier: claude-sonnet-5-6}
    system_prompt: react_agent_system
  sql_analyst:
    name: sql_analyst
    description: Answers one data question with read-only SQL on the sales database.
    model: {model_identifier: claude-haiku-5-5}
    system_prompt: sql_analyst_system
    tools: [{name: sqlite_query}]
    skills: [sql-style]
  reporter:
    name: reporter
    description: Writes a short report that answers the user's question from the findings.
    model: {model_identifier: claude-sonnet-5-6}
    system_prompt: react_agent_system
  reporter_gate:
    model: {model_identifier: claude-sonnet-5-6}
    system_prompt: gate_verifier_system
    review_prompt: gate_review
  ```
- `prompts/sql_analyst_system.md.j2` is the library's `react_agent_system.md.j2` text
  (agents.md), with a blank line and the line
  `{% include "fragments/sales_schema_hint.md.j2" %}` inserted before its
  `{% if skills_index %}` line.
- `prompts/fragments/sales_schema_hint.md.j2`, exactly:
  ```
  The database has two tables: products (id, name, category, unit_price) and sales (id,
  product_id, region, sale_date, quantity). Check the schema with
  `SELECT sql FROM sqlite_master` before your first query.
  ```
- `prompts/prompt_versions.json`, written by
  `uv run base-harness-prompts record graphs/src/harness_graphs/prompts`. The hook line
  becomes
  `exec uv run --no-sync base-harness-prompts check src/base_harness/prompt_templates graphs/src/harness_graphs/prompts`.
- `skills/sql-style/SKILL.md`, exactly:
  ```
  ---
  name: sql-style
  description: SQLite query style for the sales database.
  ---
  - Name the columns you select; never use SELECT *.
  - Use GROUP BY with every aggregate over groups.
  - Use ORDER BY with LIMIT for top-N questions.
  - Compare dates as ISO strings (YYYY-MM-DD).
  - Send one statement per sqlite_query call.
  ```
- `graphs/configs/providers/anthropic.yaml` and `bedrock.yaml`: moved here by WP-L3.
  They are repo files, not packaged.

### Tests (`graphs/tests/`)
- `test_graphs_sample_database.py` has 1 test: the row counts are 8 and 48, and a known
  quantity matches the formula.
- `test_graphs_cli.py` has 2 tests. Both use the root fixture `restored_logging`, `CliRunner` with `FakeClaudeServer` and a
  `RoutedPolicy` keyed by each agent's system-prompt marker (`You are <name>.`), and a
  provider config file pointing at the fake `base_url`:
  1. `run` exits 0, prints the report and the summary lines, and the journal shows a
     `sqlite_query` tool result and a `delegate_to_sql_analyst` call, the plan in the analyst's request and the findings
     in the reporter's;
  2. `--model claude-opus-5-6` makes every agent and subagent request on the wire use
     that model, while the verifier request keeps the gate's own `claude-sonnet-5-6` (run
     overrides do not apply to the gate, agents.md).
