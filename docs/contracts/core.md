# Contracts: `errors/`, `types/`, `config/` (WP1)

These packages are layers 0–1. They import only the standard library, `pydantic`,
`pyyaml`, `anthropic.types` (types only) and each other (`config` → `errors`, `types`).

---

## `errors/`: the central error catalogue

Every error the library raises is defined here. Member packages may subclass
`HarnessError` with their own code enum.

| File | Contract |
|---|---|
| `error_codes.py` | `class ErrorCode(StrEnum)`, with one member per concrete error class. Values are dotted, lowercase and stable, for example `configuration.file_not_found`. Never reuse or rename a value. |
| `base_error.py` | `class HarnessError(Exception)`. It has a `error_code: ClassVar[StrEnum]` and `default_hint: ClassVar[str \| None] = None`. `__init__(self, message: str, *, hint: str \| None = None, details: Mapping[str, object] \| None = None)` stores `message`, `hint` (falling back to `default_hint`) and `details` (copied into a `MappingProxyType`). `__str__` returns `"[<code>] <message>"`. `render() -> str` returns a multi-line terminal message: `Error [code]: message`, then `Hint: ...` and indented `detail: value` lines when present. `to_record() -> ErrorRecord`. `ErrorRecord` is a TypedDict `{error_code, error_type, message, hint, details}` for logs and events; details are stringified. Subclasses only set `error_code` and `default_hint`; they never override `__init__`. |
| `configuration_errors.py` | `ConfigurationError` (the base; code `configuration.invalid`), `ConfigurationFileNotFoundError`, `ConfigurationParseError` (YAML syntax), `ConfigurationValidationError` (Pydantic validation; its message lists each failing field path and its reason, one per line), `EnvironmentVariableMissingError` (`${env:NAME}` unset with no default). |
| `prompt_errors.py` | `PromptError` (base), `PromptNotFoundError`, `PromptFormatError` (bad frontmatter, encoding, include cycle), `PromptRenderError` (missing or extra variables, Jinja errors), `PromptManifestError` (an invalid `prompt_versions.json`). |
| `skill_errors.py` | `SkillError` (base), `SkillNotFoundError`, `SkillFormatError`, `DuplicateSkillError`. |
| `tool_errors.py` | `ToolError` (base), `ToolNotRegisteredError`, `DuplicateToolError`, `ToolDefinitionError` (a bad spec: signature, name or schema), `ToolConfigurationError` (the tool config fails validation), `ToolExecutionError` (a tool raised; used internally and in events), `ToolTimeoutError`, `ToolFailureLimitExceededError` (too many consecutive failed tool calls in one turn). |
| `structured_output_errors.py` | `StructuredOutputError` (base), `StructuredOutputAttemptsExhaustedError` (the model failed to produce a valid output within `max_attempts`; details include the last validation feedback), `OutputModelError` (the output model cannot be turned into a tool schema). |
| `model_errors.py` | `ModelError` (base), `ModelAuthenticationError` (401/403 or missing AWS credentials; hint: configure AWS credentials or a profile, never paste keys), `ModelNotFoundError` (404 or an unknown model id; hint: check `model_identifier` and Bedrock model access), `ModelRequestInvalidError` (400/422; details carry the API message), `ModelRateLimitError` (429), `ModelOverloadedError` (529 and 5xx), `ModelConnectionError` (network, including timeouts; `details["timed_out"]`), `ModelRefusalError` (`stop_reason == "refusal"`; details: category and explanation), `ModelOutputTruncatedError` (`stop_reason == "max_tokens"`; hint: raise `max_output_tokens`), `ModelResponseInvalidError` (a response we cannot interpret, for example an unknown block type in a required position). |
| `agent_errors.py` | `AgentError` (base), `AgentIterationLimitError` (`max_model_calls` or the LangGraph recursion limit exceeded), `AgentConfigurationError` (for example a gate on a non-gated agent, or an unknown output model name), `GateError` (the verifier failed fatally), `DelegationError` (a subagent failed in a way that must not be shown to the model), `ThreadIdMutationError`, `RunContextError` (the `RunnableConfig` lacks a thread id or holds malformed run settings). |
| `checkpoint_errors.py` | `CheckpointError` (base), `CheckpointerUnavailableError` (cannot open the SQLite file or directory). |
| `error_catalogue.py` | `ERROR_CATALOGUE: Mapping[ErrorCode, type[HarnessError]]`, built explicitly (no reflection), as a `MappingProxyType`. `describe_error_catalogue() -> tuple[ErrorCatalogueEntry, ...]` (frozen dataclass: `error_code, error_type_name, default_hint, summary`), where the summary is the first line of the class docstring. |
| `__init__.py` | Re-exports every class above, plus `ErrorCode`, `ERROR_CATALOGUE` and `ErrorRecord`. |

Tests check:
- every `ErrorCode` member maps to exactly one class, and the class's `error_code`
  matches;
- every concrete class is in the catalogue;
- `render()` and `to_record()` formats are correct;
- `details` is immutable;
- the hint falls back to `default_hint`.

## `types/`: shared custom types

| File | Contract |
|---|---|
| `identifiers.py` | NewTypes over `str`: `ThreadId`, `AgentName`, `ToolName`, `ToolCallIdentifier`, `ModelIdentifier`, `PromptName`, `SkillName`, `RunIdentifier`. Helpers: `new_thread_id() -> ThreadId` and `new_run_identifier() -> RunIdentifier` (uuid4 hex). `validate_agent_name(value: str) -> AgentName` and `validate_tool_name(value: str) -> ToolName` require `^[a-z][a-z0-9_]{0,63}$`, which suits Anthropic tool names and log keys; anything else raises `ConfigurationValidationError`. Also the Pydantic-annotated aliases `AgentNameField` and `ToolNameField` (`Annotated[str, AfterValidator(...)]`) for use in settings models. |
| `usage.py` | `@dataclass(frozen=True, slots=True) class TokenUsage` with fields `input_tokens`, `output_tokens`, `cache_creation_input_tokens` and `cache_read_input_tokens` (all `int`, default 0, never negative). It also has: `__add__`; `total_input_tokens` (property: the sum of the three input fields); `ZERO` (class constant); `from_sdk_usage(usage: anthropic.types.Usage) -> TokenUsage` (treats `None` cache fields as 0); `to_dict() -> TokenUsageDict` (TypedDict); `from_dict(TokenUsageDict)`. `add_token_usage_dicts(left, right) -> TokenUsageDict` is a LangGraph reducer helper. |
| `messages.py` | Aliases to the SDK types: `ConversationMessage = anthropic.types.MessageParam` and `ContentBlockParameter` (the union of the block param TypedDicts used). Constructors that return plain dicts: `user_text_message(text) -> ConversationMessage`; `tool_result_block(tool_call_identifier, content: str, *, is_error: bool) -> ToolResultBlockParam`; `user_tool_results_message(blocks: Sequence[ToolResultBlockParam], *, trailing_text: str \| None = None) -> ConversationMessage` (all results in **one** user message; an optional text block goes after them); `text_of_message(message) -> str` (concatenates the text blocks; for transcripts). There is no mutation helper: history is append-only. |
| `tool_calls.py` | `@dataclass(frozen=True, slots=True) class ToolCall{tool_call_identifier: ToolCallIdentifier, tool_name: ToolName, arguments: Mapping[str, object]}` (arguments are wrapped in `MappingProxyType`). `tool_calls_in_message(message: ConversationMessage) -> tuple[ToolCall, ...]` extracts the `tool_use` blocks of an assistant message in order. |
| `__init__.py` | Re-exports. |

## `config/`: YAML loading and the settings base

**Rule (from the user): every config is validated by a Pydantic model and loaded through
the shared loader functions below.**
- This covers every YAML file in the library, `graphs` and `evals`, plus the YAML
  frontmatter of prompts and skills and the eval suite and dataset files.
- No other module imports `yaml` or calls `model_validate` on raw config data directly.
  They call `load_settings`, `load_packaged_settings` or `parse_settings_text`.
- An architecture test checks that `yaml` is imported only in `config/yaml_loading.py`.

| File | Contract |
|---|---|
| `settings_base.py` | `class HarnessSettings(BaseModel)`, the base for every settings model in the library: `model_config = ConfigDict(frozen=True, extra="forbid", validate_default=True)`. No fields. Also `class HarnessDataModel(BaseModel)` with the same config, for frozen boundary data such as tool outputs and events stored as dicts. This is the only inheritance allowed for settings. |
| `environment_interpolation.py` | `interpolate_environment(value: object, environment: Mapping[str, str]) -> object`. It walks dicts and lists and replaces `${env:NAME}` and `${env:NAME:-default}` inside strings. A whole-string placeholder becomes the raw value; placeholders inside a longer string are substituted. A missing variable with no default raises `EnvironmentVariableMissingError` (details: the variable name and the YAML path). `$${` escapes a literal `${`. The environment is injected; tests never read `os.environ`. |
| `yaml_loading.py` | `load_yaml_mapping(path: Path) -> dict[str, object]` uses `yaml.safe_load` with UTF-8 (a BOM is tolerated). It raises `ConfigurationFileNotFoundError` for a missing file, and `ConfigurationParseError` for invalid YAML or a non-mapping root (details include line and column when available). An empty file gives `{}`. `load_packaged_yaml_mapping(package: str, resource_path: str) -> dict[str, object]` reads through `importlib.resources`, so packaged configs work from wheels. `parse_yaml_mapping_text(text: str, *, source_description: str) -> dict[str, object]` follows the same rules for in-memory text, such as frontmatter. `parse_yaml_sequence_text(text, *, source_description) -> list[object]` handles list-rooted documents, such as eval datasets. These four functions are the **only** YAML parsing in the codebase. |
| `deep_merge.py` | `deep_merge(base: Mapping[str, object], override: Mapping[str, object]) -> dict[str, object]`. Mappings merge recursively. Lists and scalars from `override` replace those in `base`. An explicit `None` replaces the value. Inputs are never mutated, and the output shares no mutable containers with the inputs. |
| `settings_loading.py` | `load_settings(path: Path, settings_type: type[SettingsT], *, overrides: Mapping[str, object] \| None = None, environment: Mapping[str, str] \| None = None) -> SettingsT`. It loads the YAML, interpolates the environment (default `os.environ`), deep-merges the overrides, validates, and converts `ValidationError` into `ConfigurationValidationError` (with the file path and each field path). `load_packaged_settings(package, resource_path, settings_type, *, overrides=None, environment=None)` does the same for packaged resources. `validate_settings(data: Mapping, settings_type, *, source_description: str) -> SettingsT` is the shared validation step. `parse_settings_text(text: str, settings_type, *, source_description: str, environment=None) -> SettingsT` parses YAML text (frontmatter), interpolates, and validates. `validate_settings_sequence(items: Sequence[object], item_type, *, source_description) -> tuple[SettingsT, ...]` reports each failing item's index. `SettingsT = TypeVar bound to BaseModel`. Every function raises only `ConfigurationError` subclasses, with the source and the field path. |
| `__init__.py` | Re-exports. |

Tests cover:
- interpolation edge cases: nested, partial, default, escape and missing variables;
- deep-merge non-mutation;
- BOM and CRLF YAML;
- the error message for invalid YAML;
- validation errors naming the field paths;
- packaged loading via a test package resource.
