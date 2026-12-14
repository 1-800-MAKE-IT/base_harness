# Contracts: `errors/`, `types/`, `config/` (WP1)

These packages are layers 0–1. They import only the standard library, `pydantic`,
`pyyaml` (`config/yaml_loading.py` only), `anthropic.types` (types only) and each other:
`types` → `errors`; `config` → `errors`, `types`.

The code that landed for WP1 is the truth for this file; the G0 deltas (implemented,
G2 review pending) are marked *(delta)*.

---

## `errors/`: the central error catalogue

Every error the library raises is defined here. Member packages may subclass
`HarnessError` with their own code enum.

| File | Contract |
|---|---|
| `error_codes.py` | `class ErrorCode(StrEnum)`, one member per concrete error class (46 codes, all listed in the rows below). Values are `<area>.<condition>`, lowercase and stable; the area names the defining module (`configuration_errors.py` → `configuration`). Each area base uses `<area>.error`, except `ConfigurationError` (`configuration.invalid`). A member name is its value upper-cased with `.` → `_` (`MODEL_BUDGET_EXCEEDED`). Never reuse or rename a value; add a member instead. |
| `base_error.py` | `class HarnessError(Exception)` with class attributes `error_code: ClassVar[StrEnum]`, `default_hint: ClassVar[str \| None] = None` and `recoverable_by_model: ClassVar[bool] = False` *(delta)*. `__init__(self, message: str, *, hint: str \| None = None, details: Mapping[str, object] \| None = None)` stores `message`, `hint` (falling back to `default_hint`) and `details` (a copy in a read-only `MappingProxyType`: `errors` stays stdlib-only because `types` imports it). `__reduce__` makes instances survive `copy.deepcopy` and pickling. Instantiating a class that has no `error_code` (`HarnessError` itself) raises `TypeError`; area bases have codes and may be raised. `__str__` returns `"[<code>] <message>"`. `render() -> str`: `Error [<code>]: <message>`, then `Hint: <hint>` when present, then one indented `<name>: <value>` line per detail. `to_record() -> ErrorRecord`, a TypedDict `{error_code, error_type, message, hint, details}` with every detail stringified. Subclasses set only `error_code`, `default_hint` and (for the set below) `recoverable_by_model`; they never override `__init__`. |
| `configuration_errors.py` | `ConfigurationError` (`configuration.invalid`; the base, also raised for an unreadable file), `ConfigurationFileNotFoundError` (`configuration.file_not_found`), `ConfigurationParseError` (`configuration.parse_failed`: invalid YAML, wrong root kind, non-UTF-8 bytes, or a malformed `${env:` placeholder), `ConfigurationValidationError` (`configuration.validation_failed`: one line per failing field path and reason; input values are never echoed), `EnvironmentVariableMissingError` (`configuration.environment_variable_missing`). |
| `prompt_errors.py` | `PromptError` (`prompt.error`), `PromptNotFoundError` (`prompt.not_found`), `PromptFormatError` (`prompt.format_invalid`: bad frontmatter, encoding, include cycle), `PromptRenderError` (`prompt.render_failed`: missing or extra variables, Jinja errors), `PromptManifestError` (`prompt.manifest_invalid`). |
| `skill_errors.py` | `SkillError` (`skill.error`), `SkillNotFoundError` (`skill.not_found`), `SkillFormatError` (`skill.format_invalid`), `DuplicateSkillError` (`skill.duplicate`). |
| `tool_errors.py` | `ToolError` (`tool.error`), `ToolNotRegisteredError` (`tool.not_registered`), `DuplicateToolError` (`tool.duplicate`), `ToolDefinitionError` (`tool.definition_invalid`: bad signature, name, schema, or a module without `TOOL_SPECIFICATIONS`), `ToolConfigurationError` (`tool.configuration_invalid`), `ToolExecutionError` (`tool.execution_failed`), `ToolTimeoutError` (`tool.timeout`), `ToolFailureLimitExceededError` (`tool.failure_limit_exceeded`: too many consecutive failed tool calls in one turn). |
| `structured_output_errors.py` | `StructuredOutputError` (`structured_output.error`), `StructuredOutputAttemptsExhaustedError` (`structured_output.attempts_exhausted`; details include the last feedback), `OutputModelError` (`structured_output.output_model_invalid`: the output model cannot become a tool schema; raised outside Pydantic validators only; see the validator rule under `config/`). |
| `model_errors.py` | `ModelError` (`model.error`), `ModelAuthenticationError` (`model.authentication_failed`: 401/403 or missing AWS credentials; hint: configure AWS credentials or a profile, never paste keys), `ModelNotFoundError` (`model.not_found`: 404 or unknown model id), `ModelRequestInvalidError` (`model.request_invalid`: 400/422; details carry the API message), `ModelRateLimitError` (`model.rate_limited`: 429), `ModelOverloadedError` (`model.overloaded`: 529 and 5xx), `ModelConnectionError` (`model.connection_failed`: network, timeouts included; `details["timed_out"]`), `ModelRefusalError` (`model.refused`: `stop_reason == "refusal"`; details: category and explanation), `ModelOutputTruncatedError` (`model.output_truncated`: `stop_reason == "max_tokens"`; hint: raise `max_output_tokens`), `ModelResponseInvalidError` (`model.response_invalid`: a response or usage data we cannot interpret, including a negative token count), `ModelBudgetExceededError` (`model.budget_exceeded` *(delta)*: another call would exceed the run budget; hint: raise the run budget, or reduce the effort and call caps), `ModelContextWindowExceededError` (`model.context_window_exceeded` *(delta)*: `stop_reason == "model_context_window_exceeded"`; hint: start a new thread or shorten the inputs, because v1 has no automatic context management). |
| `agent_errors.py` | `AgentError` (`agent.error`), `AgentIterationLimitError` (`agent.iteration_limit_exceeded`: `max_model_calls` or the LangGraph recursion limit), `AgentConfigurationError` (`agent.configuration_invalid`), `GateError` (`agent.gate_failed`), `DelegationError` (`agent.delegation_failed`), `ThreadIdMutationError` (`agent.thread_id_mutation`), `RunContextError` (`agent.run_context_invalid`: the `RunnableConfig` lacks a thread id or holds malformed run settings). |
| `checkpoint_errors.py` | `CheckpointError` (`checkpoint.error`), `CheckpointerUnavailableError` (`checkpoint.checkpointer_unavailable`). |
| `error_catalogue.py` | `ERROR_CATALOGUE: Mapping[ErrorCode, type[HarnessError]]`, written out by hand (no reflection) in `ErrorCode` order, as a `MappingProxyType`. `describe_error_catalogue() -> tuple[ErrorCatalogueEntry, ...]`; `ErrorCatalogueEntry` is a frozen dataclass `{error_code, error_type_name, default_hint, recoverable_by_model, summary}` (`recoverable_by_model` *(delta)*); the summary is the first line of the class docstring. |
| `__init__.py` | Re-exports every class above, `ErrorCode`, `ErrorRecord`, `ERROR_CATALOGUE`, `ErrorCatalogueEntry` and `describe_error_catalogue`. |

**`recoverable_by_model` (R-F08).** True means the model caused the failure or can work
around it, so `ToolExecutor` (and therefore a delegation) turns it into an `is_error`
tool result instead of stopping the run. It is True on exactly these classes:
`ToolExecutionError`, `ToolTimeoutError`, `ToolFailureLimitExceededError`,
`StructuredOutputAttemptsExhaustedError`, `AgentIterationLimitError`,
`ModelRefusalError` and `ModelOutputTruncatedError`. Every other class is False:
authentication, not found, request invalid, rate limit, overloaded, connection, budget,
context window, response invalid, configuration, prompt, skill, tool definition and
registration, run context, thread mutation, gate, delegation and checkpoint errors.
**No code classifies errors by code-string prefix**; it reads `recoverable_by_model`.

Tests check:
- every `ErrorCode` member maps to exactly one class whose `error_code` matches, and
  every concrete class is in the catalogue;
- the full `recoverable_by_model` True-set, pinned exactly;
- `render()` and `to_record()` formats; `details` is immutable; the hint falls back to
  `default_hint`; instantiating `HarnessError` raises `TypeError`; errors survive
  `copy.deepcopy` and pickling.

## `types/`: shared custom types

| File | Contract |
|---|---|
| `identifiers.py` | NewTypes over `str`: `ThreadId`, `AgentName`, `ToolName`, `ToolCallIdentifier`, `ModelIdentifier`, `PromptName`, `SkillName`, `RunIdentifier`, and `InvocationIdentifier` *(delta)* (one run of one agent: top-level, delegated or workflow node). `new_thread_id() -> ThreadId`, `new_run_identifier() -> RunIdentifier` and `new_invocation_identifier() -> InvocationIdentifier` *(delta)* (uuid4 hex). `validate_agent_name(value: str) -> AgentName` and `validate_tool_name(value: str) -> ToolName` require a full match of `^[a-z][a-z0-9_]{0,63}$` and raise `ConfigurationValidationError` (for plain callers). `AgentNameField` and `ToolNameField` (`Annotated[str, AfterValidator(...)]`) apply the same rule inside Pydantic models and raise `ValueError`, so the field path survives. |
| `enumerations.py` | `EffortLevel(StrEnum)`: `LOW`, `MEDIUM`, `HIGH`, `XHIGH`, `MAX` (values `low` … `max`). `TraceVerbosity(StrEnum)`: `OFF`, `SUMMARY`, `FULL` (values `off`, `summary`, `full`). This is the **only** definition of each (R-F17); `models` and `observability` re-export them. |
| `usage.py` | `@dataclass(frozen=True, slots=True) class TokenUsage{input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens}` (all `int`, default 0). A negative count raises `ModelResponseInvalidError`. Members: `__add__`; `total_input_tokens` (property: input + cache creation + cache read); `ZERO`; `from_sdk_usage(usage: anthropic.types.Usage)` (`None` cache fields count as 0); `to_dict() -> TokenUsageDict`; `from_dict(TokenUsageDict)` (a missing key counts as 0). `add_token_usage_dicts(left, right) -> TokenUsageDict` adds two dicts and may serve as a LangGraph reducer; `AgentState.usage` does **not** use it as a reducer, because the per-turn reset must overwrite (agents.md). |
| `messages.py` | `ConversationMessage = anthropic.types.MessageParam`; `ContentBlockParameter` (text, tool use, tool result, thinking and redacted thinking block params). Constructors returning new plain dicts: `user_text_message(text)`; `tool_result_block(tool_call_identifier, content: str, *, is_error: bool) -> ToolResultBlockParam`; `user_tool_results_message(blocks: Sequence[ToolResultBlockParam], *, trailing_text: str \| None = None) -> ConversationMessage` (all results in **one** user message, in order; the optional text block goes after them; `trailing_text` is used **only** by `prepare_turn`'s tail-closing, R-F05); `text_of_message(message) -> str`. There is no mutation helper: history is append-only. |
| `immutable_mapping.py` | `ImmutableMapping[K, V]`: a read-only `Mapping` over a private copy of its items (`ImmutableMapping(items=None)`). Equal to any mapping with the same items; hashable when its values are; survives `copy.copy`, `copy.deepcopy` and `pickle`; item and attribute assignment raise `TypeError`; shallow, like a tuple. Its Pydantic schema validates from any mapping and dumps a plain dict. It is the runtime value of `config.FrozenMapping` fields (annotate fields with `FrozenMapping`, not this class). `errors` must not import it (import cycle through `types/__init__.py`). |
| `tool_calls.py` | `@dataclass(frozen=True, slots=True) class ToolCall{tool_call_identifier: ToolCallIdentifier, tool_name: ToolName, arguments: Mapping[str, object]}` (`arguments` copied into an `ImmutableMapping`). `tool_calls_in_message(message) -> tuple[ToolCall, ...]`: the `tool_use` blocks in order (plain dicts or SDK `ToolUseBlock`s); `()` for string content. Names are wrapped, not validated. |
| `__init__.py` | Re-exports, including `EffortLevel`, `TraceVerbosity` and `ImmutableMapping`. |

## `config/`: YAML loading and the settings base

**Rule (from the user): every config is validated by a Pydantic model and loaded through
the shared loader functions below.**
- This covers every YAML file in the library, `graphs` and `evals`, the YAML frontmatter
  of prompts and skills, and the eval suite and dataset files.
- No other module imports `yaml` or calls `model_validate` on raw config data. An
  architecture test checks that `yaml` is imported only in `config/yaml_loading.py`.

**Rules for every settings and data model (all packages).**
- Validators raise only `ValueError` or `PydanticCustomError`, never a `HarnessError`
  (R-F14). The loaders turn the `ValidationError` into `ConfigurationValidationError`.
- Every `Mapping` field uses `FrozenMapping[K, V]`; no raw `dict` or `MappingProxyType`
  fields (R-F11).
- An empty `FrozenMapping` default is written `= ImmutableMapping()`. Any other mutable
  default uses `Field(default_factory=...)` (ruff RUF012). Tuples, `ImmutableMapping`s
  and frozen model instances may be plain defaults.
- Changed copies come from `updated_settings`; `model_copy(update=...)` is banned (it
  skips validation). An architecture test greps for it.

| File | Contract |
|---|---|
| `settings_base.py` | `class HarnessSettings(BaseModel)`, the base of every settings model: `model_config = ConfigDict(frozen=True, extra="forbid", validate_default=True)`, no fields. `class HarnessDataModel(BaseModel)`, the same config, for frozen boundary data (tool outputs, verdicts, reports). These two are the only inheritance allowed for settings. |
| `frozen_mapping.py` *(delta)* | `FrozenMapping[K, V] = Annotated[Mapping[K, V], ...]` (a classic generic alias), the field type for every mapping field. It validates from any `Mapping` or JSON object (keys as `K`, values as `V`, nested `FrozenMapping`s included) and stores a `types.ImmutableMapping`, so the value survives `copy.deepcopy` and pickling and is hashable when its values are (a frozen model holding one stays hashable). `model_dump` and `model_dump_json` give a plain dict; the JSON schema is a plain object. The static type is `Mapping[K, V]`, so mypy rejects item assignment. Immutability is shallow. An empty default is `= ImmutableMapping()` (validated like any default). `ImmutableMapping` is re-exported here. |
| `environment_interpolation.py` | `interpolate_environment(value: object, environment: Mapping[str, str], *, source_description: str = "configuration data") -> object` returns a new structure with placeholders replaced in every string inside mappings and lists. `${env:NAME}` is the value; `${env:NAME:-default}` uses `default` when `NAME` is unset **or empty**; `$${` is a literal `${`. A whole-string placeholder becomes the raw value; values are never re-scanned. Errors: `EnvironmentVariableMissingError` (details `variable_name`, `yaml_path`, `source`); `ConfigurationParseError` for a malformed `${env:` (bad name, missing `}`, `:` instead of `:-`). The environment is always injected. |
| `yaml_loading.py` | `load_yaml_mapping(path) -> dict[str, object]` (`yaml.safe_load`, UTF-8; a BOM and CRLF work); `load_packaged_yaml_mapping(package, resource_path) -> dict[str, object]` (`importlib.resources`, works from wheels); `parse_yaml_mapping_text(text, *, source_description)`; `parse_yaml_sequence_text(text, *, source_description) -> list[object]`; `describe_packaged_resource(package, resource_path) -> str` (`"<package>:<resource_path>"`). An empty document gives `{}` (or `[]`). Errors: `ConfigurationFileNotFoundError`; `ConfigurationParseError` (invalid YAML with 1-based `line`/`column` details, wrong root kind, non-UTF-8); `ConfigurationError` (exists but unreadable). The only YAML parsing in the codebase. |
| `deep_merge.py` | `deep_merge(base: Mapping[str, object], override: Mapping[str, object]) -> dict[str, object]`. Mappings merge recursively; lists, tuples and scalars from `override` replace; an explicit `None` replaces. Inputs are never mutated and the output shares no mutable containers with them. |
| `settings_loading.py` | Generic over a PEP 695 type parameter `[SettingsT: BaseModel]` (there is **no** importable `SettingsT`). `load_settings(path, settings_type, *, overrides=None, environment=None)` loads, interpolates (default `os.environ`), deep-merges the overrides, validates. `load_packaged_settings(package, resource_path, settings_type, *, overrides=None, environment=None)`. `validate_settings(data: Mapping, settings_type, *, source_description) -> SettingsT`, the shared step. `parse_settings_text(text, settings_type, *, source_description, environment=None)`. `validate_settings_sequence(items, item_type, *, source_description) -> tuple[SettingsT, ...]` (each failing item's `[index]`). A `ValidationError` becomes `ConfigurationValidationError`: message `Configuration in <source> is invalid:` then `- <field.path>: <reason>` lines (dots and `[index]`, `<root>` for the document); input values are never echoed (they may hold interpolated secrets); details `source` and `field_paths`. Only `ConfigurationError` subclasses are raised. |
| `settings_updates.py` *(delta)* | `updated_settings[SettingsT: BaseModel](model: SettingsT, changes: Mapping[str, object]) -> SettingsT` deep-merges `changes` into `model.model_dump(round_trip=True)` (`deep_merge` rules) and re-validates through `validate_settings` against `type(model)` (source description `"update of <ModelName>"`), so every field and model validator runs again and unknown keys are rejected. Raises `ConfigurationValidationError`. `model` is never changed. Models with field aliases must set `validate_by_name=True`. The only sanctioned way to derive a changed settings or data object. |
| `__init__.py` | Re-exports, including `FrozenMapping`, `ImmutableMapping` and `updated_settings`. |

Tests cover:
- interpolation: nested, partial, default (unset and empty), escape, missing and
  malformed placeholders;
- deep-merge non-mutation; BOM and CRLF YAML; invalid YAML messages; field paths in
  validation errors with no input echoed; packaged loading;
- `FrozenMapping`: rejects mutation, survives `copy.deepcopy`, pickling and
  `model_copy(deep=True)`, dumps as a dict in both dump modes, hashes inside a frozen
  model;
- `updated_settings`: nested merge, validators re-run, an invalid change raises.
