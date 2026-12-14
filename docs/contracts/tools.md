# Contracts: `tools/` and `tool_library/` (WP5)

Tools are **pure functions**:

```python
def tool_function(arguments: ArgumentsModel, configuration: ConfigModel) -> ToolReturnValue
```

or the same function as `async def`.

- `ToolReturnValue = str | HarnessDataModel`. A model return value is serialised to JSON
  with sorted keys.
- A spec builds the function's arguments model from the model's tool input, and the
  configuration object from the agent's YAML.
- A tool that needs run context (only the delegation tools in `agents/`) declares
  `requires_invocation_context=True` and takes a third parameter
  `context: ToolInvocationContext`.

`tools/` imports layers 0–2 only (`errors`, `types`, `config`, `observability`).
`tool_library/` imports `tools/` and layer 0–1.

---

## `tools/`

| File | Contract |
|---|---|
| `tool_models.py` | Base classes for tool boundaries. `class ToolArguments(BaseModel)` is frozen, uses `extra="forbid"`, and requires every field to have a `description` (a test helper checks this for the built-ins). `class ToolConfiguration(HarnessSettings)` is the base for per-tool config. `class EmptyToolConfiguration(ToolConfiguration)` has no fields. |
| `invocation_context.py` | `@dataclass(frozen=True, slots=True) class ToolInvocationContext{tool_call_identifier: ToolCallIdentifier, agent_path: tuple[AgentName, ...], runnable_config: Mapping[str, object]}`. `runnable_config` is a read-only view; tools must never mutate it. |
| `tool_specification.py` | `@dataclass(frozen=True, slots=True) class ToolSpecification(Generic[ArgumentsT, ConfigurationT])` with fields `name: ToolName`, `description: str`, `arguments_model: type[ArgumentsT]`, `configuration_model: type[ConfigurationT]`, `function: Callable[..., ToolReturnValue \| Awaitable[ToolReturnValue]]`, `is_async: bool` and `requires_invocation_context: bool`. Construction is validated in `__post_init__`: the name must be valid, the description non-empty, and the function signature must match `(arguments, configuration[, context])`, else it raises `ToolDefinitionError`. |
| `tool_decorator.py` | `define_tool(*, name: str, description: str, arguments: type[ToolArguments], configuration: type[ToolConfiguration] = EmptyToolConfiguration, requires_invocation_context: bool = False) -> Callable[[function], ToolSpecification]`. The decorator **replaces** the function with its `ToolSpecification`; the raw function stays reachable as `.function` for direct unit tests. It does **not** register anything globally. |
| `tool_schema.py` | `build_input_schema(arguments_model) -> dict[str, object]` returns a JSON schema for Anthropic `input_schema`, with `$defs` inlined where possible, `title` keys removed, and keys deterministically sorted. `check_strict_compatibility(schema) -> tuple[str, ...]` returns the problems that stop `strict: true` (missing `additionalProperties: false`, non-required fields). Both functions are pure. |
| `tool_registry.py` | `class ToolRegistry` is an explicit container, never a singleton. `__init__(specifications: Iterable[ToolSpecification] = ())`. `register(specification) -> None` raises `DuplicateToolError` for an existing name. `get(name) -> ToolSpecification` raises `ToolNotRegisteredError`, listing the available names in the hint. `names() -> tuple[ToolName, ...]` is sorted. `__contains__`. `@classmethod from_modules(module_names: Sequence[str]) -> ToolRegistry` imports each module and collects its module-level `ToolSpecification` attributes, sorted by name. An import failure raises `ToolDefinitionError`. `merged_with(other) -> ToolRegistry` returns a new registry. |
| `tool_binding_settings.py` | `class ToolBindingSettings(HarnessSettings)` with fields `name: ToolNameField`, `configuration: dict[str, object] = {}` and `description_override: str \| None = None`. It is the YAML shape of one entry in an agent's `tools:` list. |
| `bound_tool.py` | `@dataclass(frozen=True, slots=True) class BoundTool` with fields `specification` and `configuration` (an instance of `specification.configuration_model`) and `description: str`. Members: `name` (property); `definition(*, strict: bool) -> ToolParam` (name, description and `build_input_schema`; `strict` only when `True`); `parse_arguments(raw: Mapping[str, object]) -> ArgumentsT` (raises Pydantic `ValidationError`; the executor turns it into feedback); `async invoke(arguments, context: ToolInvocationContext) -> str`. `invoke` runs a sync function via `asyncio.to_thread`, awaits an async one, passes `context` only when required, and serialises the return value (`str` as is, a model as `model_dump_json` with sorted keys). |
| `tool_binder.py` | `bind_tool(registry, binding: ToolBindingSettings) -> BoundTool` validates the binding's `configuration` against the spec's `configuration_model` and raises `ToolConfigurationError` naming the tool and the field paths. `bind_tools(registry, bindings: Sequence[ToolBindingSettings], *, additional_tools: Sequence[BoundTool] = ()) -> BoundToolset`. |
| `bound_toolset.py` | `@dataclass(frozen=True) class BoundToolset` is immutable and keyed by name. `from_tools(tools: Iterable[BoundTool]) -> BoundToolset` raises `DuplicateToolError`. Members: `get(name) -> BoundTool \| None`; `names()` (sorted); `definitions(*, strict: bool, trailing: Sequence[ToolParam] = ()) -> list[ToolParam]` (sorted by name for cache-stable prefixes, then `trailing`, for example `emit_output`); `with_tools(tools) -> BoundToolset` (a new set). |
| `execution_settings.py` | `class ToolExecutionSettings(HarnessSettings)` with fields: `parallel_execution: bool = True`; `timeout_seconds: float = 60.0` (`> 0`); `max_output_characters: int = 20_000` (`>= 200`); `max_consecutive_failures: int = 5` (`>= 1`); `expose_exception_messages: bool = True`; `strict_tool_schemas: bool = False`. |
| `validation_feedback.py` | `format_validation_feedback(error: ValidationError, *, subject: str) -> str` gives readable, deterministic feedback for the model: `"<subject> was invalid:\n- <field.path>: <message> (got: <repr, truncated to 80>)\n...\nFix these fields and call again."`. Paths use dots and `[index]`. Shared with `structured_output`. |
| `tool_outcome.py` | `@dataclass(frozen=True, slots=True) class ToolOutcome` with fields `tool_call: ToolCall`, `content: str`, `is_error: bool`, `error_code: str \| None` and `duration_seconds: float`. `to_result_block() -> ToolResultBlockParam`. |
| `tool_executor.py` | `class ToolExecutor`. Constructor: `(toolset: BoundToolset, settings: ToolExecutionSettings, events: EventDispatcher, clock: Callable[[], float] = time.perf_counter)`. `async execute(calls: Sequence[ToolCall], *, agent_path, runnable_config) -> tuple[ToolOutcome, ...]` (details below). |
| `__init__.py` | Re-exports. |

**`ToolExecutor.execute` behaviour.** Outcomes come back in input order, with one outcome
per call.
- **Parallelism.** Calls run concurrently when `parallel_execution`, else sequentially.
  Calls whose spec has `requires_invocation_context` (delegations) always run
  sequentially, after the concurrent batch.
- **Self-healing.** These cases become `is_error=True` outcomes, never exceptions:
  - an unknown tool name (feedback lists the available tools);
  - invalid arguments (`format_validation_feedback`);
  - a tool exception (`"<tool> failed: <ExceptionType>: <message>"`, or the exception
    type only when `expose_exception_messages` is false);
  - a timeout (`asyncio.wait_for`; the error code is `tool.timeout`).
- **Errors that escape.** `HarnessError`s whose code starts with `configuration.` or
  `agent.` escape, because they are programming or setup errors.
- **Output size.** Output past `max_output_characters` is truncated, with a
  `"\n…[truncated N characters]"` notice.
- **Events.** It emits `ToolCallStarted` and `ToolCallCompleted` events (see
  `contracts/runtime.md`).
- **What it does not do.** It does **not** count consecutive failures across model
  turns; the agent state does that. It does **not** handle `emit_output`, which
  `structured_output` validates.

---

## `tool_library/`: built-in pure tools

Each file defines one `ToolSpecification` (or two closely related ones) with its
arguments and configuration models. `tool_library/__init__.py` exposes:
- `BUILT_IN_TOOL_SPECIFICATIONS: tuple[ToolSpecification, ...]`;
- `build_built_in_tool_registry() -> ToolRegistry`.

| File | Tool | Arguments | Configuration |
|---|---|---|---|
| `calculator.py` | `calculator`: safely evaluates an arithmetic expression by walking the AST, never calling `eval`. Supports `+ - * / // % **`, unary minus, parentheses, ints and floats, and `round`, `abs`, `min`, `max`, `sqrt`. Errors (division by zero, unsupported syntax, an exponent too large) raise `ValueError`, which the executor turns into feedback. | `expression: str` (max 500 characters) | `maximum_exponent: int = 100`, `decimal_places: int \| None = None` |
| `current_datetime.py` | `current_datetime`: the current date and time in ISO-8601. | `timezone_name: str \| None` (an IANA name; invalid → `ValueError`) | `default_timezone_name: str = "UTC"` |
| `sqlite_schema.py` | `sqlite_list_tables` and `sqlite_describe_table` (columns, types and row count). | none / `table_name: str` | `SqliteDatabaseConfiguration{database_path: Path, query_timeout_seconds: float = 5.0}` |
| `sqlite_query.py` | `sqlite_query`: runs one read-only `SELECT` or `WITH` statement. The connection opens with `file:<path>?mode=ro`, and multiple statements and PRAGMAs that write are rejected. It returns a JSON object `{columns, rows, row_count, truncated}`. | `query: str`, `parameters: list[str \| int \| float \| None] = []` | `SqliteDatabaseConfiguration` + `maximum_rows: int = 100` |
| `text_file_reader.py` | `read_text_file`: reads a UTF-8 file under a configured root. Paths are resolved and checked with `Path.is_relative_to(root)` (no escaping via `..` or symlinks). | `relative_path: str`, `start_line: int = 1`, `line_count: int = 200` | `root_directory: Path`, `max_bytes: int = 200_000` |
| `directory_listing.py` | `list_directory`: lists the entries under the root (the same sandbox rule), sorted, with a type and size per entry. | `relative_path: str = "."` | `root_directory: Path`, `max_entries: int = 500` |

Tests:
- every built-in has full unit tests, including hostile inputs: path escape, SQL
  injection attempts, a write statement on a read-only connection, huge exponents and
  invalid timezones;
- the binder, the registry and the executor have unit tests;
- an integration test runs the executor with real sqlite files in `tmp_path`.
