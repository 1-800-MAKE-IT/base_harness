# Contract: `tools/` and `tool_library/` (WP-N2)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

- `tools/` is layer 3. It imports `errors`, `types`, `config`, `observability`,
  `runtime` (types only), `langchain_core` (`RunnableConfig`), `pydantic` and
  `anthropic.types` (`ToolParam`, `ToolResultBlockParam`).
- `tool_library/` imports `tools`, `config`, `errors`, `types`, `pydantic` and the standard
  library.

The brief's rule: a tool is a **pure function**. It is registered once, bound to an agent
by name from the agent's YAML, and gets its own **configuration object** from that YAML
(or from the composition root for run-time values).

### `tool_definition.py` (+, target 90 lines)
```python
class NoConfiguration(HarnessSettings):
    """The configuration model of a tool that needs none."""

@dataclass(frozen=True, slots=True)
class ToolDefinition[ArgumentsT: BaseModel, ConfigurationT: BaseModel]:
    name: ToolName
    description: str
    arguments_model: type[ArgumentsT]
    configuration_model: type[ConfigurationT]
    function: Callable[[ArgumentsT, ConfigurationT], str | Awaitable[str]]

def tool_parameter_for(name: ToolName, description: str, arguments_model: type[BaseModel]) -> ToolParam
```
- `tool_parameter_for` returns
  `{"name": name, "description": description, "input_schema": arguments_model.model_json_schema()}`.
- The function's signature is always `(arguments, configuration)`. A tool without
  configuration declares `configuration_model=NoConfiguration` and ignores the argument.
- The function returns the text for the model. It raises `ToolExecutionError` (which is
  recoverable) for failures the model can act on.

### `tool_registry.py` (+, target 60 lines)
`ToolRegistry(definitions: Iterable[ToolDefinition])` is immutable after construction.
- A repeated name raises `DuplicateToolError(f"Tool '{name}' is registered twice.")`.
- `get(name: str) -> ToolDefinition` raises
  `ToolNotRegisteredError(f"Tool '{name}' is not registered.", details={"registered_tool_names": ", ".join(names)})`.
- `names -> tuple[ToolName, ...]`, sorted.

### `agent_tool.py` (+, target 110 lines)
```python
@dataclass(frozen=True, slots=True)
class ToolOutcome:
    content: str
    is_error: bool

class AgentTool(Protocol):
    @property
    def name(self) -> ToolName: ...
    @property
    def tool_parameter(self) -> ToolParam: ...
    async def invoke(self, arguments: Mapping[str, object], config: RunnableConfig) -> ToolOutcome: ...

class BoundTool:            # implements AgentTool for a registered pure function
    def __init__(self, definition: ToolDefinition, configuration: BaseModel) -> None
    # name: definition.name
    # tool_parameter: tool_parameter_for(definition.name, definition.description, definition.arguments_model), built once in __init__

def outcome_for_recoverable_error(error: HarnessError) -> ToolOutcome
    # ToolOutcome(error.message + (f" Hint: {error.hint}" if error.hint else ""), is_error=True)
```
`outcome_for_recoverable_error` is the one formatting of an error the model can act on.
`BoundTool` and `DelegationTool` (agents) both use it.
`BoundTool.invoke` does these steps in order:
1. `validate_tool_arguments(arguments, definition.arguments_model)`. A string means
   invalid arguments: return `ToolOutcome(<that feedback>, is_error=True)`.
2. Run the function: when `inspect.iscoroutinefunction(definition.function)` it is
   awaited, anything else goes through `asyncio.to_thread`.
3. A `HarnessError` with `recoverable_by_model` gives
   `outcome_for_recoverable_error(error)`.
4. Every other exception propagates.
5. Success gives `ToolOutcome(result, is_error=False)`.

The other implementations of `AgentTool` are `LoadSkillTool` (skills) and
`DelegationTool` (agents).

### `validation_feedback.py` (+, target 60 lines)
- `validate_tool_arguments[ModelT: BaseModel](arguments: Mapping[str, object], model: type[ModelT]) -> ModelT | str`
  calls `model.model_validate_json(json.dumps(dict(arguments)), strict=True)`. `dict()`
  is needed because `ToolCall.arguments` is a (shallow) `ImmutableMapping`, which
  `json.dumps` rejects; its nested values are plain JSON. On `ValidationError` it returns
  the feedback text instead.
- The feedback text is `"The arguments are invalid:\n"`, then one
  `"- <dotted loc or '(root)'>: <msg>"` line per error, then
  `"Fix them and call the tool again."`.
- This is the one self-healing rule for tool arguments and for `emit_output`.

### `tool_binding.py` (+, target 80 lines)
```python
class ToolBindingSettings(HarnessSettings):
    name: ToolNameField = Field(description="A registered tool name.")  # required
    configuration: dict[str, JsonValue] | None = Field(default=None, description="The tool's configuration; None: provided by the composition root, or NoConfiguration.")

def bind_tools(bindings: Sequence[ToolBindingSettings], registry: ToolRegistry, *,
               provided_configurations: Mapping[ToolName, BaseModel]) -> tuple[BoundTool, ...]
```
For each binding, in order:
- `definition = registry.get(binding.name)`.
- If `binding.name` is in `provided_configurations`, the YAML `configuration` must be
  `None`; otherwise it raises `ConfigurationError(f"Tool '{name}' is configured twice.")`.
  The provided object must be an instance of `definition.configuration_model`; otherwise
  it raises `ConfigurationError(f"The configuration provided for tool '{name}' is not a {definition.configuration_model.__name__}.")`.
  That object is used.
- Otherwise, when the configuration is `None`, use
  `validate_settings({}, definition.configuration_model)`, which works for
  `NoConfiguration` and for all-default models.
- Otherwise, use `validate_settings(binding.configuration, definition.configuration_model)`
  (L3: its errors propagate raw).
- A repeated tool name raises `DuplicateToolError(f"Tool '{name}' is bound twice.")`.

### `tool_executor.py` (+, target 120 lines)
```python
async def execute_tool_calls(calls: Sequence[ToolCall], tools: Mapping[ToolName, AgentTool], *,
                             config: RunnableConfig, events: EventDispatcher,
                             scope: EventScope) -> list[ToolResultBlockParam]
```
It runs the calls sequentially, in order (L11). Every `occurred_at` is `time.time()`;
`duration_seconds` is measured with `time.perf_counter()` around step 2. For each call:
1. It emits `ToolCallStarted`, with `arguments_preview=events.preview(call.arguments)`.
2. An unknown name gives `ToolOutcome(f"Unknown tool '{name}'. Available tools: {sorted names}.", True)`.
   Otherwise it awaits `tool.invoke(call.arguments, config)`.
3. It emits `ToolCallCompleted`, with `succeeded = not outcome.is_error` and
   `output_preview=events.preview(outcome.content)`.
4. It appends `tool_result_block(call.tool_call_identifier, outcome.content, is_error=outcome.is_error)`.

It returns the blocks in call order, typed `ToolResultBlockParam` (what
`tool_result_block` returns and `user_tool_results_message` takes). The caller puts all
of them into **one** user message.

### `__init__.py` (+)
Re-export exactly: `NoConfiguration`, `ToolDefinition`, `tool_parameter_for`,
`ToolRegistry`, `ToolOutcome`, `AgentTool`, `BoundTool`, `outcome_for_recoverable_error`,
`validate_tool_arguments`, `ToolBindingSettings`, `bind_tools` and `execute_tool_calls`.

### Observability edit (`~`, in this WP)
`ToolOutcome` carries no error code, so `ToolCallCompleted.error_code` would always be
`None`. Delete the field:
- remove it from `observability/call_events.py`;
- `observability/trace_wording.py` drops the `error_code` suffix from the tool-completed
  line (`Tool error` already marks the failure);
- update `tests/unit/observability/test_observability_trace_golden_lines.py` and the
  `ToolCallCompleted` row in `docs/contracts/observability.md`. Change nothing else.

---

## tool_library/

### `sqlite_query.py` (+, target 90 lines)
```python
class SqliteQueryArguments(HarnessDataModel):
    sql: str = Field(min_length=1, description="One read-only SQL statement.")

class SqliteQueryConfiguration(HarnessSettings):
    database_path: Path = Field(description="The SQLite database file.")  # required
    max_rows: int = Field(default=50, ge=1, description="Rows returned at most.")

def run_sqlite_query(arguments: SqliteQueryArguments, configuration: SqliteQueryConfiguration) -> str

SQLITE_QUERY_TOOL: Final = ToolDefinition(
    name=ToolName("sqlite_query"),
    description="Run one read-only SQL query on the configured SQLite database. Use `SELECT sql FROM sqlite_master` to see the schema.",
    arguments_model=SqliteQueryArguments,
    configuration_model=SqliteQueryConfiguration,
    function=run_sqlite_query,
)
```
`run_sqlite_query`:
- opens `sqlite3.connect(configuration.database_path.resolve().as_uri() + "?mode=ro", uri=True)`
  (a `file:///` URI, correct on Windows and with spaces), then
  `connection.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)`, because `mode=ro` covers only
  the main database and `ATTACH` or `VACUUM INTO` could otherwise create files. It closes
  the connection in `finally`;
- runs `cursor.execute(arguments.sql)` and `cursor.fetchmany(max_rows + 1)`;
- returns `json.dumps({"columns": [column[0] for column in cursor.description or ()], "rows": [list(row) for row in rows[:max_rows]], "truncated": len(rows) > max_rows}, default=str)`;
- turns `sqlite3.Error` into `ToolExecutionError(f"SQL error: {error}")`.

### `__init__.py` (+)
`LIBRARY_TOOLS: Final = (SQLITE_QUERY_TOOL,)`. Re-export exactly: `SqliteQueryArguments`,
`SqliteQueryConfiguration`, `run_sqlite_query`, `SQLITE_QUERY_TOOL` and `LIBRARY_TOOLS`.

### Tests
- `unit/tools/test_tools_registry_and_binding.py`, 5 tests:
  1. a duplicate registration raises;
  2. an unknown name raises `ToolNotRegisteredError`;
  3. a YAML configuration validates into the tool's model;
  4. a provided configuration is used, and a double configuration raises;
  5. a bad YAML configuration raises `pydantic.ValidationError`.
- `unit/tools/test_tools_bound_tool.py`, 4 tests:
  1. invalid arguments give the feedback outcome;
  2. a sync function runs in a thread, and an async one is awaited (parametrised);
  3. `ToolExecutionError` gives an error outcome with its hint;
  4. a non-recoverable error propagates (parametrised: `ValueError` and
     `ConfigurationError`).
- `unit/tools/test_tools_executor.py`, 2 tests:
  - two calls give two blocks in order, with started and completed events (the tool is
    an `async def` that awaits `asyncio.sleep(0)`, so concurrent execution would fail the
    test; `perf_counter` is stubbed with distinct readings, so durations are pinned);
  - an unknown tool gives an error block.
- `unit/tool_library/test_sqlite_query.py`, 3 tests:
  - rows and truncation;
  - a write fails as `ToolExecutionError` (parametrised: an `INSERT` and a
    `VACUUM INTO '<tmp file>'`, which must also leave no file behind);
  - bad SQL gives `ToolExecutionError`.
