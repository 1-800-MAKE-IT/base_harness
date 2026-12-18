# Contracts: `tools/` and `tool_library/` (WP5)

Tools are **pure functions**:

```python
def tool_function(arguments: ArgumentsModel, configuration: ConfigModel) -> ToolReturnValue
```

or the same function as `async def`.

- `ToolReturnValue = str | HarnessDataModel`. A model return value is serialised to JSON
  with sorted keys.
- A spec builds the function's arguments model from the model's tool input. The
  configuration object comes from the agent's YAML, or, when the binding says
  `configuration: null`, from the composition root as a typed value (a provided tool
  configuration, for values that exist only at run time).
- A tool that needs run context (only the delegation tools in `agents/`) declares
  `requires_invocation_context=True` and takes a third parameter
  `context: ToolInvocationContext`.

`tools/` imports layers 0–2 (`errors`, `types`, `config`, `observability`) plus
`langchain_core.runnables.RunnableConfig` (a type only). `tool_library/` imports `tools/`
(the sanctioned same-layer import, layer 3) and layers 0–1.

---

## `tools/`

| File | Contract |
|---|---|
| `tool_models.py` | Composition, not subclassing: `tools/` defines **no base classes** for arguments or configurations (core.md allows only `HarnessSettings` and `HarnessDataModel`). An arguments model subclasses `HarnessDataModel` (strict, frozen, `extra="forbid"`), and every field of a built-in's arguments has a `description` (a test helper checks them). Any `BaseModel` is still accepted as an arguments model (a subagent's input model is one), because `parse_arguments` validates in strict JSON mode whatever the model's own config. A configuration model subclasses `HarnessSettings`; configurations that share fields nest a shared model instead of subclassing one (the sqlite tools below). This file defines `ToolReturnValue` and `class EmptyToolConfiguration(HarnessSettings)` (no fields), the configuration of tools that need none. |
| `invocation_context.py` | `@dataclass(frozen=True, slots=True) class ToolInvocationContext{tool_call_identifier: ToolCallIdentifier, scope: EventScope, runnable_config: RunnableConfig}`. `runnable_config` is typed `RunnableConfig` so it can be passed on, and is **read-only by convention**: tools never mutate it; children get configs derived by `runtime.derive_child_runnable_config`. |
| `tool_specification.py` | `ArgumentsT` (bound `BaseModel`) and `ConfigurationT` (bound `HarnessSettings`). `@dataclass(frozen=True, slots=True) class ToolSpecification(Generic[ArgumentsT, ConfigurationT]){name: ToolName, description: str, arguments_model: type[ArgumentsT], configuration_model: type[ConfigurationT], function: Callable[..., ToolReturnValue \| Awaitable[ToolReturnValue]], is_async: bool, requires_invocation_context: bool}`. `__post_init__` checks the name, a non-empty description and the signature `(arguments, configuration[, context])`, else `ToolDefinitionError`. |
| `tool_decorator.py` | `define_tool` has two `@overload`s so the default type-checks under `mypy --strict`: without `configuration` it returns `Callable[[function], ToolSpecification[ArgumentsT, EmptyToolConfiguration]]`; with `configuration: type[ConfigurationT]` it returns `Callable[[function], ToolSpecification[ArgumentsT, ConfigurationT]]`. Keyword-only parameters: `name: str`, `description: str`, `arguments: type[ArgumentsT]`, `configuration`, `requires_invocation_context: bool = False`. The decorator **replaces** the function with its spec; the raw function stays reachable as `.function`. It registers nothing globally. |
| `tool_schema.py` | `build_input_schema(arguments_model) -> dict[str, object]`: a JSON schema for `input_schema`, `$defs` inlined where possible, `title` keys removed, keys sorted. `check_strict_compatibility(schema) -> tuple[str, ...]`: the problems that stop `strict: true`. Both pure. |
| `model_input_validation.py` | `validate_model_input[ModelT: BaseModel](arguments: Mapping[str, object], model: type[ModelT]) -> ModelT` is **the one rule for every model-facing input** (tool arguments here; emitted and final outputs in agents.md): `model.model_validate_json(json.dumps(arguments, default=dict), strict=True)`, strict JSON mode, the same rule as the config pipeline. The arguments are JSON from the API, so a JSON array fills a tuple field and a string fills an enum or `Path` field; nothing else is converted (`"3"` never becomes `3`). `default=dict` writes nested `ImmutableMapping`s as objects. It raises Pydantic `ValidationError`, which callers turn into model feedback with `format_validation_feedback`. Pure. |
| `tool_registry.py` | `class ToolRegistry`, an explicit container, never a singleton. `__init__(specifications: Iterable[ToolSpecification] = ())`. `register(specification)` (`DuplicateToolError` for an existing name). `get(name)` (`ToolNotRegisteredError`, listing the names in the hint). `names()` sorted. `__contains__`. `@classmethod from_modules(module_names: Sequence[str]) -> ToolRegistry` imports each module and collects **only** its explicit `TOOL_SPECIFICATIONS: tuple[ToolSpecification, ...]` (R-F24; re-exported specs are never picked up). An import failure, a missing `TOOL_SPECIFICATIONS`, or an item that is not a `ToolSpecification` raises `ToolDefinitionError`. `merged_with(other) -> ToolRegistry` returns a new registry. |
| `tool_binding_settings.py` | `class ToolBindingSettings(HarnessSettings)`, the YAML shape of one entry in an agent's `tools:` list: `name: ToolNameField` (**required**); `configuration: FrozenMapping[str, object] \| None = ImmutableMapping()`: the tool's configuration as YAML data, validated against the spec's configuration model when the tool is bound (empty means the configuration model's own defaults); `null` means the composition root provides this tool's typed configuration (`ProvidedToolConfigurations`); `description_override: str \| None = None` (`None` means the spec's description). |
| `provided_tool_configurations.py` | `ProvidedToolConfigurations = Mapping[ToolName, HarnessSettings]`: typed configuration instances built by a composition root from values that exist only at run time (for example the sqlite tools' `database_path` from a required `--database PATH`, graphs.md). They never pass through YAML or interpolation. An empty mapping means "nothing provided". |
| `tool_execution_policy.py` | `@dataclass(frozen=True, slots=True) class ToolExecutionPolicy{timeout_seconds: float \| None = None, no_timeout: bool = False, truncate_output: bool \| None = None}` (R-F07), an internal per-tool value, not configuration. `timeout_seconds=None` means the agent's `ToolExecutionSettings.timeout_seconds`; `truncate_output=None` means truncation at `ToolExecutionSettings.max_output_characters`; `no_timeout=True` expresses "no timeout at all". `no_timeout` together with `timeout_seconds`, or a non-positive timeout, raises `ToolDefinitionError`. `effective_timeout_seconds(settings: ToolExecutionSettings) -> float \| None` (`None` = no timeout) and `effective_truncation(settings) -> bool`. |
| `bound_tool.py` | `@dataclass(frozen=True, slots=True) class BoundTool{specification, configuration (an instance of specification.configuration_model), description: str, execution_policy: ToolExecutionPolicy = ToolExecutionPolicy()}`. Members:<br>- `name` (property);<br>- `definition(*, strict: bool) -> ToolParam`: `name`, `description` and `input_schema` (`build_input_schema`); with `strict=True` it first runs `check_strict_compatibility` and raises `ToolDefinitionError` listing every problem (tool name in `details`) when the schema cannot be strict, so the failure surfaces at assembly, never as a 400 at the first call; otherwise it sets `strict: true`;<br>- `parse_arguments(raw: Mapping[str, object]) -> ArgumentsT`: `validate_model_input(raw, specification.arguments_model)` (strict JSON mode; raises Pydantic `ValidationError`, which the executor turns into feedback);<br>- `async invoke(arguments, context: ToolInvocationContext) -> str`: sync functions in `asyncio.to_thread`, async ones awaited; `context` passed only when required; a model return value becomes `json.dumps(value.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)` (Pydantic's `model_dump_json` cannot sort keys). |
| `tool_binder.py` | `bind_tool(registry, binding: ToolBindingSettings, *, agent_name: AgentName, provided_configurations: ProvidedToolConfigurations) -> BoundTool`. A mapping `configuration` is validated with `config.validate_settings(binding.configuration, spec.configuration_model, source_description=f"tool '{binding.name}' configuration of agent '{agent_name}'")` (R-F23), and a `ConfigurationValidationError` is re-raised as `ToolConfigurationError` with the same message and details, cause chained. A `null` configuration takes `provided_configurations[binding.name]`; a missing entry, or one that is not an instance of `spec.configuration_model`, raises `ToolConfigurationError` naming the tool and the agent, with a hint that the composition root must provide it (for example the graphs CLI's `--database`). The execution policy is `ToolExecutionPolicy()`, which defers to the agent's `ToolExecutionSettings`. `bind_tools(registry, bindings: Sequence[ToolBindingSettings], *, agent_name: AgentName, provided_configurations: ProvidedToolConfigurations, additional_tools: Sequence[BoundTool] = ()) -> BoundToolset`. |
| `bound_toolset.py` | `@dataclass(frozen=True) class BoundToolset`, immutable and keyed by name. `from_tools(tools) -> BoundToolset` (`DuplicateToolError`). Members: `get(name) -> BoundTool \| None`; `names()` sorted; `definitions(*, strict: bool, trailing: Sequence[ToolParam] = ()) -> list[ToolParam]` (sorted by name, then `trailing`, for example the emit tool; `strict` is required and passed to every `BoundTool.definition`, whose `ToolDefinitionError` propagates); `with_tools(tools) -> BoundToolset`. |
| `execution_settings.py` | `class ToolExecutionSettings(HarnessSettings){parallel_execution: bool = True, timeout_seconds: float = 60.0 (> 0), max_output_characters: int = 20_000 (>= 200), max_consecutive_failures: int = 5 (>= 1), expose_exception_messages: bool = True, strict_tool_schemas: bool = False}`; these fields are the only definition of the execution defaults. `strict_tool_schemas: true` sends `strict: true` on every tool definition of the agent (the emit tool follows `StructuredOutputSettings.strict_schema`). A `BoundTool.execution_policy` overrides the timeout and truncation per tool. |
| `validation_feedback.py` | `format_validation_feedback(error: ValidationError, *, subject: str) -> str`: `"<subject> was invalid:\n- <field.path>: <message> (got: <repr, truncated to 80>)\n...\nFix these fields and call again."` Paths use dots and `[index]`. Shared with `structured_output`. (The model's own arguments are echoed so it can fix them; this is model feedback, not config validation.) |
| `tool_outcome.py` | `@dataclass(frozen=True, slots=True) class ToolOutcome{tool_call: ToolCall, content: str, is_error: bool, error_code: str \| None, duration_seconds: float}` with `to_result_block() -> ToolResultBlockParam`. |
| `tool_executor.py` | `class ToolExecutor(toolset: BoundToolset, settings: ToolExecutionSettings, events: EventDispatcher, clock: Callable[[], float] = time.perf_counter)`. `async execute(calls: Sequence[ToolCall], *, scope: EventScope, runnable_config: RunnableConfig) -> tuple[ToolOutcome, ...]` (below). It needs no preview setting: `events.preview(...)` applies the dispatcher's limit (runtime.md). |
| `__init__.py` | Re-exports. |

**`ToolExecutor.execute` behaviour.** One outcome per call, in input order. Each call gets
a `ToolInvocationContext(tool_call_identifier, scope, runnable_config)`.
- **Parallelism.** Calls run concurrently when `parallel_execution`, else sequentially.
  Calls whose spec has `requires_invocation_context` (delegations) always run
  sequentially, after the concurrent batch.
- **Self-healing.** These become `is_error=True` outcomes, never exceptions:
  - an unknown tool name (`tool.not_registered`; the feedback lists the tools);
  - invalid arguments (`format_validation_feedback`; `tool.execution_failed`);
  - a non-`HarnessError` exception from an **ordinary** tool
    (`"<tool> failed: <ExceptionType>: <message>"`, or the type only when
    `expose_exception_messages` is false; `tool.execution_failed`);
  - a `HarnessError` whose `recoverable_by_model` is True (`"<tool> failed: [<code>] <message>"`
    plus its hint; the error's own code). Tool functions raise **`ToolExecutionError`**
    (`tool.execution_failed`), with a message written for the model and an optional
    hint, for failures the model can act on (a bad table name, a file outside the
    root);
  - a timeout under the effective policy: when `asyncio.wait_for` times out, the
    executor raises **`ToolTimeoutError`** (`tool.timeout`; message naming the tool and
    the timeout, `tool_name` and `timeout_seconds` in `details`) and handles it as the
    recoverable `HarnessError` above, so the code and hint have one definition.
- **Errors that escape** (R-F08): a `HarnessError` whose `recoverable_by_model` is False;
  any non-`HarnessError` from a tool with `requires_invocation_context` (our own
  delegation code, so a bug); `asyncio.CancelledError`. Errors are never classified by
  code prefix.
- **Output size.** When the effective policy truncates, output past
  `max_output_characters` is cut with a `"\n…[truncated N characters]"` notice.
- **Events.** `ToolCallStarted` (`arguments_preview=events.preview(call.arguments)`) and
  `ToolCallCompleted` (`output_preview=events.preview(content)`), both with `scope`.
- **What it does not do.** It does **not** count consecutive failures across model
  turns (the agent state does) and does **not** handle the emit tool
  (`structured_output` validates it).

---

## `tool_library/`: built-in pure tools

Each file defines one `ToolSpecification` (or two closely related ones) with its
arguments and configuration models, and an explicit
`TOOL_SPECIFICATIONS: tuple[ToolSpecification, ...]`. `tool_library/__init__.py` exposes:
- `BUILT_IN_TOOL_SPECIFICATIONS: tuple[ToolSpecification, ...]` (every module's tuple);
- `build_built_in_tool_registry() -> ToolRegistry`.

| File | Tool | Arguments | Configuration |
|---|---|---|---|
| `calculator.py` | `calculator`: evaluates arithmetic by walking the AST, never calling `eval`. Supports `+ - * / // % **`, unary minus, parentheses, ints and floats, and `round`, `abs`, `min`, `max`, `sqrt`. Errors (division by zero, unsupported syntax, an exponent too large) raise `ValueError`, which the executor turns into feedback. | `expression: str` (max 500 characters) | `maximum_exponent: int = 100`, `decimal_places: int \| None = None` |
| `current_datetime.py` | `current_datetime`: the current date and time in ISO-8601. | `timezone_name: str \| None` (an IANA name; invalid → `ValueError`) | `default_timezone_name: str = "UTC"` |
| `sqlite_schema.py` | `sqlite_list_tables` and `sqlite_describe_table` (columns, types and row count). | none / `table_name: str` | `SqliteDatabaseConfiguration{database_path: Path (required), query_timeout_seconds: float = 5.0}` |
| `sqlite_query.py` | `sqlite_query`: runs one read-only `SELECT` or `WITH` statement (`file:<path>?mode=ro`; multiple statements and writing PRAGMAs rejected). Returns `{columns, rows, row_count, truncated}` as JSON. | `query: str`, `parameters: tuple[str \| int \| float \| None, ...] = ()` | `SqliteQueryConfiguration{database: SqliteDatabaseConfiguration (required), maximum_rows: int = 100}`: composition, so the shared fields and their defaults are defined once, on `SqliteDatabaseConfiguration`, and one database instance can serve all three tools |
| `text_file_reader.py` | `read_text_file`: reads a UTF-8 file under a configured root (`Path.is_relative_to(root)` after resolving; no `..` or symlink escape). | `relative_path: str`, `start_line: int = 1`, `line_count: int = 200` | `root_directory: Path (required)`, `max_bytes: int = 200_000` |
| `directory_listing.py` | `list_directory`: lists entries under the root (same sandbox rule), sorted, with type and size. | `relative_path: str = "."` | `root_directory: Path (required)`, `max_entries: int = 500` |

Configuration models are settings (`HarnessSettings` subclasses), so the core.md rules apply:
file paths are required, and each default is defined once, on its field. In the
`calculator` row, `decimal_places=None` means no rounding; in `current_datetime`, a
call without `timezone_name` uses the configured `default_timezone_name`. Argument
defaults (the arguments column) are part of each tool's interface to the model, not
configuration.

A relative `Path` in a tool configuration resolves against the process working directory
when the tool runs. A value that exists only at run time, such as a database chosen on
the command line, is not written in YAML: the binding says `configuration: null` and the
composition root provides the typed configuration with an absolute path
(`ProvidedToolConfigurations`; graphs.md builds the sqlite configurations from
`--database PATH`).

Tests:
- every built-in has full unit tests, including hostile inputs: path escape, SQL
  injection attempts, a write statement on a read-only connection, huge exponents and
  invalid timezones;
- the binder (error naming tool and agent; a `null` configuration taken from the
  provided configurations; a missing or wrongly typed provided configuration raising),
  the registry (`TOOL_SPECIFICATIONS` missing or malformed) and the executor (recoverable versus escaping errors, per-tool policy,
  `no_timeout`, no truncation, a timeout outcome carrying `ToolTimeoutError`'s code and
  hint) have unit tests; a `mypy --strict` check covers `define_tool` with and without
  `configuration`;
- `validate_model_input` (a JSON array fills a tuple field, `"3"` is rejected for an
  `int` on a lax model too) and `definition(strict=True)` raising `ToolDefinitionError`
  for a schema that cannot be strict;
- an integration test runs the executor with real sqlite files in `tmp_path`.
