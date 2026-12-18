# Contracts: `errors/`, `types/`, `config/` (WP1)

These packages are layers 0–1. They import only the standard library, `pydantic`,
`pyyaml` (`config/yaml_loading.py` only), `anthropic.types` (types only) and each other:
`types` → `errors`; `config` → `errors`, `types`.

The WP1 code and its module docstrings are the source for this file; pending code
deltas are tracked in `plan.md` §7.

---

## `errors/`: the central error catalogue

Every error the library raises is defined here. Member packages may subclass
`HarnessError` with their own code enum.

| File | Contract |
|---|---|
| `error_codes.py` | `class ErrorCode(StrEnum)`, one member per concrete error class (45 codes, all listed in the rows below). Values are `<area>.<condition>`, lowercase and stable; the area names the defining module (`configuration_errors.py` → `configuration`). Each area base uses `<area>.error`, except `ConfigurationError` (`configuration.invalid`). A member name is its value upper-cased with `.` → `_` (`MODEL_BUDGET_EXCEEDED`). Never reuse or rename a value; add a member instead. |
| `base_error.py` | `class HarnessError(Exception)` with class attributes `error_code: ClassVar[StrEnum]`, `default_hint: ClassVar[str \| None] = None` and `recoverable_by_model: ClassVar[bool] = False`. `__init__(self, message: str, *, hint: str \| None = None, details: Mapping[str, object] \| None = None)` stores `message`, `hint` (`None` means the class's `default_hint`) and `details` (a copy in a read-only `MappingProxyType`: `errors` stays stdlib-only because `types` imports it). `__reduce__` makes instances survive `copy.deepcopy` and pickling. Instantiating a class that has no `error_code` (`HarnessError` itself) raises `TypeError`; area bases have codes and may be raised. `__str__` returns `"[<code>] <message>"`. `render() -> str`: `Error [<code>]: <message>`, then `Hint: <hint>` when present, then one indented `<name>: <value>` line per detail. `to_record() -> ErrorRecord`, a TypedDict `{error_code, error_type, message, hint, details}` with every detail stringified. Subclasses set only `error_code`, `default_hint` and (for the set below) `recoverable_by_model`; they never override `__init__`. |
| `configuration_errors.py` | `ConfigurationError` (`configuration.invalid`; the base, also raised for an unreadable file), `ConfigurationFileNotFoundError` (`configuration.file_not_found`), `ConfigurationParseError` (`configuration.parse_failed`: non-UTF-8 bytes, invalid YAML, a construct the strict loader rejects, an empty document or a root that is not a mapping, or data that is not JSON-compatible; the hint says how to fix it, for example by quoting the value), `ConfigurationValidationError` (`configuration.validation_failed`: one line per failing field path and reason; input values are never echoed). |
| `prompt_errors.py` | `PromptError` (`prompt.error`), `PromptNotFoundError` (`prompt.not_found`), `PromptFormatError` (`prompt.format_invalid`: bad frontmatter, encoding, include cycle), `PromptRenderError` (`prompt.render_failed`: missing or extra variables, Jinja errors), `PromptManifestError` (`prompt.manifest_invalid`). |
| `skill_errors.py` | `SkillError` (`skill.error`), `SkillNotFoundError` (`skill.not_found`), `SkillFormatError` (`skill.format_invalid`), `DuplicateSkillError` (`skill.duplicate`). |
| `tool_errors.py` | `ToolError` (`tool.error`), `ToolNotRegisteredError` (`tool.not_registered`), `DuplicateToolError` (`tool.duplicate`), `ToolDefinitionError` (`tool.definition_invalid`: bad signature, name, schema, or a module without `TOOL_SPECIFICATIONS`), `ToolConfigurationError` (`tool.configuration_invalid`), `ToolExecutionError` (`tool.execution_failed`), `ToolTimeoutError` (`tool.timeout`), `ToolFailureLimitExceededError` (`tool.failure_limit_exceeded`: too many consecutive failed tool calls in one turn). |
| `structured_output_errors.py` | `StructuredOutputError` (`structured_output.error`), `StructuredOutputAttemptsExhaustedError` (`structured_output.attempts_exhausted`; details include the last feedback), `OutputModelError` (`structured_output.output_model_invalid`: the output model cannot become a tool schema; raised outside Pydantic validators only; see the validator rule under `config/`). |
| `model_errors.py` | Errors of the model client and the providers, after SDK and provider exceptions are translated. Docstrings and default hints are **provider-neutral**: they name no provider and no cloud; a provider raises its own errors with a provider-specific hint (providers.md), and every model error from a call carries `provider_name` in its details. `ModelError` (`model.error`), `ModelAuthenticationError` (`model.authentication_failed`: 401/403, or missing or unusable credentials detected by the provider; the default hint says to check the provider's credentials, never to paste keys), `ModelNotFoundError` (`model.not_found`: 404 or unknown model id), `ModelRequestInvalidError` (`model.request_invalid`: 400/422; details carry the API message), `ModelRateLimitError` (`model.rate_limited`: 429; hint: wait, lower the concurrency, or ask the provider for a higher limit), `ModelOverloadedError` (`model.overloaded`: 529, other 5xx and transient 409 conflicts), `ModelConnectionError` (`model.connection_failed`: network failures and timeouts, a 408 included; `details["timed_out"]`), `ModelRefusalError` (`model.refused`: `stop_reason == "refusal"`; details: category and explanation), `ModelOutputTruncatedError` (`model.output_truncated`: `stop_reason == "max_tokens"`; hint: raise `max_output_tokens`), `ModelResponseInvalidError` (`model.response_invalid`: a response or usage data we cannot interpret, including a negative token count), `ModelBudgetExceededError` (`model.budget_exceeded`: another call would exceed the run budget; hint: raise the run budget, or reduce the effort and call caps), `ModelContextWindowExceededError` (`model.context_window_exceeded`: `stop_reason == "model_context_window_exceeded"`; hint: start a new thread or shorten the inputs, because v1 has no automatic context management). |
| `agent_errors.py` | `AgentError` (`agent.error`), `AgentIterationLimitError` (`agent.iteration_limit_exceeded`: `max_model_calls` or the LangGraph recursion limit), `AgentConfigurationError` (`agent.configuration_invalid`), `GateError` (`agent.gate_failed`), `DelegationError` (`agent.delegation_failed`), `ThreadIdMutationError` (`agent.thread_id_mutation`), `RunContextError` (`agent.run_context_invalid`: the `RunnableConfig` lacks a thread id or holds malformed run settings). |
| `checkpoint_errors.py` | `CheckpointError` (`checkpoint.error`), `CheckpointerUnavailableError` (`checkpoint.checkpointer_unavailable`). |
| `error_catalogue.py` | `ERROR_CATALOGUE: Mapping[ErrorCode, type[HarnessError]]`, written out by hand (no reflection) in `ErrorCode` order, as a `MappingProxyType`. `describe_error_catalogue() -> tuple[ErrorCatalogueEntry, ...]`; `ErrorCatalogueEntry` is a frozen dataclass `{error_code, error_type_name, default_hint, recoverable_by_model, summary}` (`recoverable_by_model`); the summary is the first line of the class docstring. |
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
- `render()` and `to_record()` formats; `details` is immutable; a `None` hint gives
  `default_hint`; instantiating `HarnessError` raises `TypeError`; errors survive
  `copy.deepcopy` and pickling.

## `types/`: shared custom types

| File | Contract |
|---|---|
| `identifiers.py` | NewTypes over `str`: `ThreadId`, `AgentName`, `ToolName`, `ToolCallIdentifier`, `ModelIdentifier`, `PromptName`, `SkillName`, `RunIdentifier`, and `InvocationIdentifier` (one run of one agent: top-level, delegated or workflow node). `new_thread_id() -> ThreadId`, `new_run_identifier() -> RunIdentifier` and `new_invocation_identifier() -> InvocationIdentifier` (uuid4 hex, 32 lowercase characters). `validate_agent_name(value: str) -> AgentName` and `validate_tool_name(value: str) -> ToolName` require a full match of `^[a-z][a-z0-9_]{0,63}$` and raise `ConfigurationValidationError` (for plain callers). `AgentNameField` and `ToolNameField` (`Annotated[str, AfterValidator(...)]`) apply the same rule inside Pydantic models and raise `ValueError`, so the field path survives. **Neutral model identifiers:** `validate_model_identifier(value: str) -> ModelIdentifier` and `ModelIdentifierField` apply the allow-list `^[a-z0-9]+(-[a-z0-9]+)*$` (lowercase letters and digits in hyphen-separated groups, such as `claude-opus-5-5`; every first-party id matches, date-suffixed ones included). `ModelIdentifierRule` holds the rule text shared by both. A failure raises `ConfigurationValidationError` (plain callers) or `ValueError` (inside Pydantic) stating the rule, with a hint that native, inference-profile or ARN ids belong in a Bedrock provider's `model_identifier_overrides`. `ModelIdentifierField` is used on **every** neutral-id field: `ModelSettings.model_identifier` and `refusal_fallback_model_identifier`, `AgentRuntimeOverrides.model_identifier`, `ModelPrice.model_identifier` and the keys of `model_identifier_overrides`. Messages state the rule, never the rejected value. `ModelIdentifier` itself only wraps (thread ids, tool call ids and API values are not validated here). |
| `enumerations.py` | `EffortLevel(StrEnum)`: `LOW`, `MEDIUM`, `HIGH`, `XHIGH`, `MAX` (values `low` … `max`). `TraceVerbosity(StrEnum)`: `SILENT`, `SUMMARY`, `FULL` (values `silent`, `summary`, `full`; not `off`, which PyYAML reads as a boolean). This is the **only** definition of each (R-F17); `models` and `observability` re-export them. |
| `usage.py` | `@dataclass(frozen=True, slots=True, kw_only=True) class TokenUsage{input_tokens, output_tokens, cache_creation_five_minutes_input_tokens, cache_creation_one_hour_input_tokens, cache_read_input_tokens}` (all `int`, default 0: an internal value, not configuration; keyword-only, so a positional call raises `TypeError` and adding a count never shifts another). The two cache-creation counts mirror the SDK's `usage.cache_creation` (`ephemeral_5m_input_tokens`, `ephemeral_1h_input_tokens`), because a one-hour cache write is priced higher than a five-minute one: cost is priced per count, with no time-to-live argument. A negative or non-`int` count raises `ModelResponseInvalidError`. Members: `__add__` (field by field); `cache_creation_input_tokens` (property: both cache-creation counts, the SDK's total); `total_input_tokens` (property: input + cache creation + cache read); `ZERO`; `to_dict() -> TokenUsageDict` (the five counts); `from_dict(TokenUsageDict)`: our own serialised form, so every key is required and no other key is allowed; a missing or unknown key raises `ModelResponseInvalidError` (corrupt state never reads as zero usage). Converting the SDK's `Usage` (`None` cache fields count as 0; the split comes from `usage.cache_creation`) is the model client's job, not this module's. There is no usage reducer: `AgentState.usage` is overwritten per turn (agents.md). |
| `messages.py` | `ConversationMessage = anthropic.types.MessageParam`; `ContentBlockParameter` (text, tool use, tool result, thinking and redacted thinking block params). Constructors returning new plain dicts: `user_text_message(text)`; `tool_result_block(tool_call_identifier, content: str, *, is_error: bool) -> ToolResultBlockParam`; `user_tool_results_message(blocks: Sequence[ToolResultBlockParam], *, trailing_text: str \| None = None) -> ConversationMessage` (all results in **one** user message, in order; the optional text block goes after them; `trailing_text` is used **only** by `prepare_turn`'s tail-closing, R-F05); `text_of_message(message) -> str`. There is no mutation helper: history is append-only. |
| `immutable_mapping.py` | `ImmutableMapping[K, V]`: a read-only `Mapping` over a private copy of its items (`ImmutableMapping(items=None)`). Equal to any mapping with the same items; hashable when its values are; survives `copy.copy`, `copy.deepcopy` and `pickle`; item and attribute assignment raise `TypeError`; shallow, like a tuple. Its Pydantic schema validates from a JSON object in JSON mode, and in Python from a `dict` or an `ImmutableMapping` only (any other mapping type is rejected); it dumps a plain dict. It is the runtime value of `config.FrozenMapping` fields (annotate fields with `FrozenMapping`, not this class). `errors` must not import it (import cycle through `types/__init__.py`). |
| `tool_calls.py` | `@dataclass(frozen=True, slots=True) class ToolCall{tool_call_identifier: ToolCallIdentifier, tool_name: ToolName, arguments: Mapping[str, object]}` (`arguments` copied into an `ImmutableMapping`). `tool_calls_in_message(message) -> tuple[ToolCall, ...]`: the `tool_use` blocks in order (plain dicts or SDK `ToolUseBlock`s); `()` for string content. Names are wrapped, not validated. |
| `__init__.py` | Re-exports, including `EffortLevel`, `TraceVerbosity`, `ImmutableMapping`, `ModelIdentifierField` and `validate_model_identifier`. |

## `config/`: the one settings pipeline

**Rule (from the user): every config is validated by a strict Pydantic model through one
rigid pipeline.** A config that is not right fails at once, with the field path and a
hint. Nothing is interpolated, converted, merged or guessed.
- This covers every YAML file in the library, `graphs` and `evals`, the YAML frontmatter
  of prompts and skills, eval suites and datasets, and tool configurations.
- No other module imports `yaml` or calls `model_validate` on raw config data. An
  architecture test checks that `yaml` is imported only in `config/yaml_loading.py`.

### The pipeline

`load_settings(path, settings_type)` performs, in order:
1. **Read** the file as UTF-8 (`read_configuration_file`). A missing file raises
   `ConfigurationFileNotFoundError`, an unreadable one `ConfigurationError`, non-UTF-8
   bytes `ConfigurationParseError`.
2. **Parse** it with the strict YAML loader (`parse_yaml_mapping`, rules below). The
   loader only rejects; it never converts anything.
3. **Require a mapping root.** An empty document or any other root kind raises
   `ConfigurationParseError`.
4. **Require JSON-compatible data.** The data may hold only `None`, `bool`, `int`, finite
   `float`, `str`, lists (or tuples) and mappings with `str` keys. Anything else raises
   `ConfigurationParseError` naming the path, with a hint to quote the value: a
   non-string key (`1:`, `null:`, `true:`), `.inf`/`.nan`, and, in data that is already
   parsed, a `date`, a `set` or `bytes` (the loader itself rejects unquoted dates). Data
   nested too deeply to walk raises `ConfigurationParseError` too (never
   `RecursionError`).
5. **Validate in strict JSON mode.** The checked data is serialised with `json.dumps`
   and validated with the model's `model_validate_json`. The models are strict, so only
   lossless JSON forms are accepted: array → tuple, string → enum member, string →
   `Path`, int → float, object → `FrozenMapping`. A string `"3"` for an int, `"true"`
   for a bool, `3.0` for an int, a string for a sequence and a number for a string are
   all rejected (verified in pydantic 2.14).
6. **Return** the frozen model. A missing key takes the field's default as declared;
   defaults are never re-validated per input (see the defaults rule below).

That is the whole pipeline. Steps 4–6 are `validate_settings(data, settings_type, *,
source_description)`, the only other entry point: the same rule applied to data that is
already parsed (packaged documents, frontmatter, tool configurations from an agent's
YAML, structured task inputs). There is no environment interpolation, no override file
or layered loading, no deep merge and no custom scalar conversion. **One file is one
model.**

**Writing YAML.** Plain scalars resolve as in PyYAML's `SafeLoader`: `true` and `false`
are booleans; `null`, `~` and an empty value are null; plain decimal numbers are
numbers. The loader **rejects** the plain spellings that YAML 1.1 (PyYAML) and YAML 1.2
read differently, so a document means the same in every YAML tool:

| Rejected plain spelling | Examples | YAML 1.1 reading (1.2: a string or decimal) |
|---|---|---|
| boolean words, any case | `yes`, `No`, `on`, `OFF`, `y`, `n` | booleans (`y`/`n` per the spec) |
| a leading zero | `017`, `-012` | octal: `017` is 15 |
| underscores | `1_000`, `1_000.5` | `1000`, `1000.5` |
| binary or signed hexadecimal | `0b101`, `+0x1F` | `5`, `31` |
| `0o` octal | `0o17` | a string (1.2: `15`) |
| an exponent without a dot or without an exponent sign | `1e3`, `1E5`, `1.0e3` | a string (1.2: a float) |
| sexagesimal | `10:30`, `1:5`, `1:20:00` | `630`, `65`, `4800` |

Each raises `ConfigurationParseError` with the line, the column and the hint "Quote it if
it is a string; otherwise write plain decimal, true or false." Everything else reads the
same in both versions (`true`, `null`, `15`, `0.5`, `1.0e+3`, `0x1F`, `.inf`). Quoted
scalars are never checked. A plain date or time (`2026-12-15`) is rejected as an
unsupported type (quote it). A string that looks like a number, a boolean or null
**must be quoted** (`"1.0"`, `"null"`): strict validation rejects the unquoted form
instead of converting it. The table lives in `yaml_scalar_spellings.py`.

**Strict loader** (`yaml_loading.py`): a `yaml.SafeLoader` subclass that keeps PyYAML's
standard resolution and adds only rejections. Each raises `ConfigurationParseError`
(details: `source`, the 1-based `line`/`column` when known, `key` for a repeated key):
- a key repeated in one mapping;
- an anchor (`&name`) or an alias (`*name`), which also rules out alias bombs;
- a plain scalar in the table above;
- the merge key `<<` and a plain date or time (implicit types other than the standard
  ones);
- **every explicit tag**, quoted or not (`!!str`, `!!int "017"`, `!!set`,
  `!!python/…`, local `!tags`, `!`): configuration never needs tags, and a tag would
  convert values with YAML 1.1 rules;
- a document nested too deeply for the parser, or holding a value Python cannot build
  (a plain integer with thousands of digits), instead of leaking a `RecursionError` or
  `ValueError`;
- invalid YAML.

A leading BOM is skipped and CRLF line endings work.

### Rules for every settings and data model (all packages)

- `HarnessSettings` and `HarnessDataModel` use
  `ConfigDict(strict=True, frozen=True, extra="forbid")`. Code that constructs settings
  in Python passes exact types: enum members, tuples, `Path`s, model instances, and a
  `dict` or an `ImmutableMapping` for a mapping.
- **Defaults are defined once, explicitly, on the settings-model field**, as
  `Field(default=..., description=...)` (or `default_factory` for a mutable value), with
  the meaning stated in the field description and in the contract. In the contracts,
  `name: T = value` on a settings model means exactly that one definition.
  - Nothing else restates or overrides a default: no CLI option default mirroring it,
    no `value or fallback` in code, no second constant, no prose giving the value again,
    and no packaged YAML repeating it. Packaged and example YAML write only the required
    keys and the values that deliberately differ.
  - A field with no universally correct value is **required**: the provider `kind`,
    model ids, Bedrock `aws_region`, prompt template names, output models, tool names
    and file paths. Missing means fail; never guess.
  - An optional feature may default to `None`, and `None` has one documented meaning.
  - **Each default is checked once, when its class is complete**
    (`__pydantic_on_complete__` on both bases, so a model with forward references is
    checked when it is rebuilt): it must be valid in strict Python mode against the
    field's annotation and `Field` constraints, and validation must return it unchanged
    (same type, equal value). Otherwise the class statement raises
    `ConfigurationValidationError` naming the class and the field (source `the defaults
    of <module>.<class>`), so a bad default fails at import. A default is therefore
    written as the exact value the field stores (`CacheTimeToLive.five_minutes`, not
    `"5m"`; `()`, not `[]`; `1.0`, not `1`). Defaults are **never re-validated per
    input** (`validate_default` stays off): every validation mode uses the default as
    written. Not covered: `@field_validator` functions and factories that take the
    validated data.
  - Internal frozen dataclasses that are not configuration (requests, responses, events,
    policies) may keep code-level defaults where they are part of a function's API.
- Validators raise only `ValueError` or `PydanticCustomError`, never a `HarnessError`
  (R-F14). The pipeline turns the `ValidationError` into `ConfigurationValidationError`.
- **Validator messages state the rule, never the value.** A config value may be
  sensitive, and validator messages are used verbatim in `ConfigurationValidationError`.
- Every `Mapping` field uses `FrozenMapping[K, V]`; no raw `dict` or `MappingProxyType`
  fields (R-F11). An empty default is exactly `Field(default=ImmutableMapping(), ...)`.
  A raw dict default (`{}`) is rejected at class creation with its own reason, because
  defaults are stored as written and a dict would stay mutable.
- Changed copies come from `updated_settings`; `model_copy(update=...)` is banned (it
  skips validation). An architecture test greps for it.

| File | Contract |
|---|---|
| `settings_base.py` | `class HarnessSettings(BaseModel)`, the base of every settings model: `model_config = ConfigDict(strict=True, frozen=True, extra="forbid")`, no fields. `class HarnessDataModel(BaseModel)`, the same config, for frozen boundary data (tool outputs, verdicts, reports). Both define `__pydantic_on_complete__` to run `default_checks.require_valid_defaults` (the defaults rule above). These two are the only inheritance allowed for settings. |
| `frozen_mapping.py` | `FrozenMapping[K, V] = Annotated[Mapping[K, V], ...]` (a classic generic alias), the field type for every mapping field. It validates from a JSON object in JSON mode, and in Python from a `dict` or an `ImmutableMapping` (its own stored form, so defaults, `updated_settings` and a mapping read from another model work); any other type, other `Mapping`s included, is rejected. Keys validate as `K` and values as `V`, nested `FrozenMapping`s included. It stores a `types.ImmutableMapping`, so the value survives `copy.deepcopy` and pickling and is hashable when its values are (a frozen model holding one stays hashable). `model_dump` and `model_dump_json` give a plain dict; the JSON schema is a plain object. The static type is `Mapping[K, V]`, so mypy rejects item assignment. Immutability is shallow. `ImmutableMapping` is re-exported here. |
| `configuration_files.py` | `read_configuration_file(path: Path) -> str`: the file's text, decoded as strict UTF-8. `read_packaged_configuration(package: str, resource_path: str) -> str`: the same for a resource read through `importlib.resources` (works from wheels; `/` separators). The `export-config` commands of the workspace CLIs write this text unchanged. `describe_packaged_resource(package, resource_path) -> str` (`"<package>:<resource_path>"`), the source description for packaged documents. Errors (details always name the source): `ConfigurationFileNotFoundError` (file, package or resource missing); `ConfigurationError` (a package name that is not absolute and dotted, or a file that exists but cannot be read); `ConfigurationParseError` (non-UTF-8 bytes). It neither parses nor imports `yaml`. |
| `yaml_loading.py` | The only module that imports `yaml`. `parse_yaml_mapping(text: str, *, source_description: str) -> dict[str, object]` parses with the strict loader (rules above) and requires a mapping root: an empty document or another root kind raises `ConfigurationParseError`. |
| `validation_reasons.py` | Internal (not re-exported). `value_free_reason(error_details) -> str`: the reason for one Pydantic error, **never containing an input value**. Error types whose message can echo input (a discriminator tag, a parser message, an exception text) get a fixed reason built from schema context only (for example `The 'kind' tag does not match any of the expected tags: 'first', 'second'`); other built-in messages are schema-only and used as is; `value_error` and `assertion_error` use the validator's own message, which is why validators state the rule, never the value. |
| `yaml_scalar_spellings.py` | Internal. `ambiguous_spelling(text) -> str \| None`: the description of the first row of the YAML 1.1/1.2 table above whose pattern matches the whole plain scalar, or `None`; `AMBIGUOUS_SPELLING_HINT`. No `yaml` import. |
| `json_compatibility.py` | Internal. `require_json_compatible(data, *, source_description, root_type=Any)`: step 4 of the pipeline; the first offending path and type (never the value) in a `ConfigurationParseError`. `too_deeply_nested_error(source_description)`: the shared error for data too deep to parse or walk. |
| `default_checks.py` | Internal. `require_valid_defaults(model_type)`: the class-creation check of the defaults rule above. |
| `validation_failures.py` | Internal. `FieldProblem(field_path, reason)`, `field_problems(error, root_type, *, location_prefix=())` and `validation_failure(problems, source) -> ConfigurationValidationError`: the one value-free failure format shared by `validate_settings`, `updated_settings` and the default check. |
| `validation_paths.py` | Internal (not re-exported). `display_path(root_type, location) -> str` renders a Pydantic `loc`, guided by the type annotations: `.name` for fields (by name or alias) and identifier-like keys, `[index]` for items and integer keys, `["key"]` (JSON-quoted) for other keys, ` (as <label>)` for a union member or discriminator tag, ` (key)` for a key-validation marker, `<root>` for an empty location. Where the walk cannot follow a type, parts are rendered by shape. |
| `settings_loading.py` | Generic over a PEP 695 type parameter `[SettingsT: BaseModel]` (there is **no** importable `SettingsT`). `load_settings(path: Path, settings_type) -> SettingsT`: the pipeline above, steps 1–6. `validate_settings(data: Mapping[str, object], settings_type, *, source_description: str) -> SettingsT`: steps 4–6 (the JSON-compatibility check, then strict JSON-mode validation). A `ValidationError` becomes `ConfigurationValidationError`: message `Configuration in <source> is invalid:` then one `- <field path>: <reason>` line per failure (`validation_failures.py`: paths from `validation_paths.py`, reasons from `validation_reasons.py`); details `source` and `field_paths` (comma-separated). **No message contains an input value**, and the `ValidationError`, whose text includes the inputs, is not chained: the error is raised `from None`. Only `ConfigurationError` subclasses are raised. There are no other loaders. A packaged document is `validate_settings(parse_yaml_mapping(read_packaged_configuration(...)), ...)`, with `describe_packaged_resource` as the source description. |
| `settings_updates.py` | `updated_settings[SettingsT: BaseModel](model: SettingsT, changes: Mapping[str, object]) -> SettingsT`: a new, fully re-validated `type(model)`. It replaces **top-level fields only**, with no deep merge. Each key of `changes` names a top-level field, and its value replaces that field wholesale: a nested model is replaced by the model instance given, never merged field by field. To change one nested field, build the nested model with `updated_settings` first and pass the result. Fields not named keep their current values, read from the model's attributes (never from a dump, so excluded fields, secrets and non-finite floats survive). `{current attribute values, **changes}` is validated against `type(model)` with `model_validate(..., strict=True)`: strict Python mode, with **no conversion**. Changes must be exact types (enum members, tuples, `Path`s, model instances, a `dict` or an `ImmutableMapping` for a mapping); JSON forms (`"high"` for an enum, a list for a tuple, a string for a `Path`) and wrong types (`"3"` for an int, an arbitrary object) are rejected. Callers holding JSON data use `validate_settings`. Every field and model validator runs again, and an unknown field name raises `ConfigurationValidationError` before anything is validated. Only `ConfigurationValidationError` is raised. Failures are reported exactly as `validate_settings` reports them (field paths, never values; source description `"update of <ModelName>"`). `model` is never changed. Models with field aliases must set `validate_by_name=True`. It is the only sanctioned way to derive a changed settings or data object: runtime overrides (`model_identifier`, `effort`), refusal-fallback pinning, and composition roots placing run-time values. |
| `__init__.py` | Re-exports `HarnessSettings`, `HarnessDataModel`, `FrozenMapping`, `ImmutableMapping`, `load_settings`, `validate_settings`, `updated_settings`, `parse_yaml_mapping`, `read_configuration_file`, `read_packaged_configuration` and `describe_packaged_resource`. |

Tests cover, one test per rule:
- the strict loader: each rejection (repeated key, anchor, alias, merge key, explicit
  tags quoted or not, at least one spelling per row of the YAML 1.1/1.2 table with its
  line and column, including `y`/`n` and `1:5`; quoted forms accepted), a document too
  deep to parse and a plain integer too long to build, an empty document, a non-mapping
  root, BOM and CRLF;
- JSON compatibility: a date, a set, a non-string key and a non-finite float, each
  naming the path with the quoting hint; data too deep to walk;
- strict JSON mode: the lossless forms accepted (array → tuple, string → enum member and
  `Path`, int → float); `"3"` for an int, `"true"` for a bool, `3.0` for an int and a
  string for a sequence rejected; field paths in the error with no input echoed;
- a missing, an unreadable and a non-UTF-8 file; a packaged resource from a directory
  and from a zip archive, a missing package or resource, an invalid package name;
- `FrozenMapping`: a dict and an `ImmutableMapping` accepted, any other mapping
  rejected; mutation rejected; survives `copy.deepcopy`, pickling and
  `model_copy(deep=True)`; dumps as a dict in both dump modes; hashes inside a frozen
  model;
- validation reasons and paths never containing input values (including discriminator
  tags and validator messages);
- `updated_settings`: a top-level replacement, a nested model replaced whole, an unknown
  field rejected, exact types accepted (an enum member, a `Path`, a tuple, an
  `ImmutableMapping`), JSON forms and wrong types rejected (an enum's string, a list
  for a tuple, `"3"` for an int, a string for a `Path`, an arbitrary object), unchanged
  fields kept exactly (an excluded field and an infinite float included), validators
  re-run, the original unchanged;
- defaults: a wrong type (`"3"` for an int) and a non-stored form (a raw `{}` for a
  `FrozenMapping`, with its own reason; `1` for a float) fail at class creation naming
  the class and the field, on both bases; a model with forward references is checked
  when rebuilt;
- neutral model identifiers: first-party ids accepted (date suffixes included);
  `anthropic.claude-opus-5-5`, `@`-forms, spaces, uppercase and ARNs rejected with the
  overrides hint and without echoing the value.
