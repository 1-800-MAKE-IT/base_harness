# Contract: `tools/` and `tool_library/` (WP-N2)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

- `tools/` is layer 3. It imports `errors`, `types`, `config`, `observability`,
  `runtime` (types only), `langchain_core` (`RunnableConfig`) and `pydantic`.
- `tool_library/` imports `tools` and the standard library.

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
- A repeated name raises `DuplicateToolError`.
- `get(name: str) -> ToolDefinition` raises `ToolNotRegisteredError`, whose details list
  the registered names.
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

def outcome_for_recoverable_error(error: HarnessError) -> ToolOutcome
    # ToolOutcome(error.message + (f" Hint: {error.hint}" if error.hint else ""), is_error=True)
```
`outcome_for_recoverable_error` is the one formatting of an error the model can act on.
`BoundTool` and `DelegationTool` (agents) both use it.
`BoundTool.invoke` does these steps in order:
1. `validate_tool_arguments(arguments, definition.arguments_model)`. A string means
   invalid arguments: return `ToolOutcome(<that feedback>, is_error=True)`.
2. Run the function: a coroutine function is awaited, anything else goes through
   `asyncio.to_thread`.
3. A `HarnessError` with `recoverable_by_model` gives
   `outcome_for_recoverable_error(error)`.
4. Every other exception propagates.
5. Success gives `ToolOutcome(result, is_error=False)`.

The other implementations of `AgentTool` are `LoadSkillTool` (skills) and
`DelegationTool` (agents).

### `validation_feedback.py` (+, target 60 lines)
- `validate_tool_arguments[ModelT: BaseModel](arguments: Mapping[str, object], model: type[ModelT]) -> ModelT | str`
  calls `model.model_validate_json(json.dumps(arguments), strict=True)`. On
  `ValidationError` it returns the feedback text instead.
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
  `None`; otherwise it raises `ConfigurationError("Tool <name> is configured twice.")`.
  The provided object must be an instance of `definition.configuration_model`; otherwise
  it raises `ConfigurationError`. That object is used.
- Otherwise, when the configuration is `None`, use
  `validate_settings({}, definition.configuration_model)`, which works for
  `NoConfiguration` and for all-default models.
- Otherwise, use `validate_settings(binding.configuration, definition.configuration_model)`
  (L3: its errors propagate raw).
- A repeated tool name raises `DuplicateToolError`.

### `tool_executor.py` (+, target 120 lines)
```python
async def execute_tool_calls(calls: Sequence[ToolCall], tools: Mapping[ToolName, AgentTool], *,
                             config: RunnableConfig, events: EventDispatcher,
                             scope: EventScope) -> list[ContentBlockParameter]
```
It runs the calls sequentially, in order (L11). For each call:
1. It emits `ToolCallStarted`, with `arguments_preview=events.preview(arguments)`.
2. An unknown name gives `ToolOutcome(f"Unknown tool '{name}'. Available tools: {sorted names}.", True)`.
   Otherwise it awaits `tool.invoke(call.arguments, config)`.
3. It emits `ToolCallCompleted`, where `succeeded = not outcome.is_error`.
4. It appends `tool_result_block(call.tool_call_identifier, outcome.content, is_error=outcome.is_error)`.

It returns the blocks in call order. The caller puts all of them into **one** user
message.

### `__init__.py` (+)
Re-export the public names above.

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
- opens `sqlite3.connect(f"file:{path}?mode=ro", uri=True)` and closes it in `finally`;
- fetches at most `max_rows + 1` rows;
- returns `json.dumps({"columns": [...], "rows": [...max_rows], "truncated": bool}, default=str)`;
- turns `sqlite3.Error` into `ToolExecutionError(f"SQL error: {error}")`.

### `__init__.py` (+)
`LIBRARY_TOOLS: Final = (SQLITE_QUERY_TOOL,)`, plus the re-exports.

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
  4. a `ValueError` propagates.
- `unit/tools/test_tools_executor.py`, 2 tests:
  - two calls give two blocks in order, with started and completed events;
  - an unknown tool gives an error block.
- `unit/tool_library/test_sqlite_query.py`, 3 tests:
  - rows and truncation;
  - a write statement fails read-only as `ToolExecutionError`;
  - bad SQL gives `ToolExecutionError`.
